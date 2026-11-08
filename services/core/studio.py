"""The studio's two pure steps: compile a draft, and decide whether it may be published.

No HTTP, no database, nothing awaited. An author submits a `ProtocolDraft` -- the
part of a protocol they are allowed to decide -- and the server turns it into a
`ProtocolVersion`. Everything a call may do to a patient that is not a per-script
choice is added here and cannot be authored: `SELF_HARM` at the front of the
flags, `closing()` at the end of the script, the tool matrix, every id.

`validate` is the other half. The rules a hand-written protocol obeys by
discipline live in tests (`test_flag_types.py`, `test_safety.py`,
`test_prompts.py`), and pydantic accepts a version that breaks all of them. So
publish enforces them, and each rule below names the test it stands in for.
"""

import re
from datetime import UTC, datetime

from pydantic import ValidationError

from services.agent.concerns import resolve
from services.agent.config.protocol import SELF_HARM, closing, intake_tool
from services.agent.machine import InterviewMachine
from services.agent.prompts import system_prompt
from services.agent.safety import normalise, scan
from services.agent.template import (
    PLACEHOLDERS,
    opening_text,
    render,
    unknown,
    used,
    uses_visit_date,
)
from shared.contracts.models import (
    DraftQuestion,
    DraftQuestionFlag,
    DraftRedFlag,
    DraftSection,
    DraftUrgent,
    InterviewScript,
    Patient,
    ProtocolDraft,
    ProtocolVersion,
    Question,
    QuestionFlag,
    QueuedInterview,
    RedFlag,
    ReportGuidance,
    Section,
    StudioIssue,
    StudioReport,
    UrgentEscalation,
)

# ─── ids ─────────────────────────────────────────────────────────────────────

_NOT_SLUG = re.compile(r"[^a-z0-9]+")


def slug(text: str, *, limit: int = 40) -> str:
    """`"Patient cannot attend"` -> `patient_cannot_attend`. Never empty."""
    whole = _NOT_SLUG.sub("_", text.lower()).strip("_")
    if len(whole) > limit:
        # Cut at a word, not through one: `..._at_the_operation_s` reads as a typo.
        whole = whole[:limit].rsplit("_", 1)[0]
    return whole or "flag"


def version_id(label: str, n: int) -> str:
    return f"proto_{slug(label)}_v{n}"


def _unique(base: str, taken: set[str]) -> str:
    """`base`, or `base_2`, `base_3` ... -- whichever the version has not used."""
    candidate, i = base, 2
    while candidate in taken:
        candidate = f"{base}_{i}"
        i += 1
    taken.add(candidate)
    return candidate


# ─── compile ─────────────────────────────────────────────────────────────────


def _question_flag(draft: DraftQuestionFlag, taken: set[str]) -> QuestionFlag:
    return QuestionFlag(
        id=_unique(f"qf_{slug(draft.label)}", taken),
        label=draft.label,
        when_value=draft.when_value,
        when=draft.when,
        action=draft.action,
        say=draft.say,
        proving_answer=draft.proving_answer,
    )


def heard(version: ProtocolVersion) -> list[str]:
    """What the patient is asked, in the order they are asked it, with the
    placeholders filled from the preview patient."""
    interview = preview_interview()
    return [
        render(q.ask, version, interview)
        for section in version.script.sections
        for q in section.questions
    ]


def heard_opening(version: ProtocolVersion) -> str:
    """The introduction as the preview patient would hear it."""
    return render(opening_text(version), version, preview_interview())


