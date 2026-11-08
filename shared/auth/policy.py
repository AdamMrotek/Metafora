"""Every permission this system grants, as data, in one file.

Nothing else decides who may do what. A route names an *action* (`"flag.acknowledge"`),
this file says who may take it and, where the answer depends on what is being
touched, which attributes of the user and of the resource must line up. That is
the whole model: **the user's attributes and the resource's in, yes or no out.**

A user has two kinds of attribute, and an action may be opened by either:

  · a *role* -- what kind of account this is (`clinician`, `admin`);
  · a *permission* -- something the account has been granted on top (`author`).
    A permission is why one person can read the record and also author
    protocols: they are not two kinds of person.

Two questions are asked, and they are different questions:

  · *the door* -- may this user take this action at all? Role or permission.
    Asked once, by a FastAPI dependency (`deps.require`), before a handler runs.
  · *the row* -- may they take it **on this one**? An attribute test over the
    user and the resource. Asked by `can` / `deps.enforce`, with the resource's
    attributes in hand, or by the SQL scope below when the resource is a table.

An action with no rule is not a permission: `rule()` raises, so a typo in a
route fails at import and never as an open door. `actions_for(user)` is the same
table read the other way, and is what `GET /me` hands the dashboard -- so the
browser draws what the server would allow, rather than guessing from a role
name (which is the client-side authorisation check `routes/me.py` warns about).

Knows nothing about this repo's services. Resource attributes are plain mappings
the caller assembles: `{"owner": <email or None>}`, `{"author": <email or None>}`.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from shared.auth.accounts import CurrentUser

Resource = Mapping[str, Any]

CLINICAL = frozenset({"clinician", "admin"})
#: The permission that opens the studio. Not a role: it is granted to an account
#: (`config.accounts.permissions`) and is held *in addition to* a role.
AUTHOR = frozenset({"author"})


class UnknownAction(KeyError):
    """No rule by this name. Fail closed: a permission nobody wrote down is not granted."""


@dataclass(frozen=True)
class Rule:
    #: What the action is, in words -- the subject of the 403 message.
    summary: str
    #: The door, by role: kinds of account that may take this action at all.
    roles: frozenset[str] = frozenset()
    #: The door, by permission: an account holding any of these may too.
    grants: frozenset[str] = frozenset()
    #: The row: attributes of (user, resource) that must also hold. `None` means
    #: the role alone decides.
    where: Callable[[CurrentUser, Resource], bool] | None = None
    #: Why a `where` refusal happened, said to the person it was refused.
    unless: str = ""


# ─── the record's scope ──────────────────────────────────────────────────────
#
# One predicate, written twice because it runs in two places: in SQL, where the
# rows are filtered before they leave the database, and in Python, where the
# attributes of one resource are already in hand. `tests/test_policy.py` and
# `tests/test_reads.py` hold them to the same answer.
#
# A clinician sees their own patients and the unowned demo rows -- the demo is
# the shared exhibit on a portfolio deployment, and hiding it from the only
# account that exists would leave the dashboard empty. Dispatch is the only
# thing that sets an owner. `$1` is always the caller's email.

OWNED_BY = "(p.clinician_email is null or p.clinician_email = $1)"


def owns(user: CurrentUser, resource: Resource) -> bool:
    owner = resource.get("owner")
    return owner is None or owner == user.email


def _may_change_status(user: CurrentUser, resource: Resource) -> bool:
    # A version seeded from code has no author, so any author may take it down;
    # one an author wrote is theirs to withdraw and nobody else's.
    author = resource.get("author")
    return author is None or author == user.email


# ─── the table ───────────────────────────────────────────────────────────────

RULES: dict[str, Rule] = {
    # who am I -- the one question every account may ask
    "account.read": Rule("ask who they are", CLINICAL, AUTHOR),
    # the clinical record
    "record.read": Rule("read the clinical record", CLINICAL),
    "experience.read": Rule("read the patient experience summary", CLINICAL),
    "protocol.offered": Rule("see which protocols may be dispatched", CLINICAL),
    "patient.access": Rule(
        "see this patient", CLINICAL, where=owns, unless="the patient belongs to another clinician"
    ),
    "interview.dispatch": Rule("queue a call", CLINICAL),
    "invitation.mint": Rule("issue a patient's link", CLINICAL),
    "flag.acknowledge": Rule("take a red flag", CLINICAL),
    "interview.sign": Rule("sign an interview", CLINICAL),
    # the studio -- opened by the `author` permission and by no role: what a call
    # asks is a grant, and holding it neither adds to nor takes from a role's reach
    "studio.validate": Rule("check a draft protocol", grants=AUTHOR),
    "studio.read": Rule("read published protocols", grants=AUTHOR),
    "studio.publish": Rule("publish a protocol", grants=AUTHOR),
    "studio.change_status": Rule(
        "withdraw or re-offer a protocol",
        grants=AUTHOR,
        where=_may_change_status,
        unless="only its author can",
    ),
}


def rule(action: str) -> Rule:
    try:
        return RULES[action]
    except KeyError:
        raise UnknownAction(action) from None


def door_allows(user: CurrentUser, action: str) -> bool:
    """May this user take this action on *something*? Role or permission."""
    r = rule(action)
    return user.role in r.roles or not r.grants.isdisjoint(user.permissions)


def can(user: CurrentUser, action: str, resource: Resource | None = None) -> bool:
    """May this user take this action on *this*?

    An action with a row condition and no resource is refused, not waved
    through: the caller asked a question it did not give us the facts to answer.
    """
    r = rule(action)
    if not door_allows(user, action):
        return False
    if r.where is None:
        return True
    return resource is not None and r.where(user, resource)


def admitted(action: str) -> list[str]:
    """Who the door admits, in words: roles as they are, permissions as such."""
    r = rule(action)
    return [*sorted(r.roles), *(f"{g} permission" for g in sorted(r.grants))]


def denial(user: CurrentUser, action: str, resource: Resource | None = None) -> str:
    """The sentence for a refusal. It names the caller -- they proved who they
    are, so telling them what they may not do is safe and is the useful part."""
    r = rule(action)
    if not door_allows(user, action):
        return f"{user.email} is a {user.role}; this needs one of: {', '.join(admitted(action))}"
    return f"{user.email} may not {r.summary}: {r.unless}"


def actions_for(user: CurrentUser) -> list[str]:
    """Every action the door would let this user through, for the dashboard to
    draw from. Row conditions are not evaluated -- there is no row yet."""
    return sorted(name for name in RULES if door_allows(user, name))
