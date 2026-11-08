/*
 * GENERATED FILE — do not edit by hand.
 *
 * Generated from the pydantic models by `scripts/gen_contracts.py`.
 * pydantic is the single source of truth; run the generator and commit
 * the result. `tests/test_contracts_generated.py` fails when this file
 * is stale.
 */


/**
 * A concern that belongs to one question's answer rather than to the call.
 *
 * A `RedFlag` scans every turn for a phrase and knows nothing about what was
 * asked, which is why *"No."* to *are you still able to come?* raises nothing:
 * it is a cancellation with no phrase in it to match. This is the other half.
 * It is evaluated once, against the answer to the question it hangs off, so
 * the question supplies the meaning the words do not carry on their own.
 *
 * Two triggers, and a flag may declare either or both:
 *
 * · `when_value` is one of the values this question's `EnumCapture` already
 * declares. A table lookup — no model, no phrasing, no negation problem.
 * Every condition the enum can express should be written this way.
 * · `when` is a sentence a model judges the answer against, for the ones it
 * cannot: metaphor, indirection, a hedge that is really a refusal.
 *
 * Whichever fires, it is the same flag filing the same `id`, so the escalation
 * band never has to tell a lookup from a judgement.
 *
 * Note what this is **not**. Block II runs before generation, on every turn,
 * and cannot be talked out of a match. This runs on an answer, after it, and
 * where `when` is doing the work a model's opinion is in the loop. It is a
 * second net under the gate and never a replacement for it.
 */
export interface QuestionFlag {
  /** Opaque, and filed. A hit is recorded by id and resolved back against the */
  /** version the interview pinned, exactly as a red flag's is — so an id must */
  /** be unique across *both* lists in a version, and renaming one orphans */
  /** everything already filed under it. */
  id: string;
  /** What the clinician reads on the escalation band. */
  label: string;
  /** A value of this question's `EnumCapture`, matched exactly. Deterministic. */
  whenValue?: string;
  /** The same condition in words, for what an enum cannot express. */
  when?: string;
  action: RedFlagAction;
  /** Spoken to the patient when this stops the call, and only then. Any other */
  /** action lets the conversation continue, which means the model has already */
  /** written the reply it says next — a second sentence would race it into the */
  /** same TTS. `test_flag_types.py` holds that line for red flags and for */
  /** these. */
  say?: string;
  /** The answer that must raise it — the question-level counterpart of */
  /** `RedFlag.proving_utterance`, and the same discipline: a flag nobody can */
  /** show firing is a flag nobody can test. */
  provingAnswer: string;
}

export interface Question {
  id: string;
  /** Spoken to the patient. The only block a patient hears in full. */
  ask: string;
  /** Where the answer lands in the record, and on the clinician's composer. */
  fieldKey: string;
  /** Human label for the "Notes so far" card and the review composer row. */
  label: string;
  capture: Capture;
  /** The question reads as yes/no but asks for *content*. "Before we finish, */
  /** is there anything else?" is grammatically answerable with "yes", and a */
  /** model reading it literally will record exactly that — which is the */
  /** patient saying they have something to tell you, not telling you it. On */
  /** `iv_53ff71f5e583` that recorded `anything_else = "Yes"`, completed the */
  /** interview and hung up on a patient who had just said she had something */
  /** to raise. Declared here rather than inferred, because whether a question */
  /** wants a fact or a confirmation is the author's to say. */
  expectsContent: boolean;
  /** What to do when the answer does not resolve. Drives the follow-up budget. */
  ifUnclear?: string;
  /** A section may be skipped by policy; a question may not. */
  mustCapture: boolean;
  /** What this *answer* may raise. Empty means the Block II gate is the only */
  /** thing watching this question, which is what every v1 question means. */
  flags: QuestionFlag[];
}

export interface Section {
  id: string;
  title: string;
  questions: Question[];
}

export interface InterviewScript {
  sections: Section[];
}

/**
 * Runs on the committed turn, before any generation — so the model is not in
 * the loop by construction. Every entry carries the utterance that must trip
 * it, which is what makes the fixture generatable.
 */
export interface RedFlag {
  id: string;
  label: string;
  /** Deterministic match. Compiled case-insensitively against the transcript. */
  patterns: string[];
  /** Only one outcome stops the conversation. */
  action: RedFlagAction;
  /** The sentence spoken to the patient when this trips, if the call ends. */
  say?: string;
  /** The utterance that proves it fires. Generates the suite fixture. */
  provingUtterance: string;
}

