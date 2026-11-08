"""What a role is and what it grants — the one place an authorisation decision lives.

Deliberately knows nothing about this repo's services. It is handed its issuer,
its key source and its account directory by whoever boots the process
(`services/core/app.py`'s `lifespan`), which is what keeps `shared/` a base
layer rather than a second copy of the application.

`frontend/call` does not use any of this, and must not: a patient arrives with a
link and never holds a credential (system-map §3, rule 3).
"""

from shared.auth.accounts import (
    AccountSource,
    CurrentUser,
    Denied,
    DirectoryUnavailable,
    PostgresAccounts,
)
from shared.auth.deps import (
    UNAUTHENTICATED,
    UNCONFIGURED,
    Authenticator,
    ClinicalReader,
    SignedIn,
    allow,
    configure,
    configured,
    current_user,
    enforce,
    require,
)
from shared.auth.jwks import Jwks, UnknownKey
from shared.auth.policy import OWNED_BY, actions_for, can
from shared.auth.verify import Claims, InvalidToken, verify

__all__ = [
    "OWNED_BY",
    "UNAUTHENTICATED",
    "UNCONFIGURED",
    "AccountSource",
    "Authenticator",
    "Claims",
    "ClinicalReader",
    "CurrentUser",
    "Denied",
    "DirectoryUnavailable",
    "InvalidToken",
    "Jwks",
    "PostgresAccounts",
    "SignedIn",
    "UnknownKey",
    "configure",
    "configured",
    "current_user",
    "require",
    "allow",
    "enforce",
    "can",
    "actions_for",
    "verify",
]