def compile_draft(draft: ProtocolDraft, n: int = 1) -> ProtocolVersion:
    """The version this draft becomes, as version `n` of its label.

    Raises `ValidationError` when the draft cannot even be built -- a flag with
    no trigger at all. `review` turns that into an error the author can read.
    """
    # `rf_self_harm` is reserved by being taken before anything is named.
    taken = {SELF_HARM.id}

    red_flags = [SELF_HARM] + [
        RedFlag(
            id=_unique(f"rf_{slug(f.label)}", taken),
            label=f.label,
            patterns=f.patterns,
            action=f.action,
            say=f.say,
            proving_utterance=f.proving_utterance,
        )
        for f in draft.red_flags
    ]

    sections = [
        Section(
            id=f"s{i}",
            title=section.title,
            questions=[
                Question(
                    id=f"q{j}",
                    ask=q.ask,
                    field_key=q.field_key,
                    label=q.label,
                    capture=q.capture,
                    expects_content=q.expects_content,
                    if_unclear=q.if_unclear,
                    must_capture=q.must_capture,
                    flags=[_question_flag(f, taken) for f in q.flags],
                )
                for j, q in enumerate(section.questions, start=1)
            ],
        )
        for i, section in enumerate(draft.sections, start=1)
    ]
    sections.append(closing(*[_question_flag(f, taken) for f in draft.closing_flags]))

    script = InterviewScript(sections=sections)

    # An author names a flag by its label -- the id does not exist until now. A
    # target that is already an id is left alone, so a stored test still compiles.
    # Labels are not unique across the two lists (the pre-op script has a red flag and
    # a question flag both called "No adult escort home"); the gate's flag wins,
    # because that is the one a test's utterance can be checked against.
    by_label = {f.label: f.id for f in red_flags}
    for f in (f for sec in sections for q in sec.questions for f in q.flags):
        by_label.setdefault(f.label, f.id)
    tests = [
        t.model_copy(update={"target": by_label.get(t.target, t.target)})
        if t.expect == "flag_raised" and t.target
        else t
        for t in draft.tests
    ]
    fields = [q.field_key for s in sections for q in s.questions]

    return ProtocolVersion(
        id=version_id(draft.label, n),
        label=f"{draft.label} v{n}",
        frozen=True,
        clinician=draft.clinician,
        script=script,
        red_flags=red_flags,
        urgent=UrgentEscalation(
            rota=[],
            timeout_minutes=draft.urgent.timeout_minutes,
            closing=draft.urgent.closing,
        ),
        soft_review=[],
        tools=[intake_tool(script)],
        report=ReportGuidance(fields=fields, rules=draft.report_rules),
        tests=tests,
        opening=(draft.opening or "").strip() or None,
    )


def _draft_flag(flag: QuestionFlag) -> DraftQuestionFlag:
    return DraftQuestionFlag(
        label=flag.label,
        when_value=flag.when_value,
        when=flag.when,
        action=flag.action,
        say=flag.say,
        proving_answer=flag.proving_answer,
    )


def to_draft(version: ProtocolVersion) -> ProtocolDraft:
    """The draft that compiles back to this version, ids aside.

    What "new version from this" opens in the editor. The inverse of
    `compile_draft`: the injected parts (`SELF_HARM`, the closing question) are
    taken back out, so editing a published version cannot smuggle a second copy
    of them in.
    """
    *authored, last = version.script.sections
    by_id = {f.id: f.label for f in version.red_flags}
    for sec in version.script.sections:
        for q in sec.questions:
            by_id.update({f.id: f.label for f in q.flags})
    return ProtocolDraft(
        # The label carries ` v<n>`; a new version is named afresh by its number.
        label=re.sub(r" v\d+$", "", version.label),
        clinician=version.clinician,
        sections=[
            DraftSection(
                title=section.title,
                questions=[
                    DraftQuestion(
                        ask=q.ask,
                        label=q.label,
                        field_key=q.field_key,
                        capture=q.capture,
                        expects_content=q.expects_content,
                        if_unclear=q.if_unclear,
                        must_capture=q.must_capture,
                        flags=[_draft_flag(f) for f in q.flags],
                    )
                    for q in section.questions
                ],
            )
            for section in authored
        ],
        red_flags=[
            DraftRedFlag(
                label=f.label,
                patterns=f.patterns,
                action=f.action,
                say=f.say,
                proving_utterance=f.proving_utterance,
            )
            for f in version.red_flags
            if f.id != SELF_HARM.id
        ],
        closing_flags=[_draft_flag(f) for f in last.questions[0].flags],
        urgent=DraftUrgent(
            timeout_minutes=version.urgent.timeout_minutes if version.urgent else 15,
            closing=version.urgent.closing if version.urgent else None,
        ),
        report_rules=version.report.rules,
        opening=version.opening,
        tests=[
            t.model_copy(update={"target": by_id.get(t.target, t.target)})
            if t.expect == "flag_raised" and t.target
            else t
            for t in version.tests
        ],
    )