export interface UrgentEscalation {
  /** A rota with a timeout, never a person. */
  rota: string[];
  timeoutMinutes: number;
  /** What the patient is told when an urgent flag fired: once, after the */
  /** goodbye, never at the time. Authored here rather than on the flag so that */
  /** two urgent flags on one call still produce one sentence — it is a */
  /** statement about the call, not about a match. */
  /**  */
  /** Optional, and for two reasons. A protocol that authors no urgent flag has */
  /** nothing to say; and the versions already in `config.protocols` were */
  /** published without it and have to keep loading, because that table is */
  /** append-only and a stored version is what a filed interview reads through. */
  closing?: string;
}

export interface SoftReviewTrigger {
  id: string;
  reason: string;
}

/** A matrix, not a list: what it may call, from which states, how many times. */
export interface ToolSpec {
  name: string;
  description: string;
  /** Fully-qualified state ids (`sectionId.questionId`) this tool is legal in. */
  allowedStates: string[];
  maxAttemptsPerTurn: number;
}

export interface ReportGuidance {
  /** Field keys the review composer renders, in this order. */
  fields: string[];
  rules: string[];
}

export interface Clinician {
  name: string;
  initials: string;
  practice: string;
  /** The line under the name: why this call is happening. */
  context: string;
}

/**
 * One thing a patient might say, and what the author expects to come of it.
 *
 * Stored with the version and not run: there is no test runner in the studio.
 * The parts that are deterministic -- a red flag tripping on its utterance --
 * are checked at publish by `validate`; the rest wait for a runner to exist.
 */
export interface AuthoredTest {
  says: string;
  expect: TestExpectation;
  /** `flag_raised` names a flag -- by its label in a draft, which the server */
  /** resolves to the id it assigns -- and `field_captured` a field key. The other two */
  /** expectations are about the call as a whole and name nothing. */
  target?: string;
}

/**
 * One immutable ProtocolVersion. Every interview pins one, so a report that
 * says "severity 7" can always be read back against the question that was asked.
 */
export interface ProtocolVersion {
  id: string;
  label: string;
  frozen: true;
  clinician: Clinician;
  script: InterviewScript;
  redFlags: RedFlag[];
  urgent: UrgentEscalation | null;
  softReview: SoftReviewTrigger[];
  tools: ToolSpec[];
  report: ReportGuidance;
  /** Authored by the studio, empty for anything seeded from code. Defaulted so */
  /** that every version already stored in `config.protocols` keeps loading. */
  tests: AuthoredTest[];
  /** The introduction, as a template (`{patient}`, `{practitioner}`, */
  /** `{visit_date}`). Null means the default in `services/agent/template.py`, */
  /** which is what every version stored before this field existed said. */
  opening?: string;
}

export interface DraftQuestionFlag {
  label: string;
  whenValue?: string;
  when?: string;
  action: RedFlagAction;
  say?: string;
  provingAnswer: string;
}

export interface DraftQuestion {
  ask: string;
  label: string;
  fieldKey: string;
  capture: Capture;
  expectsContent: boolean;
  ifUnclear?: string;
  mustCapture: boolean;
  flags: DraftQuestionFlag[];
}

export interface DraftSection {
  title: string;
  questions: DraftQuestion[];
}

export interface DraftRedFlag {
  label: string;
  patterns: string[];
  action: RedFlagAction;
  say?: string;
  provingUtterance: string;
}

export interface DraftUrgent {
  timeoutMinutes: number;
  closing?: string;
}

export interface ProtocolDraft {
  label: string;
  clinician: Clinician;
  sections: DraftSection[];
  /** Without `rf_self_harm`, which the server adds. */
  redFlags: DraftRedFlag[];
  /** Hung off the closing question the server adds at the end of the script. */
  closingFlags: DraftQuestionFlag[];
  urgent: DraftUrgent;
  reportRules: string[];
  tests: AuthoredTest[];
  /** See `ProtocolVersion.opening`. */
  opening?: string;
}

export interface StudioIssue {
  /** Where in the draft, in the author's terms ("Getting there · Able to attend"). */
  where: string;
  message: string;
}

