"""LangGraph nodes. Deterministic code does validation/conflicts/time math; the LLM (Groq) is used only for
email understanding, reply interpretation and draft polishing — each with a deterministic fallback."""
import hashlib
import json
import re
from datetime import timedelta
from email.utils import parseaddr

from dateparser.search import search_dates
from email_validator import EmailNotValidError, validate_email
from langgraph.types import interrupt
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal
from ..models import ActionLog, User
from ..services import llm, rag
from ..services.providers import ProviderError, get_provider, with_retries
from ..services.slots import (generate_slots, in_working_hours, is_free, iso, label, merge_busy, parse_iso)
from .runtime import load_user, log, utcnow

MAX_ROUNDS = 3
TZ_ABBR = {"IST": "Asia/Kolkata", "PST": "America/Los_Angeles", "PDT": "America/Los_Angeles", "EST": "America/New_York",
           "EDT": "America/New_York", "CST": "America/Chicago", "GMT": "Europe/London", "UTC": "UTC", "BST": "Europe/London"}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


# ------------------------------------------------------------------ helpers
def valid_email(addr: str) -> str | None:
    try:
        return validate_email(addr, check_deliverability=False).normalized
    except EmailNotValidError:
        return None


def extract_times(text: str, tz: str) -> list[str]:
    """Return UTC ISO datetimes for fragments that include a time of day. Date-only mentions are ignored."""
    zone = tz
    for abbr, z in TZ_ABBR.items():
        if re.search(rf"\b{abbr}\b", text):
            zone = z
            text = re.sub(rf"\b{abbr}\b", "", text)
            break
    res = search_dates(text, settings={"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": True,
                                       "TIMEZONE": zone, "TO_TIMEZONE": "UTC"}) or []
    out = []
    for frag, dt in res:
        if re.search(r"\d", frag) and re.search(r"(\d\s*(am|pm)\b|\d:\d\d)", frag, re.I) and "minute" not in frag.lower():
            s = iso(dt)
            if s not in out:
                out.append(s)
    return out


class Analysis(BaseModel):
    intent: str
    is_interview: bool = False
    topic: str = ""
    duration_minutes: int = Field(default=30, ge=10, le=480)
    proposed_times: list[str] = []
    timezone: str = ""
    participants: list[str] = []


def heuristic_analyze(email: dict, user_tz: str, own_email: str) -> dict:
    text = f"{email.get('subject', '')}\n{email.get('body', '')}"
    low = text.lower()
    sender = parseaddr(email.get("sender", ""))[1].lower()
    if re.search(r"unsubscribe|no-?reply|newsletter", low + sender):
        intent = "other"
    elif re.search(r"\b(cancel|call off|withdraw)\w*", low):
        intent = "cancel"
    elif re.search(r"\breschedul\w*|\bmove (the|our) (meeting|call|interview)|different time", low):
        intent = "reschedule"
    elif re.search(r"\b(schedule|meeting|interview|call|availab\w+|catch up|sync|slot|chat)\b", low):
        intent = "schedule"
    else:
        intent = "other"
    m = re.search(r"(\d{2,3})\s*[- ]?\s*(min|minutes)\b|(\d(?:\.\d)?)\s*[- ]?\s*(hour|hr)s?\b", low)
    dur = 30
    if m:
        dur = int(m.group(1)) if m.group(1) else int(float(m.group(3)) * 60)
    elif "interview" in low:
        dur = 45
    emails = [e.lower() for e in EMAIL_RE.findall(email.get("recipients", "") + " " + email.get("body", ""))]
    parts = sorted({e for e in emails + [sender] if e and e != own_email.lower()})
    return {"intent": intent, "is_interview": "interview" in low, "topic": email.get("subject", "")[:120],
            "duration_minutes": dur, "proposed_times": extract_times(text, user_tz) if intent != "other" else [],
            "timezone": user_tz, "participants": parts}


