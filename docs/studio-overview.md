# Studio — as built

The studio is the second way a `ProtocolVersion` comes into existence. The first is a Python
object in `services/agent/config/protocol.py`; this is an author building one in the dashboard,
publishing it, and a clinician dispatching it with no commit and no deploy.

This page describes what exists. The order it was built in, and what is still to do, is
[`studio-roadmap.md`](./studio-roadmap.md). The original scope and rationale are in
[`agent-studio.md`](./agent-studio.md) (written before any of this existed, so read it for *why*,
not for *what is there*).

**Status (2026-10-12):** stages 0–3 built. Stage 4 — a real call through a studio-published
version, and the docs sweep — is not.

## The shape of it

```
 author ─ Studio screen ─▶ POST /studio/validate ─▶ compile_draft ─▶ validate ─▶ verdict + prompt
                      └──▶ POST /studio/protocols ─▶ (same, then one transaction)
                                                       ├─ config.protocols        the version
                                                       └─ config.protocol_status  offered = true

 clinician ─ Deployments ─▶ GET /protocols ─▶ protocols.offered() ─▶ dispatch ─▶ queued interview
 patient link ─▶ POST /session ─▶ protocols.get(interview.protocol_id) ─▶ the call runs it
```

The runtime did not change shape. `machine.py`, `safety.py`, `concerns.py` and `prompts.py` walk
whatever `ProtocolVersion` they are handed. What changed is where the version comes from.

## Draft, compile, validate — `services/core/studio.py`

Pure functions: no HTTP, no database, nothing awaited.

An author submits a **`ProtocolDraft`**: the part of a protocol they may decide. Everything a call
may do to a patient that is *not* a per-script choice is added by the server when it compiles, and
cannot be omitted or reworded:

| Added by `compile_draft` | |
|---|---|
| `SELF_HARM` | first red flag, unchanged, always |
| `closing()` | the last question: "anything else you would like to talk about?" |
| `intake_tool(script)` | the tool matrix |
| every id | `s1`/`q1` by position; `rf_`/`qf_` slugs from labels, de-duplicated; `proto_<slug>_v<n>` |
| `report.fields` | derived from the questions |

The version is labelled `"<label> v<n>"`, with `n` one above the highest already published under
that label.

**`validate(version)`** returns errors (refuse publish) and warnings (shown, never refuse). Each
rule stands in for a test that a hand-written protocol obeys by discipline:

- `end_call` flags carry a `say` and nothing else does; flag ids unique across both lists; a
  protocol that can raise an urgent flag authors `urgent.closing`, which promises contact and says
  nothing about why.
- A `when_value` names a value its enum declares; a free-text question can only be judged; a flag
  has at least one trigger.
- Field keys are unique, lower-case, and not the reserved `anything_else`; an enum has two or more
  distinct values.
- Every red flag's `proving_utterance` **trips that flag through the real gate**.
- A judged `when` sentence must not quote a phrase a red flag listens for.
- Length caps on every string, since all of it reaches the prompt or the TTS.
- Authored tests: targets must exist, and a `flag_raised` test against a red flag is checked
  against the gate now.
