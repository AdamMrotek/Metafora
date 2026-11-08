"""The record's scope has two spellings -- SQL and Python -- and one answer.

`policy.OWNED_BY` filters rows in the database; `policy.owns` decides the same
question where a resource's attributes are already in hand. If they ever
disagree, a clinician is shown in one place what they are refused in another.
"""

import pytest

from shared.auth import OWNED_BY, CurrentUser, can

pytestmark = pytest.mark.postgres

ME = "policy-me@example.test"


@pytest.mark.parametrize("owner", [None, ME, "someone-else@example.test"])
async def test_the_sql_scope_and_the_python_rule_agree(db, owner):
    await db.execute(
        "insert into config.accounts (email, role, display_name) values ($1, 'clinician', 'x') "
        "on conflict (email) do nothing",
        ME,
    )
    if owner not in (None, ME):
        await db.execute(
            "insert into config.accounts (email, role, display_name) "
            "values ($1, 'clinician', 'x') on conflict (email) do nothing",
            owner,
        )
    await db.execute(
        "insert into clinical.patients (id, first_name, clinician_email) "
        "values ('pt_policy', 'P', $1)",
        owner,
    )

    in_sql = await db.fetchval(
        f"select exists(select 1 from clinical.patients p where p.id = 'pt_policy' and {OWNED_BY})",
        ME,
    )
    me = CurrentUser(email=ME, sub="s", role="clinician", display_name="x")

    assert in_sql is can(me, "patient.access", {"owner": owner})