def llm_analyze(email: dict, user_tz: str, own_email: str) -> dict | None:
    if not llm.available():
        return None
    system = ("You analyse emails for a scheduling assistant. Return JSON: {intent: schedule|reschedule|cancel|other, "
              "is_interview: bool, topic: str, duration_minutes: int, proposed_times: [ISO-8601 datetimes WITH offset], "
              "timezone: IANA tz or '', participants: [email addresses other than the user]}. Only list times the sender "
              f"explicitly proposes. Current UTC time: {utcnow().isoformat()}. User timezone: {user_tz}.")
    raw = llm.chat_json(system, f"From: {email.get('sender')}\nSubject: {email.get('subject')}\n\n{email.get('body', '')[:4000]}")
    try:
        a = Analysis(**raw).model_dump()
        if a["intent"] not in ("schedule", "reschedule", "cancel", "other"):
            return None
        a["proposed_times"] = [iso(parse_iso(t)) for t in a["proposed_times"]]
        a["participants"] = [p for p in a["participants"] if p.lower() != own_email.lower()]
        return a
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ nodes
def email_intel(state):
    user = load_user(state["user_id"])
    a = llm_analyze(state["email"], user.timezone, user.email) or heuristic_analyze(state["email"], user.timezone, user.email)
    sender = valid_email(parseaddr(state["email"].get("sender", ""))[1] or "")
    ext = {k: a[k] for k in ("is_interview", "topic", "duration_minutes", "proposed_times", "timezone", "participants")}
    ext["timezone"] = ext["timezone"] or user.timezone
    ext["requester_email"] = sender
    ext["requester_name"] = (parseaddr(state["email"].get("sender", ""))[0] or (sender or "there").split("@")[0]).split(" ")[0]
    msg = f"Classified as '{a['intent']}' ({'LLM' if llm.available() else 'rules'}); {len(ext['proposed_times'])} proposed time(s) found"
    log(state, "email_intelligence", msg, ext)
    return {"intent": a["intent"], "extraction": ext, "rounds": 0, "status": "running", "trace": [msg]}


def supervisor(state):
    intent = state["intent"]
    phase = {"schedule": "propose", "reschedule": "propose", "cancel": "cancel", "followup": "followup"}.get(intent, "none")
    msg = f"Supervisor routing intent '{intent}'"
    log(state, "supervisor", msg)
    upd = {"phase": phase, "trace": [msg]}
    if phase == "none" and intent != "prep":
        upd["status"] = "no_action"
    return upd


def rag_research(state):
    ext = state["extraction"]
    user = load_user(state["user_id"])
    queries = [ext.get("topic") or "", ext.get("query") or "", ext.get("candidate_name") or "", ext.get("role") or ""]
    q = " ".join(x for x in queries if x).strip() or state["email"].get("subject", "")
    hits = rag.search(state["org_id"], state["user_id"], user.role, q, k=5) if q else []
    msg = f"RAG retrieved {len(hits)} chunk(s) from {len({h['source']['doc_id'] for h in hits})} document(s)"
    log(state, "rag_research", msg, {"sources": [h["source"] for h in hits]})
    return {"context": hits, "trace": [msg]}


# ---- scheduling subgraph nodes (compiled as a subgraph in graph.py)
def gather_availability(state):
    ext = state["extraction"]
    user = load_user(state["user_id"])
    emails = {e.lower() for e in ext.get("participants", [])}
    with SessionLocal() as db:
        people = [user] + db.scalars(select(User).where(User.org_id == state["org_id"], User.id != user.id)).all()
    people = [p for p in people if p.id == user.id or p.email.lower() in emails]
    start, end = utcnow(), utcnow() + timedelta(days=21)
    busy, unknown, checked = [], [], []
    for p in people:
        try:
            busy += get_provider(p.id).freebusy(start, end)
            checked.append(p.email)
        except ProviderError as e:
            unknown.append(f"{p.email}: {e}")
    external = [e for e in emails if e not in {p.email.lower() for p in people} and e != (ext.get("requester_email") or "")]
    msg = f"Checked live calendars for {len(checked)} internal participant(s); external/unchecked: {len(external) + len(unknown)}"
    log(state, "scheduling", msg, {"checked": checked, "unchecked": external, "errors": unknown})
    return {"extraction": {**ext, "_busy": [[iso(s), iso(e)] for s, e in merge_busy(busy)], "_unchecked": external + unknown},
            "trace": [msg]}


