"""The permission model, as a table and as a property of the whole app.

Two kinds of test. The first reads `shared/auth/policy.py` as data: who is
granted what, and that the attribute rules say what they claim. The second walks
`app.routes` and proves that **no route reaches a handler without naming an
action** unless it is on the short list of public ones -- which is the property
that keeps permission logic in one place, because a route that skipped the
policy would be the only place a decision was made elsewhere.
"""

import pytest

from services.core.app import app
from shared.auth import CurrentUser, actions_for, can, policy


def user(role: str, email: str = "me@example.test", *permissions: str) -> CurrentUser:
    return CurrentUser(
        email=email, sub="s", role=role, display_name="x", permissions=frozenset(permissions)
    )


# ─── the table ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("role", "permissions", "action", "expected"),
    [
        ("clinician", (), "record.read", True),
        ("admin", (), "record.read", True),
        ("clinician", (), "studio.publish", False),
        ("admin", (), "studio.publish", False),
        # the permission opens the studio, and the role is untouched by it
        ("clinician", ("author",), "studio.publish", True),
        ("clinician", ("author",), "record.read", True),
        ("clinician", ("author",), "interview.sign", True),
        # a permission is not a role: held alone it opens only what it grants
        ("nobody", ("author",), "studio.publish", True),
        ("nobody", ("author",), "record.read", False),
        ("nobody", ("author",), "interview.sign", False),
        ("nobody", ("author",), "account.read", True),
        ("nobody", (), "account.read", False),
        ("nobody", (), "record.read", False),
    ],
)
def test_who_is_granted_what(role, permissions, action, expected):
    assert policy.door_allows(user(role, "me@example.test", *permissions), action) is expected


def test_no_role_alone_opens_the_studio():
    """What a call asks is a grant. If a role ever opened it, a new kind of
    account would be authoring on the day it was created."""
    for action in (a for a in policy.RULES if a.startswith("studio.")):
        assert policy.rule(action).roles == frozenset()
        assert policy.rule(action).grants == policy.AUTHOR


def test_the_record_is_not_opened_by_any_permission():
    for action in (a for a in policy.RULES if not a.startswith("studio.") and a != "account.read"):
        assert policy.rule(action).grants == frozenset()


def test_an_action_nobody_defined_is_not_granted():
    with pytest.raises(policy.UnknownAction):
        policy.door_allows(user("clinician"), "record.delete_everything")
    with pytest.raises(policy.UnknownAction):
        can(user("clinician"), "nope")


def test_a_route_naming_an_undefined_action_fails_at_declaration():
    from shared.auth import require

    with pytest.raises(policy.UnknownAction):
        require("record.typo")


def test_actions_for_is_the_table_read_for_one_user():
    plain = actions_for(user("clinician"))
    both = actions_for(user("clinician", "me@example.test", "author"))

    assert not any(a.startswith("studio.") for a in plain)
    assert set(both) == set(plain) | {a for a in policy.RULES if a.startswith("studio.")}
    assert actions_for(user("billing")) == []


# ─── attributes ──────────────────────────────────────────────────────────────


def test_someone_with_the_author_permission_changes_only_their_own_versions_and_the_seeded_ones():
    mine = user("clinician", "a@example.test", "author")
    assert can(mine, "studio.change_status", {"author": "a@example.test"})
    assert can(mine, "studio.change_status", {"author": None})
    assert not can(mine, "studio.change_status", {"author": "b@example.test"})


def test_a_conditional_action_with_no_resource_is_refused_not_waved_through():
    assert not can(user("clinician", "me@example.test", "author"), "studio.change_status")
    assert not can(user("clinician"), "patient.access")


def test_a_clinician_sees_their_own_patients_and_the_unowned_ones():
    me = user("clinician", "a@example.test")
    assert can(me, "patient.access", {"owner": "a@example.test"})
    assert can(me, "patient.access", {"owner": None})
    assert not can(me, "patient.access", {"owner": "b@example.test"})


def test_the_denial_names_the_caller_and_the_reason():
    mine = user("clinician", "a@example.test", "author")

    assert "author" in policy.denial(user("clinician", "c@example.test"), "studio.publish")
    said = policy.denial(mine, "studio.change_status", {"author": "b@example.test"})
    assert "a@example.test" in said and "only its author can" in said


# ─── the whole app ───────────────────────────────────────────────────────────

#: Reached by someone who is not signed in, on purpose. Anything added here is a
#: decision to publish a route to the internet, which is why it is a list in a
#: test and not a default.
PUBLIC = {
    "/health",
    "/config",
    "/session",
    "/session/{session_id}/typed",
    "/session/{session_id}/end",
}


class Nobody:
    """An account that exists and verifies, whose role grants nothing."""

    async def identify(self, token: str) -> CurrentUser:
        return CurrentUser(email="nobody@example.test", sub="s", role="nobody", display_name="x")


def routes() -> list[tuple[str, str]]:
    """Every (method, path) the app serves, from its public OpenAPI schema --
    not from FastAPI's router internals, which are not a stable thing to walk."""
    return [
        (method.upper(), path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    ]


def test_the_public_list_has_no_dead_entries():
    assert PUBLIC <= {path for _, path in routes()}, "a public route that no longer exists"


@pytest.mark.parametrize(("method", "path"), routes())
async def test_every_route_refuses_an_account_the_policy_grants_nothing(method, path):
    """The property that keeps permission logic in one place: a route that decided
    for itself, or forgot to, would be the one that answers this account."""
    import httpx

    from shared import auth

    if path in PUBLIC:
        pytest.skip("public on purpose")
    auth.configure(Nobody())
    concrete = path.replace("{interview_id}", "x").replace("{patient_id}", "x")
    concrete = concrete.replace("{protocol_id}", "x").replace("{session_id}", "x")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as http:
        response = await http.request(
            method, concrete, headers={"Authorization": "Bearer anything"}, json={}
        )

    assert response.status_code == 403, f"{method} {path} answered {response.status_code}"
    assert "needs one of" in response.json()["error"]