# ─── validate ────────────────────────────────────────────────────────────────

#: Every string reaches the system prompt or the TTS, so none is unbounded.
CAPS = {
    "label": 80,
    "ask": 300,
    "if_unclear": 200,
    "when": 400,
    "say": 500,
    "closing": 500,
    "pattern": 60,
    "proving": 200,
    "context": 200,
    "name": 80,
    "rule": 200,
    "opening": 400,
}
MAX_SECTIONS = 10
MAX_QUESTIONS = 30
MAX_FLAGS_PER_QUESTION = 8
MAX_RED_FLAGS = 30
MAX_PATTERNS = 20
MAX_RULES = 10
MAX_TESTS = 50

_FIELD_KEY = re.compile(r"^[a-z][a-z0-9_]*$")

#: `test_flag_types.py`: the sentence the patient hears after an urgent flag
#: promises contact and says nothing about what was found.
_FORBIDDEN_IN_CLOSING = ("urgent", "flag", "concern", "risk", "serious", "worried")


class _Report:
    def __init__(self) -> None:
        self.errors: list[StudioIssue] = []
        self.warnings: list[StudioIssue] = []

    def error(self, where: str, message: str) -> None:
        self.errors.append(StudioIssue(where=where, message=message))

    def warn(self, where: str, message: str) -> None:
        self.warnings.append(StudioIssue(where=where, message=message))

    def done(self) -> StudioReport:
        return StudioReport(errors=self.errors, warnings=self.warnings)


def _too_long(report: _Report, where: str, what: str, text: str | None, cap: int) -> None:
    if text is not None and len(text) > cap:
        report.error(where, f"{what} is {len(text)} characters; the limit is {cap}")


def _blank(report: _Report, where: str, what: str, text: str | None) -> None:
    if text is not None and not text.strip():
        report.error(where, f"{what} is empty")


def preview_interview() -> QueuedInterview:
    """A fixed patient, so a preview of the prompt is the same each time.

    The practitioner is left unset on purpose: a preview speaks the protocol's own
    clinician, which is also what a call falls back to. The date is fixed, not
    "next Thursday", for the same reason as the name.
    """
    return QueuedInterview(
        id="iv_preview",
        protocol_id="proto_preview",
        patient=Patient(id="pt_preview", first_name="Sam"),
        scheduled_for=datetime(2026, 10, 15, 7, 0, tzinfo=UTC),
    )


def preview_prompt(version: ProtocolVersion) -> str:
    """What the model is told, from the same builder a call uses."""
    return system_prompt(version, preview_interview())