def find_slots(state):
    ext = state["extraction"]
    user = load_user(state["user_id"])
    tz = ext.get("timezone") or user.timezone
    dur = ext.get("duration_minutes", 30)
    busy = [(parse_iso(s), parse_iso(e)) for s, e in ext.get("_busy", [])]
    rejected = set(state.get("rejected_slots", []))
    now = utcnow()
    chosen = None
    for t in ext.get("proposed_times", []):
        s = parse_iso(t)
        e = s + timedelta(minutes=dur)
        if s > now + timedelta(hours=1) and iso(s) not in rejected and is_free(busy, s, e) and in_working_hours(s, e, user.timezone):
            chosen = {"start": iso(s), "end": iso(e)}
            break
    slots = generate_slots(busy, user.timezone, dur, now + timedelta(hours=12), exclude=rejected)
    msg = (f"Requested time {label(chosen['start'], tz)} is free" if chosen else
           f"No requested time works; generated {len(slots)} alternative slot(s)")
    log(state, "scheduling", msg, {"chosen": chosen, "slots": slots})
    return {"chosen_slot": chosen, "candidate_slots": slots, "trace": [msg]}


# ---- negotiation
def interpret_reply(text: str, offered: list[dict], tz: str) -> dict:
    if llm.available():
        listing = "\n".join(f"{i + 1}. {label(s['start'], tz)}" for i, s in enumerate(offered))
        raw = llm.chat_json("Classify a reply to proposed meeting times. JSON: {decision: accept|new_times|decline|unclear, "
                            f"chosen_index: int (1-based) or null, new_times: [ISO datetimes with offset]}}. Now: {utcnow().isoformat()}. Tz: {tz}.",
                            f"Offered:\n{listing}\n\nReply:\n{text[:3000]}")
        try:
            if raw and raw.get("decision") in ("accept", "new_times", "decline", "unclear"):
                if raw["decision"] == "accept" and raw.get("chosen_index") and 1 <= int(raw["chosen_index"]) <= len(offered):
                    return {"decision": "accept", "slot": offered[int(raw["chosen_index"]) - 1]}
                if raw["decision"] == "new_times" and raw.get("new_times"):
                    return {"decision": "new_times", "times": [iso(parse_iso(t)) for t in raw["new_times"]]}
                if raw["decision"] in ("decline", "unclear"):
                    return {"decision": raw["decision"]}
        except Exception:  # noqa: BLE001
            pass
    low = text.lower()
    times = extract_times(text, tz)
    for t in times:
        for s in offered:
            if abs((parse_iso(t) - parse_iso(s["start"])).total_seconds()) < 60:
                return {"decision": "accept", "slot": s}
    if times:
        return {"decision": "new_times", "times": times}
    ords = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}
    m = re.search(r"(?:option|slot|number|#)\s*(\d)", low)
    idx = int(m.group(1)) if m else next((v for k, v in ords.items() if re.search(rf"\b{k}\b", low)), None)
    if idx and 1 <= idx <= len(offered):
        return {"decision": "accept", "slot": offered[idx - 1]}
    if re.search(r"can'?t|cannot|unavailable|none of|doesn'?t work|does not work|not available|no longer", low):
        return {"decision": "decline"}
    if re.search(r"works|sounds good|confirm|perfect|\byes\b|fine|great", low) and offered:
        return {"decision": "accept", "slot": offered[0]}
    return {"decision": "unclear"}


def negotiation(state):
    rounds = state.get("rounds", 0)
    user = load_user(state["user_id"])
    reply = state.get("reply")
    ext = state["extraction"]
    if reply:
        res = interpret_reply(reply.get("text", ""), state.get("candidate_slots", []), ext.get("timezone") or user.timezone)
        msg = f"Interpreted reply as '{res['decision']}'"
        log(state, "negotiation", msg, res)
        if res["decision"] == "accept":
            return {"chosen_slot": res["slot"], "phase": "confirm", "reply": None, "loop": False, "trace": [msg]}
        if res["decision"] == "unclear" or rounds + 1 >= MAX_ROUNDS:
            return {"status": "needs_human", "reply": None, "phase": "none", "loop": False, "trace": [msg + " — escalating to a human"]}
        upd = {"rounds": rounds + 1, "reply": None, "chosen_slot": None, "phase": "propose", "loop": True,
               "rejected_slots": [s["start"] for s in state.get("candidate_slots", [])], "trace": [msg]}
        if res["decision"] == "new_times":
            upd["extraction"] = {**ext, "proposed_times": res["times"]}
        else:
            upd["extraction"] = {**ext, "proposed_times": []}
        return upd
    if state.get("chosen_slot"):
        msg = "Accepting the requested time"
        log(state, "negotiation", msg)
        return {"phase": "confirm", "loop": False, "trace": [msg]}
    if state.get("candidate_slots"):
        msg = f"Counter-proposing {len(state['candidate_slots'])} slot(s)"
        log(state, "negotiation", msg)
        return {"phase": "propose", "loop": False, "trace": [msg]}
    msg = "No mutually free slot found — escalating to a human"
    log(state, "negotiation", msg)
    return {"status": "needs_human", "phase": "none", "loop": False, "trace": [msg]}


