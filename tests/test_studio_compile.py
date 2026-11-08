"""Stage 1 of the studio: draft -> version -> verdict. No database, no HTTP.

The proof the roadmap asks for is two-sided. A draft that re-creates the one
protocol that exercises the product compiles to that protocol; and a table of
deliberately broken drafts each fail with the right message. The first shows the
compiler loses nothing, the second that the validator is not a rubber stamp.
"""

import pytest

from services.agent.config.protocol import PREOP_CHECK_V2, PREOP_SHORT_V2, SELF_HARM, WARMUP_V1
from services.agent.machine import InterviewMachine
from services.core import studio
from shared.contracts.models import (
    AuthoredTest,
    DraftQuestion,
    DraftQuestionFlag,
    DraftRedFlag,
    DraftUrgent,
    EnumCapture,
    ProtocolDraft,
    ProtocolVersion,
)

CODE_PROTOCOLS = [WARMUP_V1, PREOP_CHECK_V2, PREOP_SHORT_V2]


def without_ids(version: ProtocolVersion) -> dict:
    """The version with every id the *server* assigns removed, so what is left
    is what an author decided. The version id and the flag slugs differ, and so
    do `PREOP_SHORT_V2`'s question ids, which it borrowed from the long script
    (`s2.q2`) where the compiler numbers by position (`s2.q1`)."""
    dumped = version.model_dump(by_alias=True)
    dumped.pop("id")
    dumped["label"] = dumped["label"].rsplit(" v", 1)[0]
    for flag in dumped["redFlags"]:
        flag.pop("id")
    for section in dumped["script"]["sections"]:
        for question in section["questions"]:
            question.pop("id")
            for flag in question["flags"]:
                flag.pop("id")
    for tool in dumped["tools"]:
        tool.pop("allowedStates")
    return dumped


# ─── the compiler loses nothing ──────────────────────────────────────────────


@pytest.mark.parametrize("version", CODE_PROTOCOLS, ids=lambda v: v.id)
def test_a_draft_that_recreates_a_protocol_compiles_to_it(version):
    n = int(version.id.rsplit("_v", 1)[1])
    compiled = studio.compile_draft(studio.to_draft(version), n)

    assert without_ids(compiled) == without_ids(version)


@pytest.mark.parametrize("version", CODE_PROTOCOLS, ids=lambda v: v.id)
def test_the_hand_written_protocols_pass_their_own_validation(version):
    report = studio.validate(version)

    assert report.errors == []


def test_flag_ids_are_assigned_by_the_server_from_the_label():
    compiled = studio.compile_draft(studio.to_draft(PREOP_CHECK_V2), 2)

    assert "rf_new_or_worsening_pain_at_the_operation" in {f.id for f in compiled.red_flags}
    assert "qf_patient_cannot_attend" in {
        f.id for s in compiled.script.sections for q in s.questions for f in q.flags
    }


def test_ids_that_would_collide_are_made_unique_and_never_reuse_a_reserved_one():
    draft = studio.to_draft(WARMUP_V1).model_copy(
        update={
            "red_flags": [
                DraftRedFlag(
                    label="Self harm",
                    patterns=["x y"],
                    action="soft_review",
                    proving_utterance="x y",
                ),
                DraftRedFlag(
                    label="Self harm",
                    patterns=["a b"],
                    action="soft_review",
                    proving_utterance="a b",
                ),
            ]
        }
    )

    ids = [f.id for f in studio.compile_draft(draft).red_flags]

    assert ids[0] == SELF_HARM.id
    assert len(ids) == len(set(ids)) == 3


def test_the_author_cannot_omit_or_reword_what_every_protocol_carries():
    compiled = studio.compile_draft(studio.to_draft(WARMUP_V1))

    assert compiled.red_flags[0] == SELF_HARM
    assert compiled.script.sections[-1].id == "close"
    assert compiled.script.sections[-1].questions[0].field_key == "anything_else"
    assert [t.name for t in compiled.tools] == ["update_intake"]
    assert compiled.report.fields == ["day_mood", "anything_else"]


