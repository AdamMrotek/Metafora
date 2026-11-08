"""Which protocols exist, and which of them may be dispatched.

`services/agent/config/protocol.py` is the *seed*: three versions written in
code, published into `config.protocols` at boot. Everything at runtime asks here
instead, because the studio is a second way for a version to exist and a dict
cannot know about it.

Two questions, answered differently:

  · `get(id)` -- *any* version, offered or not. A version is immutable, so a hit
    is cached for the life of the process with nothing to invalidate. A miss is
    never cached: the studio may publish it a moment later.
  · `offered()` -- what a new call may be queued against. That changes (withdraw,
    re-offer), so it is read each time.

With no database -- `make dev` on a laptop with nothing provisioned, and the pure
suite -- both fall back to the code dict, which is exactly what they answered
before the studio existed.
"""

from services.agent.config.protocol import OFFERED, PROTOCOLS
from services.core import db
from shared.contracts.models import ProtocolVersion

_cache: dict[str, ProtocolVersion] = {}

#: The latest status row per protocol, offered ones only, in publish order.
_OFFERED = """
    select p.version
    from config.protocols p
    join lateral (
        select offered from config.protocol_status s
        where s.protocol_id = p.id
        order by s.id desc limit 1
    ) latest on latest.offered
    order by p.created_at, p.id
"""


def _parse(raw) -> ProtocolVersion:
    return ProtocolVersion.model_validate(raw)


async def get(protocol_id: str) -> ProtocolVersion | None:
    """The version with this id, offered or not; `None` if nothing publishes it."""
    if (hit := _cache.get(protocol_id)) is not None:
        return hit

    pool = db.pool()
    if pool is None:
        return PROTOCOLS.get(protocol_id)

    raw = await pool.fetchval("select version from config.protocols where id = $1", protocol_id)
    if raw is None:
        return None
    version = _cache[protocol_id] = _parse(raw)
    return version


async def offered() -> list[ProtocolVersion]:
    """What may be dispatched now, in the order it was published."""
    pool = db.pool()
    if pool is None:
        return list(OFFERED.values())
    return [_parse(row["version"]) for row in await pool.fetch(_OFFERED)]


async def is_offered(protocol_id: str) -> bool:
    return any(p.id == protocol_id for p in await offered())


def forget() -> None:
    """Drop the cache. Tests use this; production has nothing to invalidate."""
    _cache.clear()
