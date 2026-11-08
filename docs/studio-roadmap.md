# Interview creator — staged plan

The studio is the second way a `ProtocolVersion` comes into existence. Releasing it is [`studio-release.md`](./studio-release.md) — start there for the migration. What exists now is described in [`studio-overview.md`](./studio-overview.md). Scope and rationale are in
[`agent-studio.md`](./agent-studio.md) and [`next-features-overview.md`](./next-features-overview.md) §2;
this is the order to build it in and what each stage must prove.

**Status:** 2026-10-12. Stages 0–3 built. Stage 3's proof ran in headless Chromium against the real
bundle with the API stubbed (the validate route calls the real `studio.review`): the warm-up, typed in
from nothing and published, compiles to `WARMUP_V1` ids aside. Not covered yet: `POST /session` starting a
studio-published version end to end, a real author sign-in against Supabase, and the Studio screens in
`make test-e2e` — that is stage 4. Permissions are one table, `shared/auth/policy.py`.

**Goal.** An author builds an interview in the dashboard, publishes it, a clinician dispatches it
from Deployments, and the call runs it, with no commit and no deploy.

## Decisions taken

| | |
|---|---|
| Surface | A **Studio screen inside `frontend/dashboard`**, not a fourth workspace. Reuses sign-in, `/me`, `api.ts`, the router and the tokens. |
| Who | An **`author` permission** an account is granted (`config.accounts.permissions`, set by migration), held on top of a role — *not* a role. (Originally planned as a role; changed once the permission model landed.) Single-step publish: no draft table, no second approver. Browser-side drafts live in `localStorage` only. |
| Scope | Everything in the first cut: sections, questions, all five capture types, red-flag phrases, **per-question flags** (by value and judged), and authored tests stored with the version. No test runner. |
| Withdraw | Yes, by the author role. It affects **new dispatch only**; queued and filed interviews still run and read. |

Why per-question flags are in: `PREOP_CHECK_V2`'s important flags are all question flags, so a studio
without them cannot re-create the one protocol that exercises the product.

## What the code already gives us

`machine.py`, `safety.py`, `concerns.py` and `prompts.py` walk whatever `ProtocolVersion` they are
handed, so the runtime does not change in shape. `config.protocols` is append-only and every interview
pins a version, so "publish" is an `insert` and a filed interview can never move.

## What the code assumes that a studio breaks

- **Protocols are a Python dict.** `PROTOCOLS` / `OFFERED` are imported directly by
  `routes/session.py:127`, `routes/interviews.py` (`GET /protocols`), `dispatch.py:67`, `seed.py` and
  most tests. Runtime lookups must go through the database; the dict stays as the seed.
- **"Offered" has nowhere to live.** `config.protocols` refuses `update`, so offered-state cannot be a
  column on it. It becomes an append-only event log in its own table.
- **Three things every protocol carries unauthored:** `SELF_HARM` at the front of the flags,
  `closing()` as the last question, and `intake_tool(script)` as the tool matrix. They are decisions
  about how a call may treat a patient, and an author must not be able to omit or reword them. The
  author submits a *draft* and the server compiles the version.
- **The rules live in tests, not in the model.** `test_flag_types.py`, `test_safety.py` and
  `test_prompts.py` hold rules a hand-written protocol obeys by discipline. Pydantic accepts a
  version that breaks all of them, so publish has to enforce them (stage 1).
- **`scripts/refresh_protocol.py` disables the immutability trigger.** It must refuse a
  studio-authored row.

---

## Stage 0 · Protocols read from the database

No visible feature. It makes the rest possible and has to be provable on its own.

- `services/core/protocols.py`: `get(id)` and `offered()`. A version is immutable, so `get` caches
  forever with nothing to invalidate. `offered()` reads the status log each time, since it changes.
- Migration: `config.protocol_status (protocol_id, offered bool, at, by_email)`, append-only by the
  same trigger. Current state is the latest row per id. `seed_protocols()` writes an initial
  `offered = true` row for each code protocol that has none.
- Migration: `config.protocols.authored_by` as a nullable reference to `config.accounts(email)`;
  null means seeded from code.
- Switch the call sites above to the registry. `dispatch.py` still validates against *offered*;
  `session.py` still resolves *any* version, offered or not.
- Verify, don't assume, that `reads.py` resolves flags through the stored `version` jsonb and not the
  dict (`tests/test_escalations.py` imports `PROTOCOLS`, which suggests some paths may not).
- **Proof:** the whole suite is green with the dict demoted to seed data, and a protocol inserted
  directly into `config.protocols` (not in the dict) can be dispatched, started, and read back.

## Stage 1 · Draft, compile, validate

The core of the feature. Pure functions, no HTTP, fully testable without a database.

- Contracts: `ProtocolDraft` (label, clinician, sections of questions, red flags minus `SELF_HARM`,
  closing-question flags, urgent timeout and closing sentence, report rules, tests). `AuthoredTest`
  is **structured**, not free text: `says` plus `expect` of `flag_raised(id)` · `call_ends` ·
  `field_captured(key)` · `follow_up`. Free text could never be run later. Add an optional
  `tests: list[AuthoredTest] = []` to `ProtocolVersion` so stored versions keep loading. `make
  contracts`.