/** What validation found. Publish is refused on any error; warnings are shown. */
export interface StudioReport {
  errors: StudioIssue[];
  warnings: StudioIssue[];
}

/** `POST /studio/validate`: the verdict, and what the model would be told. */
export interface StudioCheck {
  report: StudioReport;
  /** Null when the draft could not even be built. */
  prompt?: string;
  /** What the patient is asked, in order, closing question included -- built */
  /** from the compiled version so the browser never restates the parts the */
  /** server adds. */
  heard: string[];
  /** The introduction as the preview patient hears it. Null when not built. */
  opening?: string;
}

/** One row of the Studio list: a published version and where it stands. */
export interface StudioProtocol {
  id: string;
  label: string;
  createdAt: string;
  /** Null for a version seeded from code. */
  authoredBy: string | null;
  offered: boolean;
  /** Interviews pinned to it, queued or filed. Not clinical data. */
  interviews: number;
  /** The server's decision about *this caller and this row*, so the UI hides a */
  /** button the server would refuse rather than working it out from a role. */
  canChange: boolean;
}

export interface StudioPublished {
  id: string;
  label: string;
}

export interface Patient {
  id: string;
  firstName: string;
}

/** A dispatch-queue entry. In production this comes off a queue; for now, one. */
export interface QueuedInterview {
  id: string;
  protocolId: string;
  patient: Patient;
  /** The clinician who dispatched it, by display name. Null for the demo path. */
  practitioner?: string;
  /** The visit the call is about. What `{visit_date}` is said from. */
  scheduledFor?: string;
}

/** One line of the "Notes so far" card, and one field on the review composer. */
export interface FieldState {
  key: string;
  label: string;
  value: string | null;
  status: FieldStatus;
}

/** One row of the review table. */
export interface InterviewSummary {
  id: string;
  status: InterviewStatus;
  /** How the call ended, in the store's vocabulary — `complete`, `safety`, */
  /** `patient_left`. Null until it has ended. */
  outcome: string | null;
  patientId: string;
  patientFirstName: string;
  /** The patient's identity, as `clinical.patients` holds it. Null for a row */
  /** this product created itself — the intake asks for a first name, and a */
  /** real deployment carries the rest across at dispatch. On the summary */
  /** rather than behind a detail fetch because the review table draws a */
  /** masked NHS number on every line. */
  patientNhsNumber: string | null;
  patientDateOfBirth: string | null;
  patientOrigin: PatientOrigin;
  protocolId: string;
  protocolLabel: string;
  /** How much of the script the call actually got through. `captured_fields` */
  /** is counted from `clinical.results`; `total_fields` from the questions the */
  /** pinned protocol declares, because a call that has not ended yet has no */
  /** result rows and 0/0 would read as an empty script. On the row rather than */
  /** behind a second request because the review table draws a progress meter */
  /** per line, and one lateral join is cheaper than a detail fetch per row. */
  capturedFields: number;
  totalFields: number;
  /** How many distinct red flags the gate matched across the whole call, and */
  /** the most serious action any of them carried. Null and zero mean the same */
  /** thing said twice: the gate ran on every turn and nothing tripped it. */
  /**  */
  /** `outcome` only distinguishes the flag that *stopped* the call */
  /** (`end_call` → `safety`). An `urgent_escalate` or a `soft_review` lets the */
  /** conversation finish, so without these two fields a flagged call and a */
  /** clean one are the same row, and the clinician's own summary cannot tell */
  /** them apart. That is the number the dashboard counts. */
  flagCount: number;
  worstFlag: RedFlagAction | null;
  scheduledFor: string | null;
  startedAt: string | null;
  endedAt: string | null;
  createdAt: string;
  /** Null until `POST /interviews/{id}/signature`. On the summary rather than */
  /** behind `InterviewDetail.signature` because the timeline strip draws a */
  /** `signed` pill on every past interview it lists, and that strip is a list */
  /** of summaries — a detail fetch per node would be one request per call a */
  /** patient has ever had. */
  signedAt: string | null;
}

/**
 * One entry of the composer's *what* field.
 *
 * The id and the label only. A composer that had to fetch whole
 * `ProtocolVersion`s to fill a select would be pulling every question of every
 * protocol across to draw four words.
 */
export interface ProtocolOption {
  id: string;
  label: string;
  /** The protocol speaks `{visit_date}`, so the composer must be given one. */
  needsVisitDate: boolean;
}