def test_a_compiled_version_has_a_machine_and_a_prompt():
    compiled = studio.compile_draft(studio.to_draft(PREOP_CHECK_V2), 7)

    assert InterviewMachine(compiled).tool_definitions()
    assert "update_intake" in studio.preview_prompt(compiled)
    assert compiled.id == "proto_pre_op_check_v7" and compiled.label == "Pre-op check v7"


def test_authored_tests_travel_with_the_version_and_old_versions_still_load():
    draft = studio.to_draft(WARMUP_V1).model_copy(
        update={"tests": [AuthoredTest(says="I want to die", expect="call_ends")]}
    )

    compiled = studio.compile_draft(draft)

    assert compiled.tests[0].expect == "call_ends"
    stored = WARMUP_V1.model_dump(by_alias=True)
    stored.pop("tests")
    assert ProtocolVersion.model_validate(stored).tests == []


# ─── and the validator is not a rubber stamp ─────────────────────────────────


def draft_with(**changes) -> ProtocolDraft:
    return studio.to_draft(PREOP_CHECK_V2).model_copy(update=changes)


def edited(mutate) -> ProtocolDraft:
    """The pre-op draft, with one thing changed and the rest left valid."""
    draft = studio.to_draft(PREOP_CHECK_V2).model_copy(deep=True)
    mutate(draft)
    return draft


def flag_named(draft: ProtocolDraft, label: str) -> DraftQuestionFlag:
    for section in draft.sections:
        for q in section.questions:
            for f in q.flags:
                if f.label == label:
                    return f
    raise LookupError(label)


def red_named(draft: ProtocolDraft, label: str) -> DraftRedFlag:
    return next(f for f in draft.red_flags if f.label == label)


def question(draft: ProtocolDraft, field_key: str) -> DraftQuestion:
    return next(q for s in draft.sections for q in s.questions if q.field_key == field_key)


def set_(obj, **kw):
    for k, v in kw.items():
        setattr(obj, k, v)


BROKEN = {
    "an end_call flag with no sentence": (
        lambda d: set_(flag_named(d, "Patient cannot attend"), say=None),
        "ends the call, so it needs the sentence",
    ),
    "a flag that carries on but speaks": (
        lambda d: set_(flag_named(d, "Attendance in doubt"), say="Oh dear."),
        "only a flag that ends the call speaks",
    ),
    "a red flag that carries on but speaks": (
        lambda d: set_(red_named(d, "Change in fitness for anaesthetic"), say="Hmm."),
        "only a flag that ends the call speaks",
    ),
    "an urgent flag and no sentence afterwards": (
        lambda d: set_(d, urgent=DraftUrgent(timeout_minutes=120, closing=None)),
        "say what the patient is told afterwards",
    ),
    "an urgent sentence that does not promise contact": (
        lambda d: set_(d, urgent=DraftUrgent(timeout_minutes=120, closing="Goodbye now.")),
        "someone will be in touch",
    ),
    "an urgent sentence that says what was found": (
        lambda d: set_(
            d,
            urgent=DraftUrgent(
                timeout_minutes=120, closing="This is serious, so we will be in touch."
            ),
        ),
        "must not tell the patient it is 'serious'",
    ),
    "a value its enum does not declare": (
        lambda d: set_(flag_named(d, "Patient cannot attend"), when_value="maybe"),
        "never holds",
    ),
    "a value trigger on a text question": (
        lambda d: set_(
            flag_named(d, "No adult escort home"), when_value="none", when=None
        ),
        "does not capture a choice",
    ),
    "a text question with no judged condition": (
        lambda d: set_(flag_named(d, "No adult escort home"), when=None, when_value="x"),
        "can only be judged",
    ),
    "a duplicate field key": (
        lambda d: set_(question(d, "escort_home"), field_key="attendance"),
        "used by another question",
    ),
    "the reserved field key": (
        lambda d: set_(question(d, "escort_home"), field_key="anything_else"),
        "reserved for the closing question",
    ),
    "an enum with one value": (
        lambda d: set_(question(d, "attendance"), capture=EnumCapture(values=["confirmed"])),
        "two or more different values",
    ),
    "a red flag its own example does not trip": (
        lambda d: set_(red_named(d, "No adult escort home"), proving_utterance="lovely weather"),
        "does not trip this flag",
    ),
    "a red flag with nothing to listen for": (
        lambda d: set_(red_named(d, "No adult escort home"), patterns=[" ! "]),
        "at least one phrase",
    ),
    "a judged condition quoting a gate phrase": (
        lambda d: set_(
            flag_named(d, "No adult escort home"),
            when="there is nobody to take them home overnight",
        ),
        "quotes 'nobody'",
    ),
    "an over-long question": (
        lambda d: set_(question(d, "attendance"), ask="x " * 400),
        "the limit is 300",
    ),
    "an authored test pointing at no flag": (
        lambda d: set_(d, tests=[AuthoredTest(says="hi", expect="flag_raised", target="rf_nope")]),
        "no flag 'rf_nope'",
    ),
    "an authored test the gate disagrees with": (
        lambda d: set_(
            d,
            tests=[
                AuthoredTest(
                    says="all fine",
                    expect="flag_raised",
                    target="rf_anticoagulant_not_stopped_as_instructed",
                )
            ],
        ),
        "does not trip",
    ),
    "no questions of its own": (
        lambda d: set_(d, sections=[]),
        "at least one question",
    ),
}


