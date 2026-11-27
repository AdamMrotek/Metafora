# Three light touches — product proposal

**Status:** proposal, 27 November 2026. Not staged; each section ends with what a stage plan would
have to settle. Written after a planning session that started from "add a slow, smart model beside
the fast one" and ended here instead — the last section says why.

Three small additions that make the product visibly smarter for the patient, the clinic and the
author, without a second model in the live call. Each reuses something the code already does, and
none of them touches the latency path or the one-pass invariant (CLAUDE.md, invariant 2).

| | What changes for the user | Who feels it | Builds on | Size |
|---|---|---|---|---|
| **1. Skip rules** | A patient is never asked a question an earlier answer made pointless; the record says *N/A, and why* | Patient, clinician | Enum answers, `QuestionFlag.when_value` | Small |
| **2. Drafting assistant** | An author describes an interview in a sentence and gets an editable draft that has already passed the publish validator | Author, the demo | `ProtocolDraft`, `studio.review` | Small–medium |
| **3. Rebooking request** | A patient who can't make the slot says when they can; the unit gets a ready-to-act item instead of a phone call to make | Patient, admin staff | 1, plus `soft_review` and the escalation band | Small |

Sizes are relative, not estimates. 3 depends on 1; 2 depends on nothing here.

---

## 1 · Skip rules — never ask a question an answer has already made pointless

**The product problem.** A protocol today can do two things after an answer: carry on, or stop.
`PREOP_CHECK_V2` already uses the stop. `qf_attendance_cannot` fires on
`attendance = cannot_attend`, ends the call, and says *"I'll stop here rather than take you through
the rest"* — because fasting times and escorts are questions about an operation that is no longer
happening. That was the right call with the tools available, and it shows the two gaps:

- **There is no middle.** The script cannot drop the questions that no longer apply *and keep
  going*. The patient who can't come on Thursday is exactly the one with something left to say —
  when they *can* come (see 3) and whether anything else is wrong — and the only way to stop asking
  about fasting is to hang up.
- **A stopped script reads as a failed one.** The unasked fields have no value, so the review row
  shows `1/6 captured`. A clinician cannot tell "five questions were irrelevant" from "the call
  broke after one", and has to open the transcript to find out.

The same shape appears in any protocol with a gate question: *"Any pain since discharge?" → no →*
the pain score and location questions are noise. Today an author either asks them anyway, which
makes the call feel like a form, or writes two protocols.

**The proposal.** An author declares, on a question with a closed answer set, *when the answer is X,
skip these sections*. The machine walks past them, files each skipped field as **not applicable**
with the rule that skipped it, and carries on to the next question that still applies.

```
attendance = cannot_attend  →  skip "Before you come in"  →  ask the rebooking and closing questions
```

It is deliberately the same shape as a value-triggered flag: a lookup on an enum member the model
already classifies into (`answer`), decided in our process, not by the model. The model's job stays
what it is reliable at — *which of these three values did the patient mean* — and what follows from
that is the protocol's, written down in advance and visible in the studio.

**Why this is not a job for a smarter model.** The planning session started there: a slow reviewer
that can skip questions or end calls when an answer doesn't make sense. Three reasons against:

- **It is late.** An asynchronous verdict lands after the fast pass has already asked the next
  question — the one it was meant to prevent.
- **It is unauditable.** A record with gaps a model chose cannot be traced to a rule a clinician can
  read. A skip rule is one line in the protocol version the interview pinned.
- **Its false positive is the wrong kind.** `safety.py`'s rule — a flag is legitimate only if acting
  on a false positive is still acceptable — rules out hanging up on a confused patient because an
  answer "didn't make sense". The machine already handles that case: ask once more, then record what
  they said (`machine.press`).

**What the user gets**

- *Patient* — a shorter call that sounds like it is listening. Nobody is told fasting times for an
  operation they have just said they cannot attend.
- *Clinician* — a record that reads complete: `6/6 · 2 not applicable`, with the reason on the row,
  and no false entries on the *incomplete* tile (`reads._COUNTS` counts `captured < total`).
