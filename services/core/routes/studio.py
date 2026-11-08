"""The studio: where a `ProtocolVersion` is authored and published.

Behind the `author` role at the router, and nothing here reads the clinical
record -- an author decides what a call asks and never sees what was answered.
The only per-interview thing on this surface is a *count*, to say how many calls
a version has run.

Publishing is a single step. There is no draft table and no second approver: the
author submits a `ProtocolDraft`, the server compiles and validates it
(`services/core/studio.py`), and the version and its offered row are written in
one transaction. A browser-side draft lives in `localStorage` and nowhere else.
"""

import re

from asyncpg import UniqueViolationError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from services.core import db, protocols, studio
from shared.auth import CurrentUser, allow, can, enforce, require
from shared.contracts.models import (
    ProtocolDraft,
    StudioCheck,
    StudioProtocol,
    StudioPublished,
)

router = APIRouter(
    prefix="/studio",
    tags=["studio"],
    dependencies=[Depends(require("studio.read"))],
)

#: A second author publishing the same label in the same instant picks the same
#: `n`; the primary key refuses one of them, and that one reads the table again.
#: Three is generous -- it takes three people publishing one label at once.
_ATTEMPTS = 5

_LIST = """
    select p.id, p.label, p.created_at, p.authored_by,
           coalesce(s.offered, false) as offered,
           (select count(*) from clinical.interviews i where i.protocol_id = p.id) as interviews
    from config.protocols p
    left join lateral (
        select offered from config.protocol_status
        where protocol_id = p.id order by id desc limit 1
    ) s on true
    order by p.created_at desc, p.id
"""


def _pool():
    pool = db.pool()
    if pool is None:
        raise HTTPException(503, "this deployment has no database, so there is nowhere to publish")
    return pool


async def _next_n(conn, label: str) -> int:
    """One more than the highest version already published under this label."""
    base = studio.version_id(label, 0).removesuffix("_v0")
    pattern = re.compile(rf"^{re.escape(base)}_v(\d+)$")
    rows = await conn.fetch(
        "select id from config.protocols where id like $1", base.replace("_", r"\_") + r"\_v%"
    )
    found = [int(m.group(1)) for r in rows if (m := pattern.match(r["id"]))]
    return max(found, default=0) + 1


def _refusal(report) -> JSONResponse:
    """422 with the report, in the `error` shape every other refusal has."""
    return JSONResponse(
        status_code=422,
        content={
            "error": f"{len(report.errors)} thing(s) to fix before this can be published",
            "report": report.model_dump(by_alias=True),
        },
    )


@router.post("/validate")
async def validate(draft: ProtocolDraft, _user: allow("studio.validate")) -> StudioCheck:
    """The verdict and the prompt preview. Writes nothing, and is cheap enough to
    call on a debounce while the author types."""
    version, report = studio.review(draft)
    if version is None:
        return StudioCheck(report=report)
    return StudioCheck(
        report=report,
        prompt=studio.preview_prompt(version),
        heard=studio.heard(version),
        opening=studio.heard_opening(version),
    )


@router.post("/protocols", response_model=StudioPublished, status_code=201)
async def publish(draft: ProtocolDraft, user: allow("studio.publish")):
    pool = _pool()

    for _ in range(_ATTEMPTS):
        async with pool.acquire() as conn:
            n = await _next_n(conn, draft.label)
            version, report = studio.review(draft, n)
            if version is None or report.errors:
                return _refusal(report)

            try:
                # One transaction: a version with no status row would exist and
                # be offered to nobody, and a status row with no version cannot
                # exist at all (it references the table).
                async with conn.transaction():
                    await conn.execute(
                        "insert into config.protocols (id, label, version, authored_by) "
                        "values ($1, $2, $3, $4)",
                        version.id,
                        version.label,
                        version.model_dump(by_alias=True),
                        user.email,
                    )
                    await conn.execute(
                        "insert into config.protocol_status (protocol_id, offered, by_email) "
                        "values ($1, true, $2)",
                        version.id,
                        user.email,
                    )
            except UniqueViolationError:
                continue
        return StudioPublished(id=version.id, label=version.label)

    raise HTTPException(409, "another author published this name at the same moment; try again")


@router.get("/protocols")
async def list_versions(user: allow("studio.read")) -> list[StudioProtocol]:
    rows = await _pool().fetch(_LIST)
    return [
        StudioProtocol.model_validate(
            {
                **dict(r),
                "can_change": can(user, "studio.change_status", {"author": r["authored_by"]}),
            }
        )
        for r in rows
    ]


@router.get("/protocols/{protocol_id}")
async def open_version(protocol_id: str, _user: allow("studio.read")) -> ProtocolDraft:
    """The draft that compiles back to this version: what "new version from
    this" opens in the editor."""
    version = await protocols.get(protocol_id)
    if version is None:
        raise HTTPException(404, f"no protocol {protocol_id}")
    return studio.to_draft(version)


async def _set_offered(protocol_id: str, offered: bool, user: CurrentUser) -> None:
    pool = _pool()
    async with pool.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "select authored_by from config.protocols where id = $1", protocol_id
        )
        if row is None:
            raise HTTPException(404, f"no protocol {protocol_id}")
        # The row check: whose version this is is an attribute of the resource,
        # and what it allows is `policy.py`'s to say, not this file's.
        enforce(user, "studio.change_status", {"author": row["authored_by"]})
        # Lock the protocol row's status history so two toggles serialise and
        # "unchanged" is judged against the state the other one left.
        await conn.execute(
            "select pg_advisory_xact_lock(hashtext($1))", f"protocol_status:{protocol_id}"
        )
        current = await conn.fetchval(
            "select offered from config.protocol_status "
            "where protocol_id = $1 order by id desc limit 1",
            protocol_id,
        )
        if current is offered:
            return
        await conn.execute(
            "insert into config.protocol_status (protocol_id, offered, by_email) "
            "values ($1, $2, $3)",
            protocol_id,
            offered,
            user.email,
        )


@router.post("/protocols/{protocol_id}/withdraw", status_code=204)
async def withdraw(protocol_id: str, user: allow("studio.change_status")) -> None:
    """New dispatch only. Interviews already queued against it still start, and
    filed ones still read: that is what the version being immutable buys."""
    await _set_offered(protocol_id, False, user)


@router.post("/protocols/{protocol_id}/offer", status_code=204)
async def offer(protocol_id: str, user: allow("studio.change_status")) -> None:
    await _set_offered(protocol_id, True, user)
