import operator
from typing import Annotated, Any, TypedDict


class State(TypedDict, total=False):
    workflow_id: str
    org_id: str
    user_id: str
    email: dict[str, Any]          # inbound message (or synthetic one for HR/UI-initiated flows)
    intent: str                    # schedule | reschedule | cancel | followup | prep | info | other
    extraction: dict[str, Any]
    context: list[dict]            # RAG hits with source refs
    phase: str                     # propose | confirm | cancel | followup
    candidate_slots: list[dict]
    chosen_slot: dict | None
    rejected_slots: Annotated[list[str], operator.add]
    draft: dict
    pending_action: dict
    approval: dict
    last_results: list[dict]
    results: Annotated[list[dict], operator.add]
    verdict: str                   # ok | conflict | failed
    reply: dict | None
    briefing: dict | None
    rounds: int
    loop: bool                     # negotiation asks scheduling to recompute slots
    status: str
    trace: Annotated[list[str], operator.add]
