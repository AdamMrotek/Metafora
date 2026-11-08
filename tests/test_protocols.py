"""The registry, against a real Postgres: a protocol the code dict has never heard of.

Stage 0 of the studio is provable on its own. Insert a version straight into
`config.protocols` -- the way the studio will -- and it must be offerable,
dispatchable, startable and readable, with `PROTOCOLS` demoted to seed data.

Deselected by default. `make test-pg` supplies TEST_DATABASE_URL.
"""

import uuid

import pytest

from services.agent.config.protocol import PROTOCOLS, WARMUP_V1
from services.core import db, dispatch, protocols, reads
from services.core.queue import resolve_interview
from shared.auth import CurrentUser
from shared.contracts.models import DispatchRequest

pytestmark = pytest.mark.postgres

ALICE = "studio-registry@example.test"


def user() -> CurrentUser:
    return CurrentUser(email=ALICE, sub="auth-user", role="clinician", display_name="Test")


@pytest.fixture
async def live_db(pool):
    db.configure(pool)
    protocols.forget()
    await db.seed_protocols()
    await pool.execute(
        "insert into config.accounts (email, role, display_name) values ($1, 'clinician', 'Dr A') "
        "on conflict (email) do nothing",
        ALICE,
    )
    try:
        yield pool
    finally:
        db.configure(None)
        protocols.forget()


async def publish(pool, *, offered: bool = True):
    """A version nothing in the code defines, written the way the studio will."""
    protocol_id = f"proto_studio_{uuid.uuid4().hex[:8]}_v1"
    version = WARMUP_V1.model_copy(update={"id": protocol_id, "label": "Studio warm-up"})
    await pool.execute(
        "insert into config.protocols (id, label, version) values ($1, $2, $3)",
        protocol_id,
        version.label,
        version.model_dump(by_alias=True),
    )
    await pool.execute(
        "insert into config.protocol_status (protocol_id, offered) values ($1, $2)",
        protocol_id,
        offered,
    )
    return protocol_id


async def test_a_version_the_dict_does_not_hold_is_resolved(live_db):
    protocol_id = await publish(live_db)

    assert protocol_id not in PROTOCOLS
    version = await protocols.get(protocol_id)
    assert version is not None and version.label == "Studio warm-up"


async def test_an_unknown_id_is_none_and_is_not_remembered(live_db):
    assert await protocols.get("proto_nope_v1") is None
    protocol_id = await publish(live_db)
    assert await protocols.get(protocol_id) is not None


async def test_a_published_version_is_offered_and_dispatches_and_starts(live_db):
    protocol_id = await publish(live_db)

    assert protocol_id in {p.id for p in await protocols.offered()}

    summary = await dispatch.create_interview(
        user(), DispatchRequest(first_name="Nadia", protocol_id=protocol_id)
    )
    row = await live_db.fetchrow(
        "select protocol_id from clinical.interviews where id = $1", summary.id
    )
    assert row["protocol_id"] == protocol_id

    # The call resolves the pinned version through the registry, not the dict.
    assert (await protocols.get(row["protocol_id"])).id == protocol_id
    # And the review side reads it back through the stored jsonb.
    assert (await reads.interview(user(), summary.id)).interview.id == summary.id


async def test_a_withdrawn_version_is_not_dispatched_but_still_resolves(live_db):
    protocol_id = await publish(live_db)
    queued = await dispatch.create_interview(
        user(), DispatchRequest(first_name="Nadia", protocol_id=protocol_id)
    )
    await live_db.execute(
        "insert into config.protocol_status (protocol_id, offered) values ($1, false)",
        protocol_id,
    )

    assert protocol_id not in {p.id for p in await protocols.offered()}
    with pytest.raises(dispatch.Refused):
        await dispatch.create_interview(
            user(), DispatchRequest(first_name="Omar", protocol_id=protocol_id)
        )
    # The call already queued against it still has a version to run.
    assert await protocols.get(protocol_id) is not None
    assert queued.id


async def test_the_latest_status_row_wins(live_db):
    protocol_id = await publish(live_db, offered=False)
    assert protocol_id not in {p.id for p in await protocols.offered()}

    await live_db.execute(
        "insert into config.protocol_status (protocol_id, offered) values ($1, true)",
        protocol_id,
    )
    assert protocol_id in {p.id for p in await protocols.offered()}


async def test_reseeding_does_not_re_offer_a_withdrawn_code_protocol(live_db):
    await live_db.execute(
        "insert into config.protocol_status (protocol_id, offered) values ($1, false)",
        "proto_preop_short_v2",
    )
    await db.seed_protocols()

    assert "proto_preop_short_v2" not in {p.id for p in await protocols.offered()}
    # Restore for the tests that share this scratch database.
    await live_db.execute(
        "insert into config.protocol_status (protocol_id, offered) values ($1, true)",
        "proto_preop_short_v2",
    )


async def test_status_rows_are_append_only(live_db):
    with pytest.raises(Exception, match="append-only"):
        await live_db.execute("update config.protocol_status set offered = false")


async def test_a_demo_arrival_runs_a_registry_protocol(live_db):
    interview = await resolve_interview()
    assert await protocols.get(interview.protocol_id) is not None