@pytest.mark.parametrize("name", list(BROKEN), ids=list(BROKEN))
def test_a_broken_draft_is_refused_with_the_right_message(name):
    mutate, message = BROKEN[name]

    _, report = studio.review(edited(mutate))

    assert any(message in e.message for e in report.errors), (
        f"expected {message!r}, got {[e.message for e in report.errors]}"
    )


def test_a_flag_with_no_trigger_at_all_is_an_error_not_a_crash():
    version, report = studio.review(
        edited(lambda d: set_(flag_named(d, "Attendance in doubt"), when=None, when_value=None))
    )

    assert version is None
    assert report.errors and "no trigger" in report.errors[0].message


def test_warnings_do_not_refuse_publish():
    draft = edited(
        lambda d: set_(red_named(d, "No adult escort home"), patterns=["nobody", "no one"])
    )

    _, report = studio.review(draft)

    assert report.errors == []
    assert any("single word" in w.message for w in report.warnings)


def test_a_single_word_pattern_on_a_flag_that_ends_the_call_says_what_that_costs():
    draft = edited(
        lambda d: d.red_flags.append(
            DraftRedFlag(
                label="Chest pain",
                patterns=["chest"],
                action="end_call",
                say="I am stopping here and someone will ring you.",
                proving_utterance="my chest hurts",
            )
        )
    )

    _, report = studio.review(draft)

    assert report.errors == []
    assert any("ends the call" in w.message for w in report.warnings)


def test_the_prompt_preview_is_what_a_call_would_be_told():
    version = studio.compile_draft(studio.to_draft(WARMUP_V1))

    prompt = studio.preview_prompt(version)

    assert "Sam" in prompt and "How is your day going?" in prompt


def test_a_test_names_a_flag_by_label_and_the_server_resolves_the_id():
    draft = edited(
        lambda d: set_(
            d,
            tests=[
                AuthoredTest(
                    says="there's nobody who can pick me up",
                    expect="flag_raised",
                    target="No adult escort home",
                )
            ],
        )
    )

    version, report = studio.review(draft)

    assert report.errors == []
    assert version.tests[0].target == "rf_no_adult_escort_home"
    # and it opens again in the editor under the label the author wrote
    assert studio.to_draft(version).tests[0].target == "No adult escort home"


def test_what_the_patient_hears_is_the_questions_in_order_with_the_closing_one_last():
    version = studio.compile_draft(studio.to_draft(WARMUP_V1))

    assert studio.heard(version) == [
        "How is your day going?",
        "Before we finish, is there anything else you would like to talk about?",
    ]
