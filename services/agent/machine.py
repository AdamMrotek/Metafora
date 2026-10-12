"""Compiles a published ProtocolVersion into the things the runtime actually
executes.

The studio's handover table is the spec for this file:
  · the interview script becomes the conversation state machine and the
    field catalog;
  · the tool table becomes a permission matrix checked in-process before
    dispatch.

Four of the six blocks never enter the prompt. Only the script does.
"""

from dataclasses import dataclass

from shared.contracts.models import FieldState, ProtocolVersion, Question


@dataclass(frozen=True)
class CompiledState:
    #: `sectionId.questionId` — the id the tool matrix is keyed on.
    id: str
    section_id: str
    section_title: str
    question: Question


@dataclass(frozen=True)
class ToolAuthorisation:
    authorised: bool
    reason: str | None = None


class InterviewMachine:
    def __init__(self, protocol: ProtocolVersion) -> None:
        self.protocol = protocol
        self.states: list[CompiledState] = [
            CompiledState(
                id=f"{section.id}.{question.id}",
                section_id=section.id,
                section_title=section.title,
                question=question,
            )
            for section in protocol.script.sections
            for question in section.questions
        ]
        if not self.states:
            raise ValueError("protocol has no questions")

        self._index = 0
        self._values: dict[str, str] = {}

        # A capture has to have a patient turn behind it; these are how that is
        # known. See `note_turn` and `authorise`.
        self._turns = 0
        self._captured_at_turn = 0

        # Questions a thin answer has been pushed back on, and the turn it
        # happened on. See `press`.
        self._pressed: dict[str, int] = {}

        # One bit: an urgent flag fired somewhere in this call. Not a count and
        # not a list — what it decides is a single sentence at the end, and two
        # urgent flags owe the patient the same one sentence. Which flags fired
        # is the record's business (`concern.raised`, `safety.scanned`) and the
        # escalation band's, not this.
        self._urgent = False

    @property
    def current(self) -> CompiledState | None:
        return self.states[self._index] if self._index < len(self.states) else None

    @property
    def complete(self) -> bool:
        return self._index >= len(self.states)

    @property
    def turns(self) -> int:
        """Committed patient turns so far. The single-pass handler bounds its
        one re-run per turn against this."""
        return self._turns

    def note_turn(self) -> None:
        """A committed patient turn, counted once, before either model sees it.

        `SafetyGate` is what calls this. It is the single point every transcript
        crosses on its way to the two contexts, and it is already the arbiter of
        which turns are real — a blocked turn is swallowed there and never
        reaches here, so it can never license a capture either.
        """
        self._turns += 1

    def advance(self) -> CompiledState | None:
        """Advance past the current question. Returns the state we moved to."""
        self._index = min(self._index + 1, len(self.states))
        return self.current

    def authorise(self, tool_name: str) -> ToolAuthorisation:
        """A tool call is legal only from a state the matrix names, and only with
        a patient turn behind it. This runs before dispatch, in our process, on a
        call the model cannot route around.

        The turn condition is not a second guess at the model's judgement, it is
        the one thing the model cannot check for itself: a re-run on a context it
        has already answered has no new utterance to draw on, and it will either
        record the previous turn against the next field or invent one. Both
        happened on `iv_eca23eefda25`, and the invented one walked the machine
        into `complete` and hung up on a patient mid-question. A field is
        something the patient said; if they have not spoken since the last thing
        recorded, there is nothing to record.
        """
        spec = next((t for t in self.protocol.tools if t.name == tool_name), None)
        if spec is None:
            return ToolAuthorisation(False, "tool not in protocol")

        state = self.current
        if state is None:
            return ToolAuthorisation(False, "interview is complete")
        if state.id not in spec.allowed_states:
            return ToolAuthorisation(False, f"not allowed from {state.id}")
        if self._turns <= self._captured_at_turn:
            return ToolAuthorisation(False, "no patient turn since the last capture")
        return ToolAuthorisation(True)

    def press(self, field_key: str) -> bool:
        """Whether a thin answer to this question is still worth pushing back on.

        True the first time, and again for any re-try on the same turn; False
        once the patient has answered again. That is the rule the script
        already authors in prose. `anything_else` says *accept whatever they
        say, including nothing*; `health_change` says *one follow-up, then
        record what they said in their words*. Both mean: ask twice, take the
        second answer whatever it is.

        The bound is not politeness, it is the reason a refusal cannot hang the
        call. A patient who answers "yeah" twice has been asked twice and is
        recorded as having said "yeah" — the interview moves on rather than
        standing at a question waiting for a better answer that is not coming.
        """
        pressed_at = self._pressed.get(field_key)
        if pressed_at is None:
            self._pressed[field_key] = self._turns
            return True
        # Pushed back already — but the bound is one *patient turn*, not one
        # call. A model that answers a refusal by re-sending the same word has
        # not asked anybody anything, and spending the allowance on it would
        # record the thin answer without the patient ever hearing the question
        # a second time. Accept only once they have actually spoken again.
        return self._turns <= pressed_at

    def position(self, field_key: str) -> int | None:
        """Where in the script the question recording `field_key` sits, or None
        if this protocol does not declare it.

        `dispatch` compares it against the cursor, and the comparison is why it
        exists. The permission matrix constrains the state a call is made from,
        not the key it names, so until this existed a model could answer any
        question in the script from any point in it. `iv_44d21cb7269d` is what
        that costs: on the first turn, asked how her day was going, the patient
        said she had not fasted, and it was filed under `anything_else` — the
        *closing* question, four turns away. The write was authorised, so the
        field was full before the question was asked.

        Nothing then advanced the interview past `close.q1`. `_advance` moves on
        a capture, the model had nothing left to capture, and `complete` is what
        `EndOfInterview` hangs up on — so the assistant said goodbye and went on
        listening until the patient gave up and left. A question that answers
        itself before it is asked also disarms the ending.

        Fields already behind the cursor stay writable: a patient correcting an
        earlier answer is recording the question that was asked, late. It is
        only the ones ahead that are answers to questions nobody has put.
        """
        for i, state in enumerate(self.states):
            if state.question.field_key == field_key:
                return i
        return None

    @property
    def index(self) -> int:
        """The cursor: which question is live. Compared against `position`."""
        return self._index

    def capture(self, field_key: str, value: str) -> bool:
        """Write a captured value, if the key is one this protocol declares."""
        if self.position(field_key) is None:
            return False
        self._values[field_key] = value
        self._captured_at_turn = self._turns
        return True

    @property
    def captured(self) -> dict[str, str | None]:
        return {s.question.field_key: self._values.get(s.question.field_key) for s in self.states}

    def fields(self) -> list[FieldState]:
        """The "Notes so far" card, which is the same list as the clinician's review
        composer. A patient watching it fill in is watching the record being
        written, which is why it is worth a quarter of the screen.
        """
        out: list[FieldState] = []
        for i, s in enumerate(self.states):
            value = self._values.get(s.question.field_key)
            if value:
                status = "captured"
            elif i == self._index:
                status = "live"
            elif i < self._index:
                status = "open"  # moved past without an answer
            else:
                status = "pending"
            out.append(
                FieldState(
                    key=s.question.field_key,
                    label=s.question.label,
                    value=value,
                    status=status,
                )
            )
        return out

    def answer_values(self) -> list[str]:
        """Every value any question in this protocol declares an `EnumCapture`
        for, in script order and de-duplicated. The `answer` argument's enum.

        One list for the whole protocol rather than one per state, exactly as
        `field` is: the schema is compiled once, before the call, and the state
        is checked in `dispatch` where it is actually known.
        """
        seen: dict[str, None] = {}
        for state in self.states:
            capture = state.question.capture
            if capture.type == "enum":
                for value in capture.values:
                    seen[value] = None
        return list(seen)

    def note_urgent(self) -> None:
        """An urgent flag fired. Set from both nets — `gate.py` for a phrase the
        matcher caught, `tools.py` for a question flag — because both raise the
        same level and the patient is owed the same sentence either way."""
        self._urgent = True

    @property
    def urgent_closing(self) -> str | None:
        """The sentence owed at the end of this call, if one is.

        None when no urgent fired, and None when the protocol authors none —
        a version published before the sentence existed still runs, it just has
        nothing extra to say.
        """
        if not self._urgent or self.protocol.urgent is None:
            return None
        return self.protocol.urgent.closing

    def flag_ids(self) -> list[str]:
        """Every question flag this protocol authors. The `flag` argument's enum."""
        return [f.id for s in self.states for f in s.question.flags]

    def tool_definitions(self) -> list[dict]:
        """The tool schema handed to the model, derived from the field catalog.

        The `enum` closure is load-bearing: the model cannot name a field the
        protocol does not declare — and, since the question flags, it cannot
        name a concern or an answer value the protocol does not declare either.

        Both of those arguments appear **only when the protocol authored the
        thing they are about**. A script with no enum captures and no question
        flags compiles to `field`, `value` and `message_next` and nothing else,
        so nothing is asked of a model that has nothing to answer with.

        `message_next` is on every schema, because it is the whole shape of the
        turn: what the patient hears is an argument of the call that records
        what they just said. See `next_message.py`.
        """
        properties: dict[str, dict] = {
            "field": {
                "type": "string",
                "enum": [s.question.field_key for s in self.states],
                "description": "The field key being recorded.",
            },
            "value": {
                "type": "string",
                "description": "What the patient said, in their own words where possible.",
            },
        }
        required = ["field", "value"]

        values = self.answer_values()
        if values:
            # Classification, not judgement — and deliberately the narrower ask.
            # A closed enum is something a model is reliable at; "is this
            # concerning" is not. `value` still carries their own words, because
            # the record is what they said and this is only how it resolves.
            properties["answer"] = {
                "type": "string",
                "enum": values,
                "description": (
                    "Which of this question's declared values the answer amounts to. "
                    "Omit for a question that declares none."
                ),
            }

        flags = self.flag_ids()
        if flags:
            # `none` rather than an omitted argument, and required, so that not
            # raising anything is a thing the model *said* rather than a thing
            # it forgot. `dispatch` still treats an absent one as `none`:
            # losing a captured field to a missing argument would be a worse
            # failure than losing a flag.
            properties["flag"] = {
                "type": "string",
                "enum": [*flags, "none"],
                "description": (
                    "The id of a concern this answer raises, or `none`. Raise one only "
                    "when the answer meets the condition that concern describes."
                ),
            }
            required.append("flag")

        if any(s.question.expects_content for s in self.states):
            # The model's own judgement of a thing no list can hold: an answer
            # that says there is something to tell, or names only what it is
            # about ("I want to talk about my pain"), without telling it.
            # Required for the reason `flag` is — said, not forgotten — and read
            # in `tools._is_thin`, which holds the bound on how often it can
            # send the patient back.
            properties["detail"] = {
                "type": "string",
                "enum": ["given", "not_yet", "none"],
                "description": (
                    "Only for a question that wants what the patient has to say. "
                    "`not_yet` if they say they have something, or name only a "
                    "topic, without saying what it is about it (\"yes\", \"I want to "
                    "talk about my pain\"); `given` if the thing itself is in "
                    "their answer; `none` if they have nothing to add (\"no\"). "
                    "`given` for any other question."
                ),
            }
            required.append("detail")

        # Required, and last, so the model writes the sentence *after* it has
        # settled what it is recording. The two arrive together: what the
        # patient hears next is a property of the answer just given, and the
        # failure this removes is what happened when they were decided by two
        # models that could not see each other — the record closing the
        # interview while the speech asked the next question.
        properties["message_next"] = {
            "type": "string",
            "description": (
                "What to say to the patient out loud, immediately after this. "
                "One or two short spoken sentences: acknowledge what they just "
                "said, then ask the next question. Their words, not a summary "
                "of the record. Say nothing about this call, the fields, or "
                "anything you were asked to judge."
            ),
        }
        required.append("message_next")

        return [
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                    "additionalProperties": False,
                },
            }
            for spec in self.protocol.tools
        ]