def wait_reply(state):
    reply = interrupt({"type": "await_reply", "workflow_id": state["workflow_id"],
                       "waiting_for": state["extraction"].get("requester_email"), "offered": state.get("candidate_slots", [])})
    log(state, "negotiation", "Reply received — resuming workflow")
    return {"reply": reply, "status": "running", "trace": ["Reply received; resumed"]}


# ---- communication
def _name(user): return user.name.split(" ")[0]


def _polish(subject: str, body: str, must_contain: list[str]) -> tuple[str, str]:
    raw = llm.chat_json("Polish this business email: concise, warm, professional. Keep every date/time string EXACTLY as written. "
                        "Return JSON {subject, body}.", json.dumps({"subject": subject, "body": body})) if llm.available() else None
    if raw and isinstance(raw.get("body"), str) and all(m in raw["body"] for m in must_contain):
        return str(raw.get("subject") or subject), raw["body"]
    return subject, body


def communication(state):
    user = load_user(state["user_id"])
    ext, phase = state["extraction"], state["phase"]
    tz = ext.get("timezone") or user.timezone
    prov = get_provider(user.id)
    subj0 = state.get("email", {}).get("subject", "") or ext.get("topic") or "Meeting"
    subject = subj0 if subj0.lower().startswith("re:") else f"Re: {subj0}"
    to = ext.get("requester_email")
    topic = ext.get("topic") or "our meeting"
    thread = state.get("email", {}).get("thread_id") or None
    ops: list[dict] = []
    if phase == "followup":
        subject, body = ext["subject"], ext["body"]
        ops.append({"type": "send_email", "to": to, "subject": subject, "body": body, "thread_id": None})
    elif phase == "propose":
        lines = "\n".join(f"{i + 1}. {label(s['start'], tz)}" for i, s in enumerate(state["candidate_slots"]))
        intro = "Thanks for reaching out." if not state.get("rounds") else "Thanks for getting back to me."
        alt = "" if state.get("chosen_slot") else "Unfortunately the times mentioned don't fit my calendar, but "
        body = (f"Hi {ext.get('requester_name', 'there')},\n\n{intro} {alt}I'm available at any of these times for {topic}:\n\n{lines}\n\n"
                f"Please reply with the option that works best for you (or suggest another time).\n\nBest regards,\n{_name(user)}")
        subject, body = _polish(subject, body, [label(s["start"], tz) for s in state["candidate_slots"]])
        ops.append({"type": "send_email", "to": to, "subject": subject, "body": body, "thread_id": thread})
    elif phase == "confirm":
        slot = state["chosen_slot"]
        when = label(slot["start"], tz)
        attendees = [a for a in [to, *ext.get("participants", [])] if a]
        attendees = sorted({a.lower() for a in attendees if a.lower() != user.email.lower() and valid_email(a)})
        body = (f"Hi {ext.get('requester_name', 'there')},\n\nConfirmed — we're set for {topic} on {when}. "
                f"A calendar invite is on its way.\n\nBest regards,\n{_name(user)}")
        subject, body = _polish(subject, body, [when])
        if ext.get("event_id"):
            ops.append({"type": "delete_event", "event_id": ext["event_id"]})
        ops.append({"type": "create_event", "title": ext.get("event_title") or topic, "start": slot["start"], "end": slot["end"],
                    "attendees": attendees, "description": f"Scheduled by MeetFlow AI for {user.name}", "timezone": tz})
        ops.append({"type": "send_email", "to": to, "subject": subject, "body": body, "thread_id": thread})
    elif phase == "cancel":
        ev = ext.get("event_id")
        title = ext.get("event_title") or ""
        if not ev:  # find upcoming event with this attendee
            for e in prov.list_events(utcnow(), utcnow() + timedelta(days=60)):
                if to and to.lower() in [a.lower() for a in e["attendees"]]:
                    ev, title = e["id"], e["title"]; break
        if ev:
            ops.append({"type": "delete_event", "event_id": ev})
        reason = ext.get("reason") or ""
        body = (f"Hi {ext.get('requester_name', 'there')},\n\nI'm writing to let you know that {title or 'our meeting'} has been cancelled."
                f"{(' ' + reason) if reason else ''}\n\nApologies for any inconvenience.\n\nBest regards,\n{_name(user)}")
        ops.append({"type": "send_email", "to": to, "subject": f"Cancelled: {title or topic}", "body": body, "thread_id": thread})
        subject = f"Cancelled: {title or topic}"
        if not ev:
            log(state, "communication", "No matching calendar event found; only the email will be sent")
    if not to or not valid_email(to):
        msg = f"Invalid or missing recipient email ({to!r}) — cannot draft"
        log(state, "communication", msg)
        return {"status": "needs_human", "pending_action": {}, "trace": [msg]}
    for o in ops:
        if o["type"] == "send_email":
            o["to"] = valid_email(o["to"])
    msg = f"Drafted {len(ops)} operation(s) for approval: " + ", ".join(o["type"] for o in ops)
    log(state, "communication", msg)
    return {"draft": {"subject": subject, "to": to}, "pending_action": {"operations": ops, "phase": phase,
            "summary": msg}, "trace": [msg]}


