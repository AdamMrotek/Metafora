# Studio — release plan

What has to happen, in what order, when the studio ships. Written while the feature is being built
so the end of it is a checklist and not an archaeology exercise. What the studio *is* is in
[`studio-overview.md`](./studio-overview.md); the order it is being built in is
[`studio-roadmap.md`](./studio-roadmap.md).

**Status (2026-10-12):** nothing here has been done to any hosted environment. The migration below
has been applied to a throwaway Postgres (`make test-pg`) and to the local dev database
(`make db-up`), and **never to the hosted Supabase project**.

## 1 · The migration — required, and it comes first

One file, `supabase/migrations/20261012100000_protocol_status.sql`. It is additive and does three
things:

| | |
|---|---|
| `config.protocol_status` | new append-only table: whether a version may be dispatched. Current state is the latest row per protocol. |
| `config.protocols.authored_by` | new nullable column referencing `config.accounts(email)`. Null means seeded from code. |
| the `author` permission | new `config.accounts.permissions text[]` column (closed list: only `author`), granted to `adam.mrotek2@gmail.com`. **Not a role** — the role check is unchanged. |

It also replaces `config.reject_mutation()` so the append-only message names whichever table fired.

**Not idempotent.** It creates a table and swaps a constraint. Apply it once. `scripts/dev_db.py`
records what it has applied locally; Supabase's own migration history does the same for
`supabase db push`.

**It must be applied before the new backend boots.** `lifespan` calls `seed_protocols()`, which now
inserts into `config.protocol_status`; against a database without the table the API fails at
startup with `relation "config.protocol_status" does not exist` and never serves a request. This
already happened once, on `make dev` against the hosted project.

### How to apply

- `supabase db push` from the repo root (the project must be linked: `supabase link`), **or**
- paste the file into the Supabase SQL editor and run it once.

### Checks that it worked

```sql
select to_regclass('config.protocol_status');                     -- not null
select column_name from information_schema.columns
  where table_schema='config' and table_name='protocols' and column_name='authored_by';
select email, role, permissions from config.accounts
  where 'author' = any(permissions);                              -- the seeded author (a clinician)
select count(*) from config.protocol_status;                      -- 0 until the new backend has booted once
```

## 2 · Console steps no migration can do

- **None for the account.** The permission is granted to `adam.mrotek2@gmail.com`, which is already a
  clinician with a Supabase user. To grant it to someone else, add their address to the `update` in
  the migration *before* applying it (or in a later migration) — and they need a Supabase user and a
  `config.accounts` row like any account.
- Nothing else: **no new environment variable and no new secret.** `scripts/preflight.py` needs no
  change for the studio.

## 3 · Order of release

1. **Migrate** the hosted database (§1). Safe on its own: the old backend ignores the new table,
   the new column and the new role.
2. **Deploy the backend.** On first boot `seed_protocols()` writes `offered = true` for each of the
   three code protocols. `/health` and a sign-in as a clinician are the smoke test; nothing about
   the patient path changes.
3. **Deploy the dashboard** (Vercel). It calls `/studio/*` and reads `permissions` from `/me`. Shipped
   before step 2 it would show a Studio nav entry that 404s, and a clinician's `/me` would lack
   `permissions`, which hides every screen — so the order is not optional.

`deploy.yml` runs **no migration step** today: it preflights secrets, deploys, smokes and rolls back
the backend. Until that changes, step 1 is a human action and the release is not "merge to main".
Decide before shipping whether to add `supabase db push` ahead of the build, or a preflight check
that the expected tables exist, so a deploy against an un-migrated database fails in CI and not at
boot.

## 4 · Verifying a release

After step 3, as the account holding the permission (a real sign-in, which has not yet been tried against Supabase):

- [ ] `/studio` lists the three seeded versions as *Offered*, authored by "seeded from code".
- [ ] "New version from this" on `proto_preop_check_v2` opens a draft that validates clean.
- [ ] Publish a throwaway protocol; it appears in the list with the author's address.
- [ ] It appears in Deployments' *what* select, and the same account still sees Dashboard, Patients and
      Deployments (the permission adds the studio; it does not replace the role).
- [ ] Dispatch it, open the link, and the call asks the authored questions (this is the stage-4
      end-to-end proof).
- [ ] Withdraw it: gone from Deployments, but the queued call still starts and a filed one still reads.
- [ ] As a clinician *without* the permission, there is no Studio link and `/studio` says "Not available
      to your account"; `GET /studio/protocols` answers 403 naming the author permission.

## 5 · Rolling back

- **Code:** redeploy the previous backend and dashboard. Both are compatible with the migrated
  schema, which is why the migration goes first.
- **Published protocols cannot be deleted** — `config.protocols` is append-only by trigger, on
  purpose, because every interview pins one. Take a bad version out of use with *Withdraw*; it
  stays readable for anything already filed against it.
- **The migration** is not normally rolled back. If it must be, in this order, and only with no
  status rows that matter:

  ```sql
  drop table config.protocol_status;
  alter table config.protocols drop column authored_by;
  alter table config.accounts drop column permissions;   -- also drops its check constraint
  ```

  A database that has published a studio protocol keeps its `config.protocols` row either way, and an
  older backend resolves it from the code dict, which does not know it — so roll back the migration
  only before anything has been published.

## 6 · Before this can be called finished

From [`studio-roadmap.md`](./studio-roadmap.md) stage 4, and from what building stages 0–3 turned up:

- [ ] A real call through a studio-published version, end to end (`tests/e2e/patient.py`), and the
      review screen and escalation band showing its questions and an authored flag. **The Done criterion.**
- [ ] A real author sign-in against Supabase.
- [ ] A migration step or check in `deploy.yml` (§3).
- [ ] `scripts/refresh_protocol.py` refuses a studio-authored row (it disables the immutability
      trigger, so it must only touch code-seeded ones).
- [ ] The browser proof script under `make test-e2e`.
- [ ] Docs: `agent-studio.md` still says accounts and storage do not exist; `CLAUDE.md`'s map and
      `system-map.md` need the studio.
- [ ] Decide the open questions: whether any author may withdraw any version (today only their own),
      whether a studio-only account is ever wanted (it would need a role that reads nothing), and
      whether `admin` should see more than a clinician does.

## Local development

`make dev` now uses a **local Postgres in Docker** instead of the database the `.env` names, so a
half-applied migration or a test call never reaches the hosted project.

- `make db-up` starts it (also run by `make dev` / `make api`) and applies any migration it has not
  seen. Container `metafora-dev-pg`, volume `metafora-dev-pgdata`, `localhost:55433/metafora_dev`.
- `make db-reset` throws it away and rebuilds it from the migrations.
- `make dev DEV_DB=remote` uses the `.env` database instead.
- Sign-in still goes to the hosted Supabase Auth (`SUPABASE_URL`), and `config.accounts` is the
  *local* table, seeded by the migrations, so the dev accounts are the seeded ones and `sub` binds on
  first sign-in as it does anywhere.
