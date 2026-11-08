"""Publishing, over HTTP, against a real Postgres.

The roadmap's stage-2 proof, in four sentences: publish, and it appears in
`/protocols`, dispatches, and `POST /session` runs it. Withdraw it, and dispatch
refuses -- but an interview already queued against it still starts. Two
simultaneous publishes get two ids.

Deselected by default. `make test-pg` supplies TEST_DATABASE_URL.
"""

import asyncio
import uuid

import httpx
import pytest

from services.agent.config.protocol import WARMUP_V1
from services.core import db, protocols, studio
from services.core.app import app
from shared import auth
from shared.auth import CurrentUser

pytestmark = pytest.mark.postgres

AUTHOR = "studio-author@example.test"
OTHER_AUTHOR = "studio-author-2@example.test"
CLINICIAN = "studio-clinician@example.test"
#: Two clinicians who hold the `author` permission, and one who does not.
ACCOUNTS = {
    AUTHOR: ("clinician", {"author"}),
    OTHER_AUTHOR: ("clinician", {"author"}),
    CLINICIAN: ("clinician", set()),
}


class Door:
    """The bearer token *is* the email: these tests are about what happens past
    the door, and `test_auth.py` holds the door itself."""

    async def identify(self, token: str) -> CurrentUser:
        role, permissions = ACCOUNTS[token]
        return CurrentUser(
            email=token,
            sub=f"sub-{token}",
            role=role,
            display_name=token,
            permissions=frozenset(permissions),
        )


@pytest.fixture
async def live(pool):
    db.configure(pool)
    protocols.forget()
    await db.seed_protocols()
    await pool.executemany(
        "insert into config.accounts (email, role, display_name, permissions) "
        "values ($1, $2, $1, $3) on conflict (email) do nothing",
        [(email, role, sorted(perms)) for email, (role, perms) in ACCOUNTS.items()],
    )
    auth.configure(Door())
    try:
        yield pool
    finally:
        auth.configure(None)
        db.configure(None)
        protocols.forget()


def http() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


async def send(method: str, path: str, who: str = AUTHOR, **kwargs) -> httpx.Response:
    async with http() as client:
        return await client.request(
            method, path, headers={"Authorization": f"Bearer {who}"}, **kwargs
        )


def draft(label: str | None = None):
    """A valid warm-up, under a label no other test has used."""
    label = label or f"Studio test {uuid.uuid4().hex[:8]}"
    return studio.to_draft(WARMUP_V1).model_copy(update={"label": label})


def body(d) -> dict:
    return d.model_dump(by_alias=True)


async def test_publish_appears_dispatches_and_starts(live):
    d = draft()
    response = await send("POST", "/studio/protocols", json=body(d))
    assert response.status_code == 201
    protocol_id = response.json()["id"]
    assert protocol_id not in {"proto_warmup_v1"}

    # appears in the composer's list
    listed = await send("GET", "/protocols", CLINICIAN)
    assert protocol_id in {p["id"] for p in listed.json()}

    # dispatches
    queued = await send(
        "POST", "/interviews", CLINICIAN, json={"firstName": "Nadia", "protocolId": protocol_id}
    )
    assert queued.status_code in (200, 201), queued.text

    # and the version the call would run is the published one
    version = await protocols.get(protocol_id)
    assert version.label.startswith(d.label)
    row = await live.fetchrow("select authored_by from config.protocols where id = $1", protocol_id)
    assert row["authored_by"] == AUTHOR


async def test_a_draft_that_fails_validation_writes_nothing(live):
    d = draft()
    d.sections[0].questions[0].field_key = "anything_else"
    before = await live.fetchval("select count(*) from config.protocols")

    response = await send("POST", "/studio/protocols", json=body(d))

    assert response.status_code == 422
    assert response.json()["report"]["errors"]
    assert await live.fetchval("select count(*) from config.protocols") == before


async def test_a_second_publish_of_the_same_name_is_the_next_version(live):
    d = draft()

    first = (await send("POST", "/studio/protocols", json=body(d))).json()
    second = (await send("POST", "/studio/protocols", json=body(d))).json()

    assert first["id"].endswith("_v1") and second["id"].endswith("_v2")


async def test_two_simultaneous_publishes_get_two_ids(live):
    payload = body(draft())

    responses = await asyncio.gather(
        *[send("POST", "/studio/protocols", json=payload) for _ in range(4)]
    )

    assert [r.status_code for r in responses] == [201] * 4
    ids = [r.json()["id"] for r in responses]
    assert len(set(ids)) == 4


async def test_withdraw_stops_new_dispatch_but_not_the_call_already_queued(live):
    protocol_id = (await send("POST", "/studio/protocols", json=body(draft()))).json()["id"]
    queued = await send(
        "POST", "/interviews", CLINICIAN, json={"firstName": "Omar", "protocolId": protocol_id}
    )
    assert queued.status_code in (200, 201), queued.text
    interview_id = queued.json()["id"]

    assert (await send("POST", f"/studio/protocols/{protocol_id}/withdraw")).status_code == 204

    refused = await send(
        "POST", "/interviews", CLINICIAN, json={"firstName": "Pia", "protocolId": protocol_id}
    )
    assert refused.status_code >= 400
    listed = await send("GET", "/protocols", CLINICIAN)
    assert protocol_id not in {p["id"] for p in listed.json()}

    # The queued call still resolves its version and can be claimed.
    assert await protocols.get(protocol_id) is not None
    pinned = await live.fetchval(
        "select protocol_id from clinical.interviews where id = $1", interview_id
    )
    assert pinned == protocol_id

    # And it can come back.
    assert (await send("POST", f"/studio/protocols/{protocol_id}/offer")).status_code == 204
    listed = await send("GET", "/protocols", CLINICIAN)
    assert protocol_id in {p["id"] for p in listed.json()}