- `compile(draft, version_id) -> ProtocolVersion`. The server assigns every id (`s1`/`q1` by
  position, `rf_`/`qf_` slugs from labels, de-duplicated), injects `SELF_HARM` and `closing()`,
  derives `tools` and `report.fields`, and builds `proto_<slug>_v<n>`.
- `validate(version) -> errors, warnings`, refusing publish on any error. Each rule maps to an
  existing test:
  - `end_call` flags carry a `say` and nothing else does; flag ids unique across both lists; a
    protocol with an urgent flag authors `urgent.closing`.
  - `when_value` names a value its enum declares; a text question can only be judged; a flag has at
    least one trigger.
  - `field_key` unique and not the reserved `anything_else`; enums have two or more distinct values.
  - Every `proving_utterance` **trips its own flag through the real gate**, and every
    `proving_answer` resolves the same way. This is deterministic, cheap and already how
    `test_safety.py` works, so the "no runner" line still holds for the model-judged parts.
  - A `when` sentence must not quote a gate pattern (`test_prompts.py`'s rule).
  - Length caps on every string: it all reaches the system prompt and the TTS.
  - Warnings, not errors: a one-word or very common pattern (the false-positive rule in `safety.py`),
    and any `end_call` or urgent flag that has no obvious benign reading.
- `InterviewMachine(version)` constructs and `tool_definitions()` builds, as a last check.
- A prompt preview from the existing prompt builder, so an author sees what the model is told.
- **Proof:** a draft that re-creates `PREOP_CHECK_V2` compiles to a version equal to the hand-written
  one except for ids and tests, and a table of deliberately broken drafts each fail with the right
  message.

## Stage 2 · Routes and the `author` permission

- Migration (as built): add `config.accounts.permissions` (a closed list) and grant `author` to the
  existing clinician; no new role and no second account. (Planned originally as a widened `role`
  check and a seeded author account.) Accounts are not append-only, so this is an `update`; the seed
  rule stands: signing up is not being granted.
- `shared/auth/policy.py`: every permission decision in one table, opened by role *or* permission
  (invariant 5). A route names an action; none writes a role check.
- `routes/studio.py`, guarded at the router: `POST /studio/validate` · `POST /studio/protocols`
  (compile, validate, then insert the version and its offered row in **one transaction**; a unique
  violation on the id retries with the next `n`) · `POST /studio/protocols/{id}/withdraw` and
  `/offer` · `GET /studio/protocols` (every version with status, author, and the count of interviews
  pinned to it) · `GET /studio/protocols/{id}` (for "new version from this").
- The permission is independent of the role: an account may hold both, and neither widens the other.
  A permission is never what lets someone read the record.
- **Proof:** the new routes join `test_auth.py`'s `GUARDED` list (anonymous 401, a clinician without the
  permission 403, with it 200). `test_studio.py` under the postgres marker: publish → appears in `/protocols` →
  dispatches → `POST /session` runs it. Withdraw → dispatch refuses, **but an interview already
  queued against it still starts**. Two simultaneous publishes get two ids.

## Stage 3 · The editor

- A Studio nav entry, rendered only when `/me` says `author` (the server is the real gate).
- **List:** versions with status, author, interviews-run count; withdraw/offer; "new version from
  this".
- **Editor:** sections → questions (ask sentence, label, field key, capture type with enum values as
  chips, `expects_content`, if-unclear, must-capture) → per-question flags (trigger by value or by
  judgement, level, `say` only when it ends the call) → gate red flags (phrases, level, proving
  utterance) → urgent closing → tests table. Reorder with up/down buttons, not drag and drop.
- The false-positive rule from `safety.py` is shown beside the red-flag editor, in the author's
  language, not as a tooltip.
- Inline validation from `/studio/validate` (debounced). A live "what the patient hears, in order"
  pane, and a prompt preview tab.
- Draft kept in `localStorage` as a convenience only; publishing is the only server write.
- Generated types from `shared/contracts/src`, never hand-edited (invariant 1).
- **Proof:** re-create the warm-up protocol in the browser from nothing and publish it.

## Stage 4 · End to end, and the docs

- Author publishes in the browser → clinician dispatches it → `tests/e2e/patient.py` runs a
  synthetic call through it → the review screen shows its questions → a flag it authored shows on
  the escalation band. **This is the Done criterion.**
- Correct `agent-studio.md` (it still says accounts and storage do not exist), the `CLAUDE.md` map,
  and `system-map.md`; point `refresh_protocol.py` at code-seeded rows only.

## Ordering

0 → 1 → 2 → 3 → 4, in that order. Stages 0 and 1 have no UI and carry nearly all the risk; stage 3 is
the largest by effort but the least risky. Stage 0 touches the same call paths triage §2–3 will
instrument, so land it before they start rather than alongside.

## Still open (small, decide as they arrive)

1. **Author also a clinician?** Planned as separate roles. If one person should do both in the demo,
   the choice is a second account, not a role that can read the record.
2. **Pattern strictness.** A minimum pattern length is an error or a warning? Starts as a warning.
3. **Version labels.** Free text from the author, or generated from `label` + `n`? Starts generated.
