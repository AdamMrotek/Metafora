"""The clinician's read of the record, and the four writes onto it.

All behind `require_role`, and all handing the identity on to `reads.py`,
`dispatch.py`, `acknowledgements.py` or `ledger.py` rather than stopping at the
door with it. The writes live here rather than in a router of their own so
that they inherit the same standing guard the reads do: a file split by
*audience* keeps that property, and a file split by verb would not.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from services.agent.template import uses_visit_date
from services.core import (
    acknowledgements,
    broadcaster,
    dispatch,
    invitations,
    ledger,
    protocols,
    reads,
    sse,
)
from services.core.db import pool
from shared.auth import ClinicalReader, allow, require
from shared.contracts.models import (
    Acknowledgement,
    DispatchRequest,
    InterviewDetail,
    InterviewPage,
    InterviewSort,
    InterviewSummary,
    Invitation,
    Overview,
    ProtocolOption,
    Signature,
    SignatureRequest,
)

# The guard is declared twice on purpose. On the router it is the standing
# guarantee — a route added to this file tomorrow is behind it whether or not
# whoever adds it remembers. On the handler it is how the identity arrives, so
# it can be handed to the query. FastAPI caches the sub-dependency that does the
# work (verify, then the `config.accounts` lookup), so the second is a set
# membership test and not a second round trip.
router = APIRouter(
    tags=["clinical"],
    dependencies=[Depends(require("record.read"))],
)


@router.get("/interviews")
async def list_interviews(
    user: ClinicalReader,
    sort: InterviewSort = "urgency",
    q: str | None = Query(default=None, max_length=120),
    protocol: str | None = Query(default=None, max_length=120),
    page: int = Query(default=0, ge=0),
    limit: int = Query(default=reads.DEFAULT_LIMIT, ge=1, le=reads.MAX_LIMIT),
) -> InterviewPage:
    """One page of the review table, ordered and filtered by the database.

    Every parameter used to be a decision the browser made about a hundred rows
    it had already been given. That was workable while the record was small and
    silently wrong once it was not — a caller cannot triage a window it cannot
    see past — so the sort, the search, the protocol filter and the page all
    happen where the whole record is, and `total` comes back with the rows.

    `sort` is a `Literal`, so an unknown one is a 422 from the validator rather
    than a branch here.
    """
    return await reads.interviews(
        user, sort=sort, search=q, protocol_id=protocol, page=page, limit=limit
    )


# Declared ahead of `GET /interviews/{interview_id}` below, or Starlette would
# match `/interviews/stream` as `interview_id="stream"`.
@router.get("/interviews/stream")
async def stream_interviews(user: ClinicalReader, request: Request) -> StreamingResponse:
    """A nudge, not a payload — the browser refetches the band it already
    fetches. See `services/core/broadcaster.py` and `services/core/sse.py`.

    Three layers, in order: `ClinicalReader` is the door — can this caller open
    a stream at all. `sse.stream_events` is the wire mechanics — heartbeat,
    disconnect, shutdown — and knows nothing about interviews or caseloads.
    `authorize` is the one line neither of those may own: whether *this*
    subscriber may see *this* interview, answered by the same scoped query
    every other read uses. It runs on every item with no default, so this
    route cannot forward an escalation nobody checked.
    """
    return StreamingResponse(_stream_events(user, request), media_type="text/event-stream")


async def _stream_events(user: ClinicalReader, request: Request):
    """Pulled out of `stream_interviews` so a test can drive it with a fake
    request instead of a real streaming connection."""
    queue = broadcaster.escalations.subscribe()
    try:
        async for chunk in sse.stream_events(
            request,
            queue,
            broadcaster.SHUTDOWN,
            authorize=lambda interview_id: reads.in_scope(user, interview_id),
        ):
            yield chunk
    finally:
        broadcaster.escalations.unsubscribe(queue)


@router.get("/overview")
async def get_overview(user: ClinicalReader) -> Overview:
    """The three tiles, the escalation band, what is still out, and the protocol
    filter's options — every dashboard number that is about the whole caseload
    rather than about one page of it.

    A separate route rather than fields on the page above, because these do not
    change when a clinician sorts a table or types in its search box, and a
    dashboard that recounted its escalations on every keystroke would be
    spending a query to redraw a number that cannot have moved.
    """
    return await reads.overview(user)


@router.get("/patients/{patient_id}/interviews")
async def patient_history(patient_id: str, user: ClinicalReader) -> list[InterviewSummary]:
    """One patient's interviews, oldest first — scoped like everything else.

    The id arrives from a row the caller was already shown, and a route that
    treated that as permission would be one guessed id away from reading
    somebody else's history.
    """
    return await reads.history(user, patient_id)


@router.get("/interviews/{interview_id}")
async def get_interview(
    interview_id: str,
    user: ClinicalReader,
) -> InterviewDetail:
    """One interview, its results, and its transcript inline in `seq` order —
    **including the safety scans that matched nothing**. The dashboard's detail
    screen is specified on those, and a route that dropped them could not be
    un-dropped from the UI."""
    try:
        return await reads.interview(user, interview_id)
    except reads.NotFound as exc:
        # 404 rather than 403 for an interview belonging to someone else: a 403
        # would confirm the id exists, which is most of what a fishing caller
        # wanted to learn.
        raise HTTPException(404, f"no interview {interview_id}") from exc


@router.get("/protocols")
async def list_protocols(_user: allow("protocol.offered")) -> list[ProtocolOption]:
    """What the composer's *what* field offers.

    Read from the registry's *offered* set, not from the review table: a protocol
    nothing has run yet still has to be dispatchable, and a fresh database has no
    interviews to derive a list from.

    Offered and not merely published, because the catalog keeps every version
    ever written so old interviews stay readable, and a superseded or withdrawn
    one is not something to offer a clinician composing a new call.
    """
    return [
        ProtocolOption(id=p.id, label=p.label, needs_visit_date=uses_visit_date(p))
        for p in await protocols.offered()
    ]


@router.post("/interviews", status_code=201)
async def dispatch_interview(
    body: DispatchRequest,
    user: allow("interview.dispatch"),
) -> InterviewSummary:
    """Queue a call for someone. Returns the row the review table draws for it.

    No link is minted here. Creating the interview and issuing the invitation
    are separate acts because they have different lifetimes — a queued call
    outlives the link that was sent for it, and a link can be reissued without
    the call being re-queued.
    """
    try:
        return await dispatch.create_interview(user, body)
    except dispatch.Refused as exc:
        raise HTTPException(400, str(exc)) from exc
    except reads.NotFound as exc:
        # A patient outside this caller's scope, answered exactly as a read
        # outside it is: 403 would confirm the id names somebody.
        raise HTTPException(404, f"no patient {body.patient_id}") from exc


@router.post("/interviews/{interview_id}/invitation")
async def mint_invitation(
    interview_id: str,
    user: allow("invitation.mint"),
) -> Invitation:
    """The link for this interview — the live one if there is one, else a new one.

    The scope check is the read: `reads.summary` refuses an interview this
    caller may not see, so a clinician cannot mint a working link into someone
    else's caseload. Reused rather than re-minted on a second click, because the
    first URL may already be in a patient's inbox — see `invitations.py`.
    """
    try:
        await reads.summary(user, interview_id)
    except reads.NotFound as exc:
        raise HTTPException(404, f"no interview {interview_id}") from exc

    live = pool()
    if live is None:
        raise HTTPException(503, "this deployment has no database, so it issues no links")
    return await invitations.mint(live, interview_id)


@router.post("/interviews/{interview_id}/acknowledge")
async def acknowledge_interview(
    interview_id: str,
    user: allow("flag.acknowledge"),
) -> Acknowledgement:
    """*I have this.* The only thing that clears a red flag off the band.

    No body, because there is nothing to say: the acknowledgement records that
    a named clinician has taken the call, and what they then decided belongs to
    the sign-off or to the practice's own systems.

    Idempotent, and the scope check is inside the `update` rather than in front
    of it — see `acknowledgements.py`.
    """
    try:
        return await acknowledgements.acknowledge(user, interview_id)
    except reads.NotFound as exc:
        raise HTTPException(404, f"no interview {interview_id}") from exc


@router.post("/interviews/{interview_id}/signature")
async def sign_interview(
    interview_id: str,
    body: SignatureRequest,
    user: allow("interview.sign"),
) -> Signature:
    """Sign this interview, irreversibly, pinned to the ledger's head.

    409 for a second attempt — unlike the acknowledgement, this is not
    idempotent: answering 200 with the first signature would tell a caller
    their own sign-off happened when it did not. 400 for a call that has not
    ended, because its own record is still being written under it.
    """
    try:
        return await ledger.sign(user, interview_id, body)
    except reads.NotFound as exc:
        raise HTTPException(404, f"no interview {interview_id}") from exc
    except ledger.AlreadySigned as exc:
        raise HTTPException(409, "this interview is already signed") from exc
    except ledger.NotReady as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/interviews/{interview_id}/ledger")
async def get_ledger(interview_id: str, user: ClinicalReader) -> Signature:
    """The signature for this interview, read back exactly as it was written —
    what the composer already carries on `InterviewDetail.signature`, fetched
    on its own so a signed hash can be re-checked independently of the rest of
    the screen."""
    try:
        return await ledger.ledger(user, interview_id)
    except reads.NotFound as exc:
        raise HTTPException(404, f"no interview {interview_id}") from exc
    except ledger.NotSigned as exc:
        raise HTTPException(404, "this interview has not been signed") from exc
