"""Words an author writes once and a call fills in.

An authored question or introduction may name `{patient}`, `{practitioner}` and
`{visit_date}`. Everything else in braces is refused when the protocol is
published (`studio.validate`), so by the time a call renders a string the only
braces left are ours.

Pure, and the one place the values are chosen -- the opening, the system prompt
and the studio's preview all render through here, so what an author previews is
what a patient hears.
"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from shared.contracts.models import ProtocolVersion, QueuedInterview

PLACEHOLDERS = ("patient", "practitioner", "visit_date")

#: A visit is a day on a calendar in the place the patient is going to. The
#: deployment serves NHS England, so that is the zone; a `timestamptz` rendered
#: in the server's would put an evening slot on the wrong day.
VISIT_ZONE = ZoneInfo("Europe/London")

#: Said when an interview reaches a call with no date. Dispatch refuses to queue
#: one for a protocol that speaks the date, so this is for the demo path and for
#: rows older than the rule -- vague rather than wrong.
NO_DATE = "your appointment day"

DEFAULT_OPENING = (
    "Hello {patient}. {practitioner} asked me to have a quick chat with you "
    "before your appointment. Just talk normally, and jump in whenever you like."
)

_TOKEN = re.compile(r"\{(\w*)\}")


def used(text: str | None) -> set[str]:
    """Every `{name}` in the text, known or not."""
    return set(_TOKEN.findall(text or ""))


def unknown(text: str | None) -> set[str]:
    return used(text) - set(PLACEHOLDERS)


def speak_date(when: datetime) -> str:
    """`Thursday 15 October`. No year and no time: said aloud, either is noise."""
    local = when.astimezone(VISIT_ZONE)
    return f"{local:%A} {local.day} {local:%B}"


def practitioner(protocol: ProtocolVersion, interview: QueuedInterview) -> str:
    """Who sent the call: the clinician who dispatched it, else the one the
    author named for the protocol."""
    return interview.practitioner or protocol.clinician.name


def opening_text(protocol: ProtocolVersion) -> str:
    return protocol.opening or DEFAULT_OPENING


def uses_visit_date(protocol: ProtocolVersion) -> bool:
    texts = [protocol.opening, *(q.ask for s in protocol.script.sections for q in s.questions)]
    return any("visit_date" in used(t) for t in texts)


def render(text: str, protocol: ProtocolVersion, interview: QueuedInterview) -> str:
    values = {
        "patient": interview.patient.first_name,
        "practitioner": practitioner(protocol, interview),
        "visit_date": speak_date(interview.scheduled_for) if interview.scheduled_for else NO_DATE,
    }
    return _TOKEN.sub(lambda m: values.get(m.group(1), m.group(0)), text)