- Last, `InterviewMachine(version)` constructs, `tool_definitions()` builds, and the prompt renders.
- Warnings: one per flag whose phrases include single words (the gate has no negation, so "no
  cough at all" trips `cough`), with the cost spelled out for flags that end a call or owe a
  decision.

`review(draft, n)` compiles and validates in one step. A draft that cannot even be built (a flag
with no trigger) comes back as an error in the author's terms, not a stack trace.
`to_draft(version)` is the inverse of compile — the injected parts are taken back out — and is what
"new version from this" opens.

**Authored tests** are structured (`says` + `expect` of `flag_raised` · `call_ends` ·
`field_captured` · `follow_up`), stored on the version, and **not run**: there is no test runner. A
test names a flag by its *label*; the server resolves it to the id it assigns.

## Dynamic wording — `services/agent/template.py`

The introduction (`ProtocolDraft.opening`; empty means the standard one) and every question's `ask`
may name three things a call fills in: `{patient}` (first name), `{practitioner}` (the display name of
the clinician who dispatched the call, else the protocol's authored clinician) and `{visit_date}` (the
interview's `scheduled_for` as a day on the London calendar, "Thursday 15 October").

- `validate` refuses any other `{name}`, and any placeholder in a sentence said verbatim (flag `say`,
  the urgent closing, the clinician fields). A protocol that uses `{visit_date}` earns a warning.
- The same `render` serves the spoken opening (`lifecycle._speak_opening`), the system prompt and the
  studio preview, so what an author previews is what is said.
- `dispatch.create_interview` refuses a protocol that uses `{visit_date}` without a `scheduledFor`;
  `GET /protocols` carries `needsVisitDate` so the composer makes the slot required.
- The practitioner is recorded as `clinical.interviews.dispatched_by` (migration `20261013100000`).
  Interviews from before it, and the demo path, fall back to the authored clinician; a call with no
  date says "your appointment day" rather than nothing.

Not done: a time of day (`{visit_time}`), and a past `scheduledFor` is not refused.

## Protocols come from the database — `services/core/protocols.py`

`get(id)` resolves *any* version, offered or not, and caches forever on a hit (a version is
immutable; a miss is never cached, since the studio may publish it a moment later). `offered()`
reads the status log each time. With no database both fall back to the code dict, which is what
`make dev` on a laptop and the pure suite use. The dict is now seed data.

`dispatch.py` and `GET /protocols` ask for what is *offered*; `routes/session.py` resolves *any*
version, so a withdrawn version never strands a call that is already queued against it.

## Storage

- `config.protocols` — append-only by trigger. New column `authored_by` references
  `config.accounts(email)`; null means seeded from code.
- `config.protocol_status (protocol_id, offered, at, by_email)` — append-only by the same trigger.
  Current state is the latest row per protocol. Withdrawing or re-offering is one more insert.
  `seed_protocols()` writes `offered = true` for a code protocol only if it has no row at all, so a
  restart cannot re-offer a version someone withdrew.

## Routes — `services/core/routes/studio.py`

Behind the `studio.read` action at the router. Nothing here reads the clinical record; the one
per-interview thing is a *count*.

| | |
|---|---|
| `POST /studio/validate` | verdict, the assistant prompt, and what the patient hears. Writes nothing. |
| `POST /studio/protocols` | compile, validate, insert version + offered row in one transaction. A unique violation retries with the next `n`. A refusal is a 422 carrying the report. |
| `GET /studio/protocols` | every version: status, author, interviews pinned, and `canChange` for this caller |
| `GET /studio/protocols/{id}` | the draft that compiles back to it |
| `POST …/{id}/withdraw`, `…/offer` | new dispatch only. Idempotent, serialised by an advisory lock. |

Withdrawing affects **new dispatch only**: a call already queued still starts, and a filed one
still reads.

## Permissions — `shared/auth/policy.py`

All permission logic is one table. A route names an *action*; the table says who may take it and,
where it depends on what is being touched, which attributes of the user and the resource must line
up. An account has two kinds of attribute: a **role** (what kind of account: `clinician`, `admin`)
and **permissions** (what it has been granted on top: `author`). Two questions, kept separate:
**the door** (may this account take this action at all — by role or by permission) and **the row**
(may it take it on *this one*).

**`author` is a permission, not a role.** The four studio actions — `studio.read`,
`studio.validate`, `studio.publish`, `studio.change_status` — are opened by that permission and by no
role. It is held *in addition to* a role, so one account can read the record and author protocols,
and holding it neither adds to nor takes from the role's reach. It lives in
`config.accounts.permissions` (a closed list, set by migration and never by the application); the
seed grants it to `adam.mrotek2@gmail.com`, so no second account or Supabase user is needed.

Attribute rule: someone holding the permission may withdraw or re-offer a version they wrote, or one
seeded from code (no author), and nobody else's. Enforced with `enforce(user, "studio.change_status", {"author": …})`
and surfaced to the UI as `canChange`.

`GET /me` returns `actions` — the table read for that caller — and the dashboard draws screens and
buttons from it, never from a role's or a permission's name. (`permissions`, the grants themselves,
is returned too, for display.) `tests/test_policy.py` calls every route in the
OpenAPI schema as an account that holds nothing and demands a 403; a new route that forgets its
guard fails there.

## The editor — `frontend/dashboard/src/screens/Studio*.tsx`, `studio/`

- **`/studio`** the list. **`/studio/new`** a blank draft; **`/studio/new?from=<id>`** a new version
  from a published one.
- The page is the structure of a protocol, top to bottom: who is calling → sections → questions
  (capture type, choices as chips, flags raised by an exact answer or judged) → the closing
  question's flags → red flags (with the false-positive rule beside them) → the urgent follow-up →
  report rules → tests. Reordering is up/down buttons.
- The sidebar is the server's opinion of the draft as it stands, debounced: **Checks**, **Patient
  hears**, **Prompt**. Publish is disabled until the check has settled with no errors.
- The draft lives in `localStorage` only, as a convenience, and every access is wrapped because it
  can throw. Publishing is the only write.
- Types come from `shared/contracts/src`, generated (`make contracts`), never hand-edited.

Routing is role-aware: `access.ts` maps each screen to the action it needs. The bare `/` redirects
an account to its own home (`/studio` for an account that holds the permission but cannot read the record); unknown paths redirect home, replacing the
history entry; a page the account may not open says so rather than bouncing silently. The shared
record and the red-flag band load only for accounts that can read the record.

## What is tested, and what is not

- `tests/test_studio_compile.py` — a draft re-created from each of the three code protocols
  compiles back to it (ids aside); 19 deliberately broken drafts each fail with the right message.
- `tests/test_policy.py` — the table, the attribute rules, and the every-route property.
- `tests/test_protocols.py`, `tests/test_studio.py`, `tests/test_policy_pg.py` (`make test-pg`) —
  a protocol the dict has never seen publishes, offers, dispatches and reads back; withdraw stops
  new dispatch but not a queued call; simultaneous publishes get distinct ids; another author's
  version is refused; the SQL scope and the Python rule agree.
- The editor was driven in headless Chromium against the real bundle with the API stubbed (only
  `/studio/validate` ran real server code): from-nothing warm-up compiles to `WARMUP_V1`. That
  script is not in the repo.

**Not covered:** `POST /session` starting a studio-published version end to end; a real author
sign-in against Supabase; the Studio screens under `make test-e2e`; running authored tests.

## Decisions taken, and still open

Taken: a Studio screen inside the dashboard rather than a fourth workspace; `author` as a permission
an account is granted, not a role; single-step publish (no draft table, no second approver); the first cut includes per-question
flags, because `PREOP_CHECK_V2`'s important flags are all question flags; withdraw is by the author
role and affects new dispatch only.

Open: whether a minimum phrase length is an error rather than a warning (starts as a warning);
whether a studio-only account (the permission with no record role) is ever wanted — the schema has
no role for it yet; whether any author may withdraw any version (currently only their own); whether `admin` should
see more than a clinician does (currently identical).