/**
 * One page of the review table, and enough to draw the pager under it.
 *
 * The rows used to be the whole list: `GET /interviews` returned the hundred
 * most recent and the browser sorted, searched and paged them. That is fine at
 * twenty interviews and wrong at a hundred and one, because the browser would
 * be triaging a window it cannot see past — so `total` is here, counted in the
 * same statement as the rows, and it is the number that says whether anything
 * was left out.
 */
export interface InterviewPage {
  rows: InterviewSummary[];
  /** Rows matching the filter across the caller's whole scope, not on this page. */
  total: number;
  page: number;
  /** Always at least 1, so an empty table still reads "page 1 of 1" rather */
  /** than "page 1 of 0". */
  pages: number;
}

/**
 * One line of the escalation band: a red flag nobody has taken yet.
 *
 * Not an `InterviewSummary`. The band is a worklist line rather than a table
 * row, and the two things it has to say — *which* flag, and *by when* — are
 * neither of them on the summary: `worst_flag` is the action string, and
 * there is no scan timestamp on the row at all. Widening `_SUMMARY_COLUMNS`
 * to carry them would put two columns on every row of the review table that
 * only a banner ever reads.
 *
 * It also replaces what the browser used to do: fetch the whole transcript of
 * the flagged interview and reconstruct the patient's words from the turn the
 * gate scanned. The label says what the quote was trying to say, and says it
 * from the protocol the interview pinned.
 */
export interface Escalation {
  interviewId: string;
  patientFirstName: string;
  /** The flag's own label, resolved against the `ProtocolVersion` this */
  /** interview pinned — so a re-authored flag set never renames an old line. */
  flagLabel: string;
  /** `end_call` (the call was stopped — make contact) or `urgent_escalate` */
  /** (a decision is owed by `due_at`). The band tells them apart from this */
  /** rather than from a second field. */
  action: RedFlagAction;
  /** When the gate scanned the turn, not when the call ended. On a triage */
  /** flag the call runs on for minutes afterwards, and the clock started at */
  /** the scan. */
  raisedAt: string;
  /** `raised_at` plus the pinned version's `urgent.timeout_minutes`, so */
  /** re-authoring a timeout never retro-moves a deadline that was already */
  /** running. Null when the protocol declares no urgent escalation. */
  dueAt: string | null;
}

/**
 * What `POST /interviews/{id}/acknowledge` answers with.
 *
 * It means *I have this* and nothing more — no disposition, no close reason.
 * What was decided belongs to the sign-off or to the practice's own systems.
 * Idempotent: a second POST returns the first stamp and the first
 * acknowledger rather than reassigning who owns the decision.
 */
export interface Acknowledgement {
  interviewId: string;
  acknowledgedAt: string;
  acknowledgedBy: string;
}

/**
 * Everything on the dashboard that is not one page of the table.
 *
 * It exists because the table stopped being the whole list. Every one of these
 * was computed in the browser from the same fetch the table used, which was
 * workable only while that fetch was the whole record — the moment it became
 * one page of eight, a tile counting it would have been counting a page and
 * calling it the caseload.
 */
export interface Overview {
  /** The three tiles. Three errands, not a census: a red nobody has taken */
  /** yet, what the gate flagged on a call that ran on and that somebody has, */
  /** and what neither happened to but which stopped short of its script. */
  urgent: number;
  flagged: number;
  incomplete: number;
  /** Unacknowledged red flags, newest first, for the band above every screen. */
  /** Capped — `urgent` is the count it states, and both are counted over the */
  /** caller's whole scope so the band's sentence and the tile above it cannot */
  /** disagree about the same number. */
  escalations: Escalation[];
  /** Calls still out, soonest first: the scheduled card and the Deployments */
  /** screen's upcoming table are the same rows asked twice. */
  queued: InterviewSummary[];
  /** What the protocol filter may offer — the protocols present in this */
  /** caller's record, never every protocol that exists. A filter listing an */
  /** option that selects nothing is a filter that lies about the record. */
  protocols: ProtocolOption[];
}

/** One captured field, as the review composer renders it. */
export interface ResultField {
  fieldKey: string;
  label: string;
  value: string | null;
  status: FieldStatus;
  updatedAt: string;
}