def approval(state):
    decision = interrupt({"type": "approval", "workflow_id": state["workflow_id"], "phase": state.get("phase"),
                          "operations": state["pending_action"]["operations"], "summary": state["pending_action"]["summary"]})
    decision = decision or {}
    ops = state["pending_action"]["operations"]
    edits = decision.get("edits") or {}
    if decision.get("approved") and edits:
        for o in ops:
            if o["type"] == "send_email":
                o["subject"] = edits.get("subject") or o["subject"]
                o["body"] = edits.get("body") or o["body"]
    ok = bool(decision.get("approved"))
    msg = "Human approved the actions" + (" (with edits)" if edits and ok else "") if ok else "Human rejected the actions"
    log(state, "approval", msg)
    return {"approval": {"approved": ok}, "pending_action": {**state["pending_action"], "operations": ops},
            "status": "running" if ok else "rejected", "trace": [msg]}


# ---- action + verification
def _idem(state, i, op) -> str:
    core = json.dumps({k: v for k, v in op.items() if k not in ("body", "subject")}, sort_keys=True)
    return hashlib.sha256(f"{state['workflow_id']}:{state.get('rounds', 0)}:{i}:{core}".encode()).hexdigest()[:40]


def action(state):
    prov = get_provider(state["user_id"])
    results, ok_all = [], True
    for i, op in enumerate(state["pending_action"]["operations"]):
        key = _idem(state, i, op)
        with SessionLocal() as db:
            prior = db.scalars(select(ActionLog).where(ActionLog.idem_key == key)).first()
        if prior:
            results.append({**prior.result, "deduplicated": True}); continue
        try:
            if op["type"] == "create_event":
                s, e = parse_iso(op["start"]), parse_iso(op["end"])
                if not is_free(prov.freebusy(s - timedelta(minutes=1), e + timedelta(minutes=1)), s, e):
                    results.append({"op": op["type"], "ok": False, "error": "conflict"}); ok_all = False; break
                res = with_retries(lambda: prov.create_event(op["title"], op["start"], op["end"], op["attendees"], op["description"], op["timezone"]))
            elif op["type"] == "delete_event":
                res = with_retries(lambda: prov.delete_event(op["event_id"]))
            elif op["type"] == "send_email":
                res = with_retries(lambda: prov.send_email(op["to"], op["subject"], op["body"], op.get("thread_id")))
            else:
                raise ProviderError(f"Unknown op {op['type']}")
            r = {"op": op["type"], "ok": True, "result": res, "start": op.get("start"), "mode": prov.mode}
            with SessionLocal() as db:
                db.add(ActionLog(idem_key=key, org_id=state["org_id"], workflow_id=state["workflow_id"], op_type=op["type"], result=r))
                db.commit()
            results.append(r)
        except ProviderError as e:
            results.append({"op": op["type"], "ok": False, "error": str(e)}); ok_all = False; break
    msg = f"Executed {sum(1 for r in results if r.get('ok'))}/{len(state['pending_action']['operations'])} operation(s)"
    log(state, "action", msg, {"results": results})
    return {"last_results": results, "results": results, "trace": [msg]}


