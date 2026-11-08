"""Words an author writes once and a call fills in (`{patient}` and the like)."""

from datetime import UTC, datetime

from services.agent.config.protocol import WARMUP_V1
from services.agent.prompts import system_prompt
from services.agent.template import DEFAULT_OPENING, NO_DATE, render, speak_date, uses_visit_date
from services.core import studio
from shared.contracts.models import Patient, QueuedInterview

THURSDAY = datetime(2026, 10, 15, 7, 0, tzinfo=UTC)


def interview(**kw) -> QueuedInterview:
    return QueuedInterview(
        id="iv_1", protocol_id="p", patient=Patient(id="pt_1", first_name="Alice"), **kw
    )


def with_asks(opening, ask):
    draft = studio.to_draft(WARMUP_V1)
    draft.opening = opening
    draft.sections[0].questions[0].ask = ask
    return draft


def test_the_practitioner_is_whoever_sent_the_call_else_the_protocols_own_clinician():
    text = "{practitioner}"
    assert render(text, WARMUP_V1, interview(practitioner="Dr Okoro")) == "Dr Okoro"
    assert render(text, WARMUP_V1, interview()) == WARMUP_V1.clinician.name


def test_the_visit_date_is_said_as_a_day_on_the_london_calendar():
    # 23:30 UTC on the 14th of October is already the 15th in London (BST).
    late = datetime(2026, 10, 14, 23, 30, tzinfo=UTC)
    assert speak_date(late) == "Thursday 15 October"
    assert speak_date(THURSDAY) == "Thursday 15 October"


def test_a_call_with_no_date_says_something_vague_not_something_wrong():
    out = render("booked for {visit_date}", WARMUP_V1, interview())
    assert out == f"booked for {NO_DATE}"


def test_the_default_introduction_is_what_calls_said_before_it_was_authored():
    out = render(DEFAULT_OPENING, WARMUP_V1, interview(practitioner="Dr Okoro"))
    assert out.startswith("Hello Alice. Dr Okoro asked me to have a quick chat")


def test_the_prompt_asks_the_dated_question_and_names_the_practitioner():
    version, report = studio.review(
        with_asks(
            "Hi {patient}, it's {practitioner}'s team.",
            "You're booked for {visit_date}. Still coming?",
        )
    )
    assert report.errors == []

    prompt = system_prompt(version, interview(practitioner="Dr Okoro", scheduled_for=THURSDAY))

    assert "You're booked for Thursday 15 October. Still coming?" in prompt
    assert "on behalf of Dr Okoro" in prompt
    assert "{visit_date}" not in prompt


def test_the_studio_previews_the_introduction_and_questions_filled_in():
    version, _ = studio.review(with_asks("Hi {patient}.", "Booked for {visit_date}?"))
    assert studio.heard_opening(version) == "Hi Sam."
    assert studio.heard(version)[0] == "Booked for Thursday 15 October?"


def test_a_protocol_knows_whether_it_needs_a_date():
    dated, _ = studio.review(with_asks(None, "Booked for {visit_date}?"))
    plain, _ = studio.review(with_asks("Hi {patient}.", "How is your day?"))
    assert uses_visit_date(dated) and not uses_visit_date(plain)


def test_publish_refuses_a_placeholder_nothing_can_fill():
    _, report = studio.review(with_asks("Hi {patint}.", "How is your day?"))
    assert any("{patint}" in e.message for e in report.errors)


def test_publish_refuses_a_placeholder_in_a_sentence_that_is_said_verbatim():
    draft = with_asks(None, "How is your day?")
    draft.urgent.closing = "Someone from {practitioner}'s team will be in touch."
    _, report = studio.review(draft)
    assert any("said exactly as written" in e.message for e in report.errors)


def test_a_dated_protocol_warns_that_dispatch_will_ask_for_a_date():
    _, report = studio.review(with_asks(None, "Booked for {visit_date}?"))
    assert report.errors == []
    assert any("visit date" in w.message for w in report.warnings)


def test_the_authored_introduction_survives_to_draft_and_back():
    version, _ = studio.review(with_asks("Hi {patient}.", "How is your day?"))
    assert studio.to_draft(version).opening == "Hi {patient}."