/**
 * One line of `transcript.events`, as the writer appended it.
 *
 * `payload` is the whole event, unflattened, because the union of event shapes
 * lives in `services/agent/session_log.py` and re-declaring fifteen variants
 * here to serve one screen would be two sources of truth for the same record.
 */
export interface TranscriptEvent {
  seq: number;
  type: string;
  at: string;
  payload: Record<string, unknown>;
}

/**
 * The composer's two live fields — everything a clinician actually types.
 *
 * `issued_summary` is not here: it is composed by the server from columns a
 * read already produced, never accepted from the client, so a signature
 * cannot be made to attest to a sentence nobody's query can reproduce.
 */
export interface SignatureRequest {
  impression: string;
  disposition: Disposition;
}

/**
 * One link of the ledger — what signing an interview writes, and what
 * `GET /interviews/{id}/ledger` reads back.
 *
 * `hash = sha256(prev_hash ‖ record_hash ‖ impression ‖ disposition ‖
 * signed_by ‖ signed_at)`, and `prev_hash` is the previous signature's `hash`
 * — or 64 zeros for the first one ever signed. `record_hash` is the
 * interview's own state at the moment of signing: see `ledger.py`.
 */
export interface Signature {
  interviewId: string;
  prevHash: string;
  recordHash: string;
  hash: string;
  issuedSummary: string;
  impression: string;
  disposition: Disposition;
  signedBy: string;
  signedAt: string;
}

/**
 * One interview, everything about it, in one request.
 *
 * The transcript carries **every** safety scan, including the ones that
 * matched nothing. A route that filtered them would look identical and would
 * quietly remove the only evidence that the gate ran on a turn it cleared.
 */
export interface InterviewDetail {
  interview: InterviewSummary;
  results: ResultField[];
  events: TranscriptEvent[];
  /** Every interview for this patient, oldest first, including this one — the */
  /** detail screen's timeline. Fetched with the thing it is a timeline of, */
  /** rather than filtered out of the dashboard's list, so opening an interview */
  /** directly from a bookmark draws the same screen as reaching it from the */
  /** table. */
  history: InterviewSummary[];
  /** Null until the interview is signed. On its own field rather than folded */
  /** into `interview` because it is the one thing here with its own writer */
  /** and its own route (`GET /interviews/{id}/ledger`) — this is the copy */
  /** fetched alongside everything else so the composer does not need a */
  /** second request to know whether it is looking at a signed record. */
  signature: Signature | null;
}

/**
 * The caller, as `config.accounts` has them — what `GET /me` returns.
 *
 * The dashboard greets a person by name and shows what their role admits, and
 * both facts live in a table only the server can read. Without this the
 * greeting is an email address and the UI guesses at the role, which is the
 * kind of guess that becomes a client-side authorisation check.
 */
export interface Account {
  email: string;
  role: string;
  displayName: string;
  /** Every action the server's policy would let this account take (see */
  /** `shared/auth/policy.py`). The dashboard draws screens and buttons from */
  /** this list, so the decision is still the server's and the UI only reads it. */
  actions: string[];
  /** What the account was granted on top of its role (`author`). Informational: */
  /** nothing should be drawn from this that `actions` does not already say. */
  permissions: string[];
}

/**
 * What a browser needs before it can sign anybody in — `GET /config`.
 *
 * Handed down rather than baked into a bundle, which is the same argument
 * `POST /session` already makes for `LIVEKIT_PUBLIC_URL`: the frontend holds
 * one piece of configuration (where to send `/api`), and rotating the publishable key
 * is a secret change rather than a rebuild of two static sites.
 *
 * Both values are public by construction — the publishable key is published to every
 * browser that signs in, and `config.accounts` is what decides who has a
 * caseload.
 */
export interface PublicConfig {
  supabaseUrl: string;
  supabasePublishableKey: string;
}

/**
 * One row of the patients screen: the caller's own list, plus the
 * unowned demo rows nobody was dispatched.
 */