def verification(state):
    prov = get_provider(state["user_id"])
    res = state.get("last_results", [])
    verdict, notes = "ok", []
    if any(r.get("error") == "conflict" for r in res):
        verdict = "conflict"; notes.append("Slot was taken before booking (double-booking prevented)")
    elif any(not r.get("ok") for r in res):
        verdict = "failed"; notes += [r.get("error", "error") for r in res if not r.get("ok")]
    else:
        for r in res:
            if r["op"] == "create_event":
                ev = prov.get_event(r["result"]["id"])
                if not ev or abs((parse_iso(ev["start"]) - parse_iso(r["start"])).total_seconds()) > 60:
                    verdict = "failed"; notes.append("Created event could not be verified")
            if r["op"] == "send_email" and not r.get("deduplicated") and not prov.get_sent(r["result"]["id"]):
                verdict = "failed"; notes.append("Sent email could not be verified")
    msg = f"Verification: {verdict}" + (f" — {'; '.join(notes)}" if notes else "")
    log(state, "verification", msg)
    upd = {"verdict": verdict, "trace": [msg]}
    if verdict == "conflict":
        upd.update(rounds=state.get("rounds", 0) + 1, rejected_slots=[state["chosen_slot"]["start"]] if state.get("chosen_slot") else [])
        if upd["rounds"] >= MAX_ROUNDS:
            upd["status"] = "needs_human"
    elif verdict == "failed":
        upd["status"] = "failed"
    elif state.get("phase") == "propose":
        upd["status"] = "awaiting_reply"
    else:
        upd["status"] = "completed"
    return upd


# ---- interview preparation
def interview_prep(state):
    user = load_user(state["user_id"])
    ext = state["extraction"]
    name, role = ext.get("candidate_name") or ext.get("requester_name") or "", ext.get("role") or ext.get("topic") or ""
    def top(q, types, k=3): return rag.search(state["org_id"], state["user_id"], user.role, q, k=k, doc_types=types)
    resume, jd, policy = top(f"{name} resume experience skills projects", ["resume"]), top(f"{role} requirements responsibilities", ["job_description"]), top("interview guidelines evaluation", ["policy", "guideline"], 2)
    tok = lambda hits: set(w for h in hits for w in rag.TOKEN.findall(h["text"].lower()) if len(w) > 3)
    stop = {"with", "that", "this", "will", "have", "from", "your", "experience", "years", "team", "work", "skills", "ability", "strong"}
    matched = sorted((tok(resume) & tok(jd)) - stop)[:12]
    gaps = sorted((tok(jd) - tok(resume)) - stop)[:8]
    questions = [f"Walk us through a project where you used {m}." for m in matched[:4]] + [f"How would you ramp up on {g}?" for g in gaps[:3]]
    questions += ["Describe a time you handled ambiguity or changing requirements.", "What do you want to learn in this role?"]
    briefing = {"candidate": name, "role": role, "matched_skills": matched, "possible_gaps": gaps, "suggested_questions": questions,
                "resume_excerpts": resume, "role_excerpts": jd, "policy_excerpts": policy,
                "note": "Keyword-based overlap; verify against the full documents." if not llm.available() else ""}
    if llm.available() and (resume or jd):
        raw = llm.chat_json("You prepare interviewers. Using ONLY the excerpts, return JSON {summary: str, suggested_questions: [str]} (max 8 questions).",
                            json.dumps({"resume": [h["text"] for h in resume], "job": [h["text"] for h in jd], "policy": [h["text"] for h in policy]})[:9000])
        if raw and isinstance(raw.get("suggested_questions"), list):
            briefing["summary"], briefing["suggested_questions"] = str(raw.get("summary", "")), [str(q) for q in raw["suggested_questions"]][:8]
    msg = f"Prepared interview briefing ({len(resume)} resume / {len(jd)} JD / {len(policy)} policy sources)"
    log(state, "interview_prep", msg)
    return {"briefing": briefing, "status": "completed" if state.get("intent") == "prep" else state.get("status", "completed"), "trace": [msg]}
