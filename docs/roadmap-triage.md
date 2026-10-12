# roadmap triage

What to do next, and why in this order. [`roadmap.md`](./roadmap.md) is what is left to build;
this is the decision about sequencing it. The next piece of work is **observability, error
logging and error handling**: seeing where the system is slow, seeing where it breaks, and making
it break gracefully.

**Status:** 2026-10-12.

**Premise.** The app will probably never have real users, so there is no traffic to learn from.
The aim is to practise real-world operations, and the cheapest way to get signal is to generate it:
synthetic calls (`tests/e2e/patient.py`) with deliberately injected faults. Everything below is
built so those runs produce evidence, and that evidence decides what to harden next.

**Ground rules.** Same app, same database, no separate service. Invariant 3 holds throughout:
telemetry and error records carry durations, counts, ids and error *types*, never clinical
content, transcripts, prompts or provider payloads.

---

## Order

1. **Latency** (§1): measure how slow, as percentiles.
2. **Error logging** (§2): make every failure visible, including the ones hidden today.
3. **Error handling** (§3): decide what each failure does to the call, then harden the worst.
4. **Fault injection and drills** (§4): drive 1–3 with synthetic calls; its findings rank step 3.
5. **Alerting and runbook** (§5): act on what 1–2 now show.

Then, separately: 5b·3 (the protocol-wide model red-flag detector, which wants its own design
pass) **or** `services/comms/` telephony (the route the product is really for; large). Pick by who
the demo is for.

**Deferred, on purpose:** staging and prod separation, branch protection beyond required checks,
secret rotation, restore drills, supply-chain scanning beyond Dependabot, read-audit logging,
policies and a control matrix, audio retention, ABAC/RLS, the agent studio. They are real
operations skills and stay in scope for later; none of them tells you where the *product* breaks.

---

## 1 · Latency (how slow)

Most of the capture exists. `observer.py` emits a `latency.turn` event per turn with
`endpoint_wait`, `llm_first_token`, `tts_first_audio`, `perceived_first_sound` and `stt_ready`, all
measured on `time.monotonic()` and persisted through `session_log.py` to the JSONL and
`transcript.events`. What is missing is aggregation and the tail.

- **Capture.** Add `turn_index` and the question id to `latency.turn`, so question 7 can be compared
  with question 1. Emit a `timed_out: true` row for a turn that never reaches a first sound; today
  `_log_latency` skips those, and they are exactly the tail.
- **Store.** Append-only `metrics.turn_latency (interview_id, turn_index, stage, ms, at)`, written
  through the same queued writer as `transcript.events` so a slow insert cannot stall a reply, and
  so the operator route never scans the clinical transcript table.
- **Aggregate.** `services/core/telemetry.py`, a sibling of `reads.py` rather than part of it:
  `reads.py` is the clinician's caseload-scoped SQL (Invariant 5) and latency is not about anyone's
  caseload. p50/p95/p99 per stage, per day, per question index; completion and timeout rate.
- **Expose.** `GET /telemetry/latency` behind a new `operator` role granted by a seeding
  migration, like every other role (signing up must not be granting). JSON first; a dashboard
  screen only if wanted.
- **The number that matters** is `perceived_first_sound`: the patient stops talking, then hears a
  voice. The stage split says where the tail comes from.
- **Proof:** a p95 and p99 per stage read from a few hundred synthetic turns.

## 2 · Error logging (what broke)

The gap: per `CLAUDE.md`, Sentry is given no request bodies and drops anything raised inside
`services/agent/`, so a Groq timeout or a TTS failure mid-call never reaches it. That was the right
default for a clinical product and leaves the conversation, where most failures will happen,
unobserved. (Read the filter in `app.py` before changing it; the change must be provably
content-free.)

- **Scrub instead of drop.** Capture an agent-side failure as a structured record: error class,
  stage (`stt` / `llm` / `tts` / `tool` / `livekit` / `db`), provider, HTTP status or code,
  retry count, session id, turn index, duration. No exception message, arguments, prompt, reply or
  transcript. An allowlist of fields, not a blocklist of bad ones.
- **Taxonomy.** One small enum of failure kinds, so the same fault is always the same label:
  `timeout`, `rate_limited`, `provider_5xx`, `provider_4xx`, `disconnect`, `bad_output` (the model
  answered without the tool), `db_unavailable`.
- **End reason on every call.** Every call is filed under why it ended (the lifecycle already
  settles this in `_run`'s `finally`); add the failure kind when the reason is an error, so
  "ended by error" is countable by cause.
- **Where it goes.** Sentry for the scrubbed failures (no fourth egress), and counters in
  `metrics` for rates, so an error rate is a query and not a dashboard-only number.
- **Proof:** an injected Groq timeout shows up as one scrubbed record with the right stage and
  kind, and a test asserts no field outside the allowlist can be set.

## 3 · Error handling (what it does about it)

Logging says a failure happened; handling decides what the patient experiences. This is the
mid-call resilience work in `roadmap.md` §6+, ordered by what §4 finds. For each failure kind, decide
and write down one of: retry, degrade, apologise-and-continue, or end cleanly with a reason.

- **Provider outage.** A bounded retry with a timeout budget shorter than the patient's patience;
  past it, a spoken apology and a clean end that is filed as incomplete, never a silent dead line.
- **Patient drops (mobile data at question 7).** Reconnect and attach-and-resume: the record so far
  is already durable, so the question is whether the same link resumes where it stopped.
- **`bad_output`.** The invariant (one pass, answering through the tool) means a reply without the
  tool call is a defect; define what the call does instead of speaking unrecorded text.
- **Database down.** What the call does when the record cannot be written: it must not say a thing
  was saved when it was not.
- **Never worse than silence.** Whatever the case, the patient is told something and the
  interview is filed in a state a clinician can see.
- **Proof:** each kind in the taxonomy has a test that injects it and asserts the outcome.

## 4 · Fault injection and drills

This is how §1–3 get data when no one is calling. Drive `patient.py` against a live backend while
injecting, one at a time:

- the patient's network drops at question 7, and again mid-reply;
- Groq STT, LLM and TTS each slow (a few seconds) and each failing outright;
- all three concurrency slots full, then a fourth call;
- the database connection severed during a call;
- a call abandoned without hanging up.

Record what the latency tail did, what was logged, and what the patient would have heard. Gaps
between "what should have happened" and "what did" become the work in §3. One incident, end to end,
gets a short blameless postmortem: timeline, what the system did, what was expected, what changes.

- **Proof:** a written findings list, and each fix has a regression test that fails without it.

## 5 · Alerting and runbook

- An external uptime check on `/health` (the one signal that survives the backend being down).
- Alerts on error rate by kind, `timed_out` rate, and slots in use out of three.
- A one-page runbook: for each alert, what it means, what to look at, what to do.
- **Proof:** an alert that fired during a drill, was acted on, and appears in the postmortem.

---

## Why this order

Measurement first, because the rest is guesswork without it. Logging before handling, because
you cannot choose a sensible behaviour for a failure you cannot see, and the agent's failures are
currently invisible. Fault injection drives the handling work instead of leaving it to intuition.
Alerting last because it needs the signals from §1–2 to exist.