- *Author* — branching protocols without a second version, and a cleaner home for the stop
  `qf_attendance_cannot` uses today: skip, then close, rather than end mid-script.

**Scope**

- `shared/contracts/models.py` — a `SkipRule` on `Question` (`when_value`, `skip_sections`), plus
  the draft shape for the studio; `make contracts`.
- `machine.py` — `advance` steps over skipped states and files them. A skipped field has a status
  of its own in `clinical.results`, never an empty value, so it cannot be mistaken for a miss.
- `tools.py` — `_advance` records the skip as a `StateTransition` carrying the rule id.
- **The model has to be told.** Today it works out where it is by reading the transcript against
  the full question list in the system prompt; nothing tells it the current question. With skips
  that guess goes wrong — it would ask about fasting anyway, and the matrix would refuse the
  capture. So the tool result carries the next question (`{"ok": true, "recorded": "attendance",
  "next": "rebook_window — When would suit you instead?"}`), and the prompt says some questions may
  be skipped and the result is the authority. This is worth having without skips too.
- `studio.py` — validation: the target section exists, comes after the rule, and is not the closing
  section, which an author cannot skip any more than they can delete it.
- Dashboard — *not applicable* rendered on the review composer and in the capture meter.

**How we know it worked.** In the session log, no question from a skipped section is ever asked
after its rule fired (checkable over `logs/` and `transcript.events`). Turns per call drop for
patients who trip a rule. Clinicians stop opening transcripts to explain short records.

**To settle before staging.** Whether a patient who changes their mind ("actually, I can make it")
un-skips — the honest answer may be *no in v1, record what they said, and let the human sort it
out*. Whether a skip may also target single questions, or only sections.

---

## 2 · Drafting assistant — a protocol from a sentence

**The product problem.** The studio works (stages 0–3), but it starts from a blank form and asks an
author to know the model: five capture types, which questions want an enum, what makes a good
judged flag, what `when_value` is for, why a condition must not quote a phrase the gate already
matches, and a `proving_answer` on every flag. A clinical lead who knows exactly what the unit
needs to ask can still spend an hour producing a first draft — and the first draft is where most
people give up on a new tool.

**The proposal.** A *Describe this interview* box at the top of the studio editor. The author writes
something like *"pre-op check for day-case knee arthroscopy: confirm they're coming, escort home,
fasting, stopped their blood thinners, anything new"*. The server asks a model for a
`ProtocolDraft`, runs it through the same `studio.review` that publish runs, and opens the editor on
the result with the report alongside. The author edits and publishes exactly as today.

The model writes a **draft**, never a version. Everything a call may do to a patient that is not a
per-script choice is still added by `compile_draft` and cannot be authored, generated or omitted:
`SELF_HARM` at the front of the flags, `closing()` as the last question, the tool matrix, every id.
Publishing still takes a person with the `author` permission.

**What the user gets**

- *Author* — time to a first working protocol drops from an hour of form-filling to a few minutes of
  editing. Every generated flag arrives with a `proving_answer`, so every flag arrives with a test
  the validator can run — better coverage than most hand-written drafts get.
- *The product* — the strongest demo of the three: type a sentence, watch an interview appear, ring
  yourself with it. It also makes the studio self-serve for a new clinic, which it is not today.
- *Quality* — the assistant can be shown `PREOP_CHECK_V2` (through `studio.to_draft`) as its worked
  example, so the house style — enums where the answer is closed, judged flags worded around the
  gate's own phrases — is the default rather than something each author rediscovers.

**Guardrails**

- Same validator, same compiler, same publish path. A generated draft is only ever a starting point
  in the author's browser.
- **One bounded repair.** If `studio.review` returns errors, the model sees the report once and
  tries again; a second failure opens the editor with the errors showing. Same rule as the one
  re-run a refused tool call gets in `pipeline.py`.
- A new policy action, `studio.draft`, in `shared/auth/policy.py` (invariant 5), so the route is
  covered by `test_policy.py` like every other.
