-- Studio stage 0 · "offered" gets somewhere to live, and a version learns who wrote it.
--
-- `config.protocols` refuses UPDATE, so whether a version may be dispatched
-- cannot be a column on it. It is an event log in its own table instead: the
-- current state is the latest row per protocol, and withdrawing or re-offering
-- a version is one more insert, never a mutation.

-- The trigger function named `config.protocols` in its message. It now guards
-- two tables, so it names whichever fired.
create or replace function config.reject_mutation() returns trigger
language plpgsql as $$
begin
    raise exception
        '%.% is append-only: % is refused. Insert a new row instead.',
        tg_table_schema, tg_table_name, tg_op;
end;
$$;

create table config.protocol_status (
    id           bigint generated always as identity primary key,
    protocol_id  text not null references config.protocols (id),
    offered      boolean not null,
    at           timestamptz not null default now(),
    -- Null for the boot-time seed: nobody decided it, the code did.
    by_email     text
);

create index protocol_status_latest on config.protocol_status (protocol_id, id desc);

create trigger protocol_status_immutable
    before update or delete on config.protocol_status
    for each row execute function config.reject_mutation();

-- Null means seeded from code. The reference is added as a column on an
-- append-only table, which is DDL and not an UPDATE, so the trigger is not hit.
alter table config.protocols
    add column authored_by text references config.accounts (email);


-- ─── the author permission ──────────────────────────────────────────────────
--
-- A permission an account holds, not a role: roles say what kind of account
-- this is (`clinician`, `admin`), and a permission is something it has been
-- *granted* on top. So one person can read the record and author protocols
-- without a second account, and "who may author" is a column rather than a
-- different kind of person.
--
-- A closed list, as `role` is: a typo in a grant must be refused here and not
-- discovered as a studio nobody can open. Extending it is a migration, because
-- granting something is a decision this repo makes and the application never does.

alter table config.accounts
    add column permissions text[] not null default '{}',
    add constraint accounts_permissions_known check (permissions <@ array['author']::text[]);

-- Seeded here, like every account. Accounts are not append-only, so this is an
-- update; `sub` is untouched, so an address already bound to a sign-in stays bound.
update config.accounts
   set permissions = array['author']
 where email = 'adam.mrotek2@gmail.com';