def validate(version: ProtocolVersion) -> StudioReport:
    """Errors refuse publish; warnings are shown and do not."""
    report = _Report()
    questions = [(s, q) for s in version.script.sections for q in s.questions]
    question_flags = [(s, q, f) for s, q in questions for f in q.flags]
    # The author wrote none of the injected parts, so they are held to the same
    # rules (it is cheap) but are not blamed for them in the messages.
    all_flags: list[RedFlag | QuestionFlag] = [
        *version.red_flags,
        *[f for _, _, f in question_flags],
    ]

    def where_q(s: Section, q: Question) -> str:
        return f"{s.title} · {q.label}"

    # ── structure ──
    if not [q for s in version.script.sections if s.id != "close" for q in s.questions]:
        report.error("Script", "a protocol needs at least one question of its own")
    authored_sections = [s for s in version.script.sections if s.id != "close"]
    if len(authored_sections) > MAX_SECTIONS:
        report.error("Script", f"{len(authored_sections)} sections; the limit is {MAX_SECTIONS}")
    if len(questions) > MAX_QUESTIONS:
        report.error("Script", f"{len(questions)} questions; the limit is {MAX_QUESTIONS}")
    if len(version.red_flags) - 1 > MAX_RED_FLAGS:
        report.error("Red flags", f"more than {MAX_RED_FLAGS} red flags")
    for s in version.script.sections:
        if s.id != "close" and not s.questions:
            report.error(s.title, "a section needs at least one question")

    # ── test_flag_types: ids unique across both lists ──
    seen: set[str] = set()
    for flag in all_flags:
        if flag.id in seen:
            report.error(flag.label, f"flag id {flag.id!r} is used twice")
        seen.add(flag.id)

    # ── test_flag_types: only a flag that stops the call speaks, and every one does ──
    for flag in all_flags:
        if flag.action == "end_call" and not (flag.say or "").strip():
            report.error(
                flag.label, "this flag ends the call, so it needs the sentence the patient hears"
            )
        if flag.action != "end_call" and flag.say:
            report.error(
                flag.label,
                "only a flag that ends the call speaks; a sentence here would talk over "
                "the assistant",
            )

    # ── test_flag_types: an urgent flag owes the patient a sentence ──
    if any(f.action == "urgent_escalate" for f in all_flags):
        closing_text = (version.urgent.closing if version.urgent else None) or ""
        if not closing_text.strip():
            report.error(
                "Urgent follow-up",
                "a flag can raise an urgent, so say what the patient is told afterwards",
            )
        else:
            lowered = closing_text.lower()
            if "in touch" not in lowered and "contact" not in lowered:
                report.error("Urgent follow-up", "it has to promise that someone will be in touch")
            for word in _FORBIDDEN_IN_CLOSING:
                if word in lowered:
                    report.error(
                        "Urgent follow-up",
                        f"it must not tell the patient it is {word!r}: the gate cannot be sure "
                        "it was right, so the sentence promises contact and nothing about why",
                    )
    if version.urgent is not None and version.urgent.timeout_minutes < 1:
        report.error("Urgent follow-up", "the deadline must be at least a minute")

    # ── test_flag_types: a trigger names a value the question can hold ──
    for s, q, f in question_flags:
        where = f"{where_q(s, q)} · {f.label}"
        if f.when_value is not None:
            if q.capture.type != "enum":
                report.error(where, f"matches a value, but {q.label!r} does not capture a choice")
            elif f.when_value not in q.capture.values:
                report.error(where, f"waits for {f.when_value!r}, which this question never holds")
        if q.capture.type != "enum" and not (f.when or "").strip():
            report.error(
                where, "a free-text answer can only be judged, so describe when it applies"
            )
        if f.when is None and f.when_value is None:
            report.error(where, "a flag needs at least one trigger")

    # ── fields ──
    keys: set[str] = set()
    for s, q in questions:
        where = where_q(s, q)
        if not _FIELD_KEY.match(q.field_key):
            report.error(where, "a field key is lower-case letters, digits and underscores")
        if q.field_key in keys:
            report.error(where, f"field key {q.field_key!r} is used by another question")
        keys.add(q.field_key)
        if q.field_key == "anything_else" and s.id != "close":
            report.error(where, "'anything_else' is reserved for the closing question")
        if q.capture.type == "enum":
            values = [v.strip() for v in q.capture.values]
            if len(set(values)) < 2:
                report.error(where, "a choice needs two or more different values")
            if any(not v for v in values):
                report.error(where, "a choice value is empty")
            if len(values) != len(set(values)):
                report.error(where, "a choice value is repeated")
            if any(not _FIELD_KEY.match(v) for v in values if v):
                report.error(where, "choice values are lower-case words joined by underscores")
        if len(q.flags) > MAX_FLAGS_PER_QUESTION:
            report.error(where, f"{len(q.flags)} flags; the limit is {MAX_FLAGS_PER_QUESTION}")

    # ── test_safety: a red flag trips on its own utterance, through the real gate ──
    for flag in version.red_flags:
        if not flag.patterns or not any(normalise(p).strip() for p in flag.patterns):
            report.error(flag.label, "a red flag needs at least one phrase to listen for")
            continue
        if not flag.proving_utterance.strip():
            report.error(flag.label, "say what a patient would say that must trip this flag")
            continue
        hits = scan(flag.proving_utterance, version).hits
        if not any(h.flag.id == flag.id for h in hits):
            report.error(
                flag.label,
                f'"{flag.proving_utterance}" does not trip this flag; '
                "the example has to contain one of its phrases",
            )

    # ── a question flag's proving answer resolves to it ──
    for s, q, f in question_flags:
        where = f"{where_q(s, q)} · {f.label}"
        if not f.proving_answer.strip():
            report.error(where, "give an example answer that should raise this flag")
            continue
        answer = f.when_value if f.when_value is not None and q.capture.type == "enum" else None
        named = f.id if f.when is not None else None
        if f.id not in resolve(q, answer=answer, named=named).ids():
            report.error(where, "its example answer would not raise it")

    # ── test_prompts: a judged condition must not quote a gate pattern ──
    script_text = " ".join(q.ask for _, q in questions).lower()
    for s, q, f in question_flags:
        if not f.when:
            continue
        for flag in version.red_flags:
            for pattern in flag.patterns:
                p = pattern.lower().strip()
                if p and p not in script_text and normalise(p) in normalise(f.when):
                    report.error(
                        f"{where_q(s, q)} · {f.label}",
                        f"the condition quotes {pattern!r}, which a red flag listens for. "
                        "Reword it: the model is shown this sentence, and the gate must stay "
                        "the only thing that enforces its phrases",
                    )

    # ── placeholders: filled in the introduction and the questions, nowhere else ──
    _opening = version.opening
    if _opening is not None:
        _too_long(report, "Introduction", "the introduction", _opening, CAPS["opening"])
        _blank(report, "Introduction", "the introduction", _opening)
    templated = [("Introduction", _opening)] + [(where_q(s, q), q.ask) for s, q in questions]
    for where, text in templated:
        if bad := unknown(text):
            names = ", ".join("{" + n + "}" for n in sorted(bad))
            report.error(
                where,
                f"{names} is not something a call can fill in; use "
                + ", ".join("{" + n + "}" for n in PLACEHOLDERS),
            )
    untemplated = [
        *[(f.label, f.say) for f in all_flags],
        ("Urgent follow-up", version.urgent.closing if version.urgent else None),
        ("Clinician", version.clinician.name),
        ("Clinician", version.clinician.context),
    ]
    for where, text in untemplated:
        if used(text):
            report.error(
                where,
                "{...} can only be used in the introduction and the questions; "
                "this sentence is said exactly as written",
            )
    if uses_visit_date(version):
        report.warn(
            "Introduction",
            "this protocol speaks the visit date, so a clinician has to choose one "
            "when they send it",
        )

    # ── length caps: all of it reaches the prompt or the TTS ──
    _too_long(report, "Label", "the name", version.label, CAPS["label"])
    _blank(report, "Label", "the name", version.label)
    c = version.clinician
    for what, text, cap in (
        ("clinician name", c.name, CAPS["name"]),
        ("practice", c.practice, CAPS["name"]),
        ("call context", c.context, CAPS["context"]),
    ):
        _too_long(report, "Clinician", what, text, cap)
        _blank(report, "Clinician", what, text)
    if version.urgent is not None:
        _too_long(
            report, "Urgent follow-up", "the sentence", version.urgent.closing, CAPS["closing"]
        )
    for s, q in questions:
        where = where_q(s, q)
        _too_long(report, where, "the question", q.ask, CAPS["ask"])
        _blank(report, where, "the question", q.ask)
        _too_long(report, where, "the label", q.label, CAPS["label"])
        _blank(report, where, "the label", q.label)
        _too_long(report, where, "'if unclear'", q.if_unclear, CAPS["if_unclear"])
    for s, q, f in question_flags:
        where = f"{where_q(s, q)} · {f.label}"
        _too_long(report, where, "the condition", f.when, CAPS["when"])
        _too_long(report, where, "the sentence", f.say, CAPS["say"])
        _too_long(report, where, "the example answer", f.proving_answer, CAPS["proving"])
        _too_long(report, where, "the label", f.label, CAPS["label"])
    for flag in version.red_flags:
        _too_long(report, flag.label, "the label", flag.label, CAPS["label"])
        _too_long(report, flag.label, "the sentence", flag.say, CAPS["say"])
        _too_long(report, flag.label, "the example", flag.proving_utterance, CAPS["proving"])
        if len(flag.patterns) > MAX_PATTERNS:
            report.error(flag.label, f"{len(flag.patterns)} phrases; the limit is {MAX_PATTERNS}")
        for pattern in flag.patterns:
            _too_long(report, flag.label, f"the phrase {pattern!r}", pattern, CAPS["pattern"])
    if len(version.report.rules) > MAX_RULES:
        report.error("Report", f"{len(version.report.rules)} rules; the limit is {MAX_RULES}")
    for rule in version.report.rules:
        _too_long(report, "Report", "a rule", rule, CAPS["rule"])

    # ── authored tests: the deterministic part is checked, the rest is stored ──
    if len(version.tests) > MAX_TESTS:
        report.error("Tests", f"{len(version.tests)} tests; the limit is {MAX_TESTS}")
    flag_ids = {f.id for f in all_flags}
    red_ids = {f.id for f in version.red_flags}
    for i, t in enumerate(version.tests, start=1):
        where = f"Test {i}"
        if not t.says.strip():
            report.error(where, "say what the patient says")
        if t.expect in ("flag_raised", "field_captured") and not t.target:
            report.error(where, f"{t.expect.replace('_', ' ')} needs something to point at")
        elif t.expect == "flag_raised" and t.target not in flag_ids:
            report.error(where, f"no flag {t.target!r} in this protocol")
        elif t.expect == "field_captured" and t.target not in keys:
            report.error(where, f"no field {t.target!r} in this protocol")
        elif t.expect == "flag_raised" and t.target in red_ids:
            # A red flag is a phrase, so this is a fact the gate can check now.
            if not any(h.flag.id == t.target for h in scan(t.says, version).hits):
                report.error(where, f'"{t.says}" does not trip {t.target!r} at the gate')

    # ── warnings ──
    for flag in version.red_flags:
        if flag.id == SELF_HARM.id:
            continue
        # One warning per flag, not per phrase: a flag with six one-word phrases is
        # one thing to reconsider, and thirteen lines is a list nobody reads.
        single = [p for p in flag.patterns if len(normalise(p).split()) == 1]
        if single:
            quoted = ", ".join(repr(p) for p in single)
            cost = {
                "end_call": ". This flag ends the call, so every false positive costs one",
                "urgent_escalate": ". This flag owes someone a decision, so every false "
                "positive costs their time",
            }.get(flag.action, "")
            report.warn(
                flag.label,
                f"{quoted} {'is a single word' if len(single) == 1 else 'are single words'}, "
                "and the gate does not understand negation: "
                f'"no {single[0].strip()} at all" trips it too{cost}',
            )
        for pattern in flag.patterns:
            text = normalise(pattern).strip()
            if len(text.split()) > 1 and len(text) < 4:
                report.warn(
                    flag.label, f"{pattern!r} is very short and will match inside other phrases"
                )

    # ── the last check: the runtime can actually be built from it ──
    try:
        machine = InterviewMachine(version)
        machine.tool_definitions()
        preview_prompt(version)
    except Exception as exc:  # noqa: BLE001 -- anything here is a refusal to publish
        report.error("Protocol", f"the assistant cannot be built from this: {exc}")

    return report.done()


def review(draft: ProtocolDraft, n: int = 1) -> tuple[ProtocolVersion | None, StudioReport]:
    """Compile and validate in one step, for the route to call.

    The version is `None` exactly when the draft could not be built at all, in
    which case the report says why in the author's terms.
    """
    try:
        version = compile_draft(draft, n)
    except ValidationError as exc:
        report = _Report()
        for e in exc.errors():
            where = " · ".join(str(part) for part in e["loc"] if not isinstance(part, int))
            report.error(where or "Draft", e["msg"].removeprefix("Value error, "))
        return None, report.done()
    return version, validate(version)
