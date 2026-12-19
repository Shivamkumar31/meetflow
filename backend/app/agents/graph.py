"""LangGraph assembly. Persistent checkpointing (Postgres in Docker, SQLite locally) lets workflows pause at
`approval` / `wait_reply` interrupts and resume later — even from another process."""
import sqlite3
from functools import lru_cache

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from ..config import settings
from . import nodes
from .state import State


def _scheduling_subgraph():
    sg = StateGraph(State)
    sg.add_node("gather_availability", nodes.gather_availability)
    sg.add_node("find_slots", nodes.find_slots)
    sg.add_edge(START, "gather_availability")
    sg.add_edge("gather_availability", "find_slots")
    sg.add_edge("find_slots", END)
    return sg.compile()


def route_entry(s): return "supervisor" if s.get("intent") else "email_intel"


def route_supervisor(s):
    if s["intent"] in ("schedule", "reschedule"): return "rag_research"
    if s["intent"] == "prep": return "rag_research"
    if s["intent"] in ("cancel", "followup"): return "communication"
    return END


def route_rag(s): return "interview_prep" if s["intent"] == "prep" else "scheduling"


def route_negotiation(s):
    if s.get("status") == "needs_human": return END
    return "scheduling" if s.get("loop") else "communication"


def route_comm(s): return "approval" if s.get("pending_action", {}).get("operations") else END


def route_approval(s): return "action" if s.get("approval", {}).get("approved") else END


def route_verification(s):
    v = s.get("verdict")
    if v == "conflict": return END if s.get("status") == "needs_human" else "scheduling"
    if v == "failed": return END
    if s.get("phase") == "propose": return "wait_reply"
    if s.get("phase") == "confirm" and s["extraction"].get("is_interview"): return "interview_prep"
    return END


def build_graph(checkpointer):
    g = StateGraph(State)
    for name, fn in [("email_intel", nodes.email_intel), ("supervisor", nodes.supervisor), ("rag_research", nodes.rag_research),
                     ("negotiation", nodes.negotiation), ("communication", nodes.communication), ("approval", nodes.approval),
                     ("action", nodes.action), ("verification", nodes.verification), ("wait_reply", nodes.wait_reply),
                     ("interview_prep", nodes.interview_prep)]:
        g.add_node(name, fn)
    g.add_node("scheduling", _scheduling_subgraph())
    g.add_conditional_edges(START, route_entry, ["supervisor", "email_intel"])
    g.add_edge("email_intel", "supervisor")
    g.add_conditional_edges("supervisor", route_supervisor, ["rag_research", "communication", END])
    g.add_conditional_edges("rag_research", route_rag, ["interview_prep", "scheduling"])
    g.add_edge("scheduling", "negotiation")
    g.add_conditional_edges("negotiation", route_negotiation, ["scheduling", "communication", END])
    g.add_conditional_edges("communication", route_comm, ["approval", END])
    g.add_conditional_edges("approval", route_approval, ["action", END])
    g.add_edge("action", "verification")
    g.add_conditional_edges("verification", route_verification, ["scheduling", "wait_reply", "interview_prep", END])
    g.add_edge("wait_reply", "negotiation")
    g.add_edge("interview_prep", END)
    return g.compile(checkpointer=checkpointer)


def make_checkpointer():
    url = settings.database_url
    if url.startswith("postgres"):
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        pool = ConnectionPool(url.replace("+psycopg", ""), max_size=10, kwargs={"autocommit": True, "row_factory": dict_row}, open=True)
        saver = PostgresSaver(pool)
        saver.setup()
        return saver
    if url.startswith("sqlite"):
        from langgraph.checkpoint.sqlite import SqliteSaver
        path = url.replace("sqlite:///", "").rsplit(".", 1)[0] + "_checkpoints.db"
        return SqliteSaver(sqlite3.connect(path, check_same_thread=False))
    return MemorySaver()


@lru_cache(maxsize=1)
def get_graph():
    return build_graph(make_checkpointer())