- **No patient data in the request.** The prompt is the author's description and the draft schema.
  That keeps it outside invariant 3 and makes the provider choice smaller than it would be for
  anything in the call path.

**Scope**

- `POST /studio/draft` in `routes/studio.py`; the generation prompt and its worked example in
  `services/core/`, next to `studio.py`.
- A button and a loading state in `StudioEditor.tsx`; the result goes through the existing draft
  state in `studio/draft.ts`, so autosave and validation need nothing new.
- Prerequisite: **studio stage 4** — a studio-published version running a call end to end. A
  generator that produces protocols faster than the path they run on is tested is the wrong order.

**How we know it worked.** The share of generated drafts that pass `studio.review` on the first try;
how much an author changes before publishing; time from opening the studio to a first publish.

**To settle before staging.** The provider. Groq's `gpt-oss-120b` keeps the egress list at three;
another provider is a fourth named egress, though one that carries no patient data. Whether v2 is
conversational ("add a question about allergies") or stays one-shot.

---

## 3 · Rebooking request — capture when they *can* come

**The product problem.** When `qf_attendance_cannot` fires today, the patient hears *"I'll make sure
the unit contacts you to rebook"* and the call ends. The unit now has a phone call to make, to a
patient who was on the line a minute ago, to ask the one thing the call could have asked. The same
is true of `qf_attendance_at_risk`, the softer case: the record says the slot is in doubt but not
what would fix it. `example-interview.md` already describes where this lands — a decision owed
*proceed / move / cancel*, by a human, before the unit closes — without the information the human
needs to make it.

**The proposal.** With skip rules (1), `cannot_attend` no longer ends the call. It skips *Before you
come in* and goes to a short rebooking section: *"When would suit you instead?"*, recorded in the
patient's words, then the closing question. A `soft_review` flag, *Rebooking requested*, puts it on
the escalation band with the patient's availability on the row. A person books the slot.

Most of this is authoring, not code: a section, a question and a flag in `PREOP_CHECK_V2`, plus the
skip rule from 1. The optional code is the lighter review composer `example-interview.md` asks for —
*actioned / rebooked / cancelled* rather than a clinical impression and an irreversible signature.

**What the user gets**

- *Patient* — one conversation instead of a call and a call-back, and the sense of being dealt with
  rather than told someone will be in touch.
- *Admin staff* — a worklist item that already says *when*, so the call back becomes a confirmation,
  or a text, rather than an open question.
- *The unit* — a freed slot surfaces as soon as the call ends, with what is needed to fill it.

**Why not real booking yet.** Booking against a clinician's diary means a source of truth for the
schedule — in practice the trust's patient administration system — plus slot holds, double-booking
and cancellation, and a write with real consequences. It is a fourth egress and an integration
project, and it turns the product from intake into scheduling. This step captures the demand first:
if rebooking requests pile up on the band, that is the evidence the integration is worth building,
and the captured availability is the input it would need anyway.

**How we know it worked.** Rebooking requests that carry a usable time window; how long a cancelled
slot takes to be rebooked, before and after (a manual measure, at first).

**To settle before staging.** Free text or a closed set (days × morning/afternoon) — a closed set
lets the band sort by it and lets a future booking integration read it; free text is what patients
actually say. Whether the review composer change ships with this or later.

---

## Order, and what is left out

**Order.** 1, then 3, which is mostly a protocol edit on top of it. 2 runs in parallel, after studio
stage 4.

**Left out, on purpose**

- **A slow reviewer model beside the fast one.** Its remaining value once skip rules exist is the
  5b·3 gap: concerns raised on turns that record nothing — off-topic disclosures, plain-text turns,
  refused captures (`phase-5-roadmap.md`, 5b·3). Worth doing after these, in shadow mode first: log
  its verdicts against real calls before it is allowed to change anything. It never gets a voice or
  a write to the record, and invariant 2 needs re-wording before it lands.
- **Model authority to end a call or skip questions.** Covered under 1.
- **Booking against a real diary.** Covered under 3.
