"""The local development database.

`make dev` used to dial whatever `DATABASE_URL` the `.env` named, which on this
project is the hosted Supabase -- so a half-finished migration, or a test call,
landed in the real record. This is a Postgres in Docker that `make dev` points at
instead: its own container, its own named volume, nothing shared with
`make test-pg` (whose container is thrown away) or with production.

    uv run python scripts/dev_db.py up      # start it, create the database, apply what is new
    uv run python scripts/dev_db.py reset   # delete the volume and start again from the migrations
    uv run python scripts/dev_db.py url

Migrations are applied the way Supabase applies them -- every file in
`supabase/migrations/`, in filename order -- but each is recorded in
`public.schema_migrations` and run once, because several of them (a created
table, a swapped constraint) are not idempotent. A migration added later is
picked up by the next `make dev`.
"""

import asyncio
import subprocess
import sys
import time
from pathlib import Path

CONTAINER = "metafora-dev-pg"
VOLUME = "metafora-dev-pgdata"
PORT = 55433
NAME = "metafora_dev"
URL = f"postgresql://postgres:postgres@localhost:{PORT}/{NAME}"
ADMIN_URL = f"postgresql://postgres:postgres@localhost:{PORT}/postgres"
MIGRATIONS = Path(__file__).resolve().parents[1] / "supabase" / "migrations"


def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


def _ready() -> bool:
    return docker("exec", CONTAINER, "pg_isready", "-U", "postgres", check=False).returncode == 0


def ensure_container() -> None:
    if docker("info", check=False).returncode != 0:
        sys.exit("dev db: Docker is not running -- start it, or `make dev DEV_DB=remote`")
    if docker("inspect", CONTAINER, check=False).returncode != 0:
        docker(
            "run", "-d", "--name", CONTAINER,
            "-e", "POSTGRES_PASSWORD=postgres",
            "-p", f"{PORT}:5432",
            "-v", f"{VOLUME}:/var/lib/postgresql/data",
            "postgres:17",
        )  # fmt: skip
    else:
        docker("start", CONTAINER, check=False)
    # The image restarts once while it initialises, so `pg_isready` alone can
    # answer yes to the first server and then lose the connection to the second.
    for _ in range(60):
        if _ready():
            time.sleep(1)
            if _ready():
                return
        time.sleep(1)
    sys.exit("dev db: Postgres did not become ready")


async def migrate() -> list[str]:
    import asyncpg

    admin = await asyncpg.connect(ADMIN_URL)
    try:
        if not await admin.fetchval("select 1 from pg_database where datname = $1", NAME):
            await admin.execute(f'create database "{NAME}"')
    finally:
        await admin.close()

    conn = await asyncpg.connect(URL)
    applied: list[str] = []
    try:
        await conn.execute(
            "create table if not exists public.schema_migrations "
            "(name text primary key, applied_at timestamptz not null default now())"
        )
        done = {r["name"] for r in await conn.fetch("select name from public.schema_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in done:
                continue
            async with conn.transaction():
                await conn.execute(path.read_text())
                await conn.execute(
                    "insert into public.schema_migrations (name) values ($1)", path.name
                )
            applied.append(path.name)
    finally:
        await conn.close()
    return applied


def up() -> None:
    ensure_container()
    applied = asyncio.run(migrate())
    note = f"applied {len(applied)} migration(s): {', '.join(applied)}" if applied else "up to date"
    print(f"dev db  :{PORT}/{NAME}  {note}")


def reset() -> None:
    docker("rm", "-f", CONTAINER, check=False)
    docker("volume", "rm", VOLUME, check=False)
    up()


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "up"
    {"up": up, "reset": reset, "url": lambda: print(URL)}.get(command, lambda: sys.exit(__doc__))()