async def test_toggling_to_the_current_state_writes_no_row(live):
    protocol_id = (await send("POST", "/studio/protocols", json=body(draft()))).json()["id"]

    await send("POST", f"/studio/protocols/{protocol_id}/offer")
    await send("POST", f"/studio/protocols/{protocol_id}/offer")

    count = await live.fetchval(
        "select count(*) from config.protocol_status where protocol_id = $1", protocol_id
    )
    assert count == 1


async def test_withdrawing_an_unknown_protocol_is_a_404(live):
    assert (await send("POST", "/studio/protocols/proto_nope_v1/withdraw")).status_code == 404


async def test_the_list_says_who_wrote_what_and_how_often_it_ran(live):
    protocol_id = (await send("POST", "/studio/protocols", json=body(draft()))).json()["id"]
    await send(
        "POST", "/interviews", CLINICIAN, json={"firstName": "Quinn", "protocolId": protocol_id}
    )

    rows = {r["id"]: r for r in (await send("GET", "/studio/protocols")).json()}

    assert rows[protocol_id]["authoredBy"] == AUTHOR
    assert rows[protocol_id]["offered"] is True
    assert rows[protocol_id]["interviews"] == 1
    assert rows["proto_warmup_v1"]["authoredBy"] is None


async def test_a_published_version_opens_as_the_draft_that_made_it(live):
    d = draft()
    protocol_id = (await send("POST", "/studio/protocols", json=body(d))).json()["id"]

    opened = await send("GET", f"/studio/protocols/{protocol_id}")

    assert opened.status_code == 200
    assert opened.json()["label"] == d.label
    assert opened.json() == body(d)


async def test_a_clinician_cannot_publish(live):
    response = await send("POST", "/studio/protocols", CLINICIAN, json=body(draft()))

    assert response.status_code == 403


# ─── attributes: whose version it is ─────────────────────────────────────────


async def test_an_author_cannot_withdraw_another_authors_version(live):
    protocol_id = (await send("POST", "/studio/protocols", json=body(draft()))).json()["id"]

    refused = await send("POST", f"/studio/protocols/{protocol_id}/withdraw", OTHER_AUTHOR)

    assert refused.status_code == 403
    assert "only its author can" in refused.json()["error"]
    # and nothing was written
    assert protocol_id in {p.id for p in await protocols.offered()}


async def test_an_author_can_withdraw_a_version_seeded_from_code(live):
    """It has no author, so it is nobody's to protect. Put back afterwards so the
    scratch database the other tests share is as they expect."""
    base = "/studio/protocols/proto_preop_short_v2"
    assert (await send("POST", f"{base}/withdraw")).status_code == 204
    assert (await send("POST", f"{base}/offer")).status_code == 204


async def test_the_list_says_which_rows_the_caller_may_change(live):
    protocol_id = (await send("POST", "/studio/protocols", json=body(draft()))).json()["id"]

    mine = {r["id"]: r for r in (await send("GET", "/studio/protocols")).json()}
    theirs = {r["id"]: r for r in (await send("GET", "/studio/protocols", OTHER_AUTHOR)).json()}

    assert mine[protocol_id]["canChange"] is True
    assert theirs[protocol_id]["canChange"] is False
    assert theirs["proto_warmup_v1"]["canChange"] is True


async def test_me_lists_what_the_account_may_do(live):
    author = (await send("GET", "/me")).json()
    clinician = (await send("GET", "/me", CLINICIAN)).json()

    assert author["permissions"] == ["author"]
    assert "studio.publish" in author["actions"] and "record.read" in author["actions"]
    assert clinician["permissions"] == []
    assert "studio.publish" not in clinician["actions"]
    assert "record.read" in clinician["actions"]


async def test_a_dated_protocol_needs_a_date_and_the_call_is_told_who_and_when(live):
    from services.core import invitations, queue

    d = draft()
    d.opening = "Hello {patient}. {practitioner} would like a word before {visit_date}."
    d.sections[0].questions[0].ask = "You are booked for {visit_date}. Are you still coming?"
    protocol_id = (await send("POST", "/studio/protocols", json=body(d))).json()["id"]

    listed = await send("GET", "/protocols", CLINICIAN)
    assert next(p for p in listed.json() if p["id"] == protocol_id)["needsVisitDate"] is True

    # no date: refused, and nothing is queued
    refused = await send(
        "POST", "/interviews", CLINICIAN, json={"firstName": "Nadia", "protocolId": protocol_id}
    )
    assert refused.status_code == 400 and "visit" in refused.text

    sent = await send(
        "POST",
        "/interviews",
        CLINICIAN,
        json={
            "firstName": "Nadia",
            "protocolId": protocol_id,
            "scheduledFor": "2026-10-15T07:00:00+01:00",
        },
    )
    assert sent.status_code in (200, 201), sent.text
    interview_id = sent.json()["id"]

    link = await invitations.mint(live, interview_id)
    arrived = await queue.resolve_interview(link.url.split("invite=")[1])

    assert arrived.practitioner == CLINICIAN  # display_name is the email in this fixture
    assert arrived.scheduled_for.isoformat().startswith("2026-10-15T06:00:00")