export interface PatientSummary {
  id: string;
  firstName: string;
  /** Seeded, and only ever from the range NHS England reserves for test data — */
  /** `clinical.patients` has a CHECK that will not hold anything else. Null for */
  /** a row this product created itself. */
  nhsNumber: string | null;
  dateOfBirth: string | null;
  origin: PatientOrigin;
  /** Null for a demo visitor — nobody was dispatched a call to them. */
  clinicianEmail: string | null;
  interviewCount: number;
  /** When something last happened to them — the end of their last call, or its */
  /** start, or when it was queued. Null for a patient nobody has called. */
  lastInterviewAt: string | null;
  /** Their last finished call, which is what the row's arrow opens and what */
  /** its middle column names. All three null together. */
  lastInterviewId: string | null;
  lastProtocolId: string | null;
  lastProtocolLabel: string | null;
  /** The slot on their next call still out, if one is. */
  nextScheduledFor: string | null;
  /** What is still owed on them: calls the gate stopped, and calls that did */
  /** not finish. Counted server-side because a count taken from one page of */
  /** the review table changes when you turn the page. */
  openCount: number;
  /** Whether any of those was the gate stopping a call, which is what decides */
  /** the pill is red rather than amber. */
  hasEscalation: boolean;
  createdAt: string;
}

/**
 * Queue one interview — the composer's *who · what · when*.
 *
 * Exactly one of `patient_id` and `first_name`: an existing person off the
 * caller's list, or a new one. A new patient is a first name and nothing else,
 * because this product collects no demographics and `docs/system-map.md`
 * forbids inventing any — the identity a real deployment holds is carried
 * across at dispatch from a system that already has it.
 */
export interface DispatchRequest {
  /** Someone already on the caller's list. Must be within their scope, or the */
  /** request is a 404 for the same reason a read outside it is. */
  patientId?: string;
  /** A person nobody has called before. First name only, and it is what the */
  /** assistant says out loud in the first sentence of the call. */
  firstName?: string;
  protocolId: string;
  /** When the call is for. Null means "as soon as they follow the link" — the */
  /** row is queued either way, because nothing here dials anybody. */
  scheduledFor?: string;
}

/**
 * A link, as the dashboard copies it.
 *
 * The URL is assembled by the backend, not the browser, for the same reason
 * `POST /session` hands down `LIVEKIT_PUBLIC_URL`: where the patient portal
 * lives is deployment configuration, and a bundle that baked it in would have
 * to be rebuilt to move it.
 */
export interface Invitation {
  url: string;
  interviewId: string;
  channel: InvitationChannel;
  expiresAt: string | null;
}

/**
 * The optional body of `POST /session`.
 *
 * Every field defaults, so the body-less POST the public demo has always made
 * still means "start a demo call" and nothing about the patient portal's
 * existing request had to change.
 */
export interface SessionStart {
  /** The opaque token out of `?invite=`. Never an interview id: the id is on */
  /** the clinician's screen and in the dashboard's URLs, and a link that */
  /** carried it would let anyone who saw one guess the next. */
  invite?: string;
}

/** One bar of the chart. */
export interface ExperienceDay {
  /** Already formatted for the axis, because the window is chosen server-side */
  /** and the browser has no way to know whether it is drawing weekdays or */
  /** dates without being told twice. */
  label: string;
  positive: number;
  neutral: number;
  negative: number;
}

/**
 * The panel, in one request.
 *
 * `scope` is the caption under the chart and it names dates rather than saying
 * "today", because the window anchors on the newest response in the table
 * rather than on the clock — seeded data goes stale, and a chart that claims
 * to be today when it is drawing last spring is the lie this whole stage was
 * about removing.
 */
export interface ExperienceSummary {
  days: ExperienceDay[];
  scope: string;
}

export type RedFlagAction = 'end_call' | 'urgent_escalate' | 'soft_review' | 'note_only';

export type Capture =
  | { type: 'text' }
  | { type: 'enum'; values: string[] }
  | { type: 'number'; unit?: string }
  | { type: 'boolean' }
  | { type: 'date' };

export type TestExpectation = 'flag_raised' | 'call_ends' | 'field_captured' | 'follow_up';

export type FieldStatus = 'pending' | 'live' | 'open' | 'captured';

export type CallPhase = 'idle' | 'listening' | 'thinking' | 'speaking' | 'ended';

export type InterviewStatus = 'queued' | 'running' | 'completed' | 'abandoned';

export type PatientOrigin = 'demo' | 'dispatched';

export type InterviewSort = 'urgency' | 'recent';

export type Disposition = 'same_day' | 'routine_review' | 'no_action' | 'referred_on';

export type InvitationChannel = 'link' | 'email';

export type ExperienceRange = 'today' | 'week' | 'all';
