"""Mail + Calendar providers. GoogleProvider talks to real Gmail/Calendar APIs; MockProvider is a clearly-labelled
DB-backed demo mode used only when a user has no connected Google account and MOCK_MODE=true."""
import base64
import time
import uuid
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from email.utils import parseaddr

import httpx
from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal
from ..models import Connection, MockEvent, MockMail, User
from .crypto import decrypt_json, encrypt_json
from .slots import iso, parse_iso

TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CAL = "https://www.googleapis.com/calendar/v3"


class ProviderError(Exception):
    def __init__(self, msg: str, retryable: bool = False):
        super().__init__(msg)
        self.retryable = retryable


def with_retries(fn, attempts: int = 3):
    for i in range(attempts):
        try:
            return fn()
        except ProviderError as e:
            if not e.retryable or i == attempts - 1:
                raise
            time.sleep(settings.retry_base_delay * 2**i)


# ------------------------------------------------------------------ mock
class MockProvider:
    mode = "mock"

    def __init__(self, user_id: str, org_id: str, email: str = ""):
        self.user_id, self.org_id, self.email = user_id, org_id, email

    def list_inbox(self):
        with SessionLocal() as db:
            rows = db.scalars(select(MockMail).where(MockMail.user_id == self.user_id, MockMail.direction == "inbound")
                              .order_by(MockMail.received_at.desc())).all()
            return [dict(external_id=r.id, thread_id=r.thread_id, sender=r.sender, recipients=r.recipients,
                         subject=r.subject, body=r.body, received_at=r.received_at, is_demo=r.is_demo) for r in rows]

    def freebusy(self, start: datetime, end: datetime):
        with SessionLocal() as db:
            rows = db.scalars(select(MockEvent).where(MockEvent.user_id == self.user_id)).all()
        return [(parse_iso(r.start), parse_iso(r.end)) for r in rows if parse_iso(r.end) > start and parse_iso(r.start) < end]

    def list_events(self, start: datetime, end: datetime):
        with SessionLocal() as db:
            rows = db.scalars(select(MockEvent).where(MockEvent.user_id == self.user_id).order_by(MockEvent.start)).all()
        return [dict(id=r.id, title=r.title, start=r.start, end=r.end, attendees=r.attendees, link="", is_demo=r.is_demo)
                for r in rows if parse_iso(r.end) > start and parse_iso(r.start) < end]

    def create_event(self, title, start, end, attendees, description="", tz="UTC"):
        with SessionLocal() as db:
            ev = MockEvent(org_id=self.org_id, user_id=self.user_id, title=title, start=start, end=end,
                           attendees=attendees, description=description)
            db.add(ev); db.commit()
            return {"id": ev.id, "link": ""}

    def get_event(self, event_id):
        with SessionLocal() as db:
            r = db.get(MockEvent, event_id)
            return dict(id=r.id, title=r.title, start=r.start, end=r.end, attendees=r.attendees) if r else None

    def delete_event(self, event_id):
        with SessionLocal() as db:
            r = db.get(MockEvent, event_id)
            if r:
                db.delete(r); db.commit()
            return {"deleted": bool(r)}

    def send_email(self, to, subject, body, thread_id=None):
        thread = thread_id or f"mock-{uuid.uuid4().hex[:12]}"
        with SessionLocal() as db:
            m = MockMail(org_id=self.org_id, user_id=self.user_id, direction="sent", thread_id=thread, sender=self.email,
                         recipients=to, subject=subject, body=body, received_at=iso(datetime.now(timezone.utc)))
            db.add(m); db.commit()
            return {"id": m.id, "thread_id": thread}

    def get_sent(self, msg_id):
        with SessionLocal() as db:
            return db.get(MockMail, msg_id) is not None


# ------------------------------------------------------------------ google
class GoogleProvider:
    mode = "google"

    def __init__(self, conn_id: str, email: str = ""):
        self.conn_id, self.email = conn_id, email

    def _token(self, force=False) -> str:
        with SessionLocal() as db:
            c = db.get(Connection, self.conn_id)
            t = decrypt_json(c.token_enc)
            if force or time.time() > t.get("expires_at", 0) - 60:
                r = httpx.post(TOKEN_URL, timeout=20, data={
                    "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
                    "refresh_token": t.get("refresh_token", ""), "grant_type": "refresh_token"})
                if r.status_code != 200:
                    c.status = "expired"; db.commit()
                    raise ProviderError("Google token expired or revoked — reconnect your account in Settings.")
                j = r.json()
                t["access_token"] = j["access_token"]
                t["expires_at"] = time.time() + j.get("expires_in", 3600)
                c.token_enc = encrypt_json(t); c.status = "active"; db.commit()
            return t["access_token"]

    def _req(self, method, url, **kw):
        refreshed = False
        for attempt in range(4):
            r = httpx.request(method, url, headers={"Authorization": f"Bearer {self._token()}"}, timeout=30, **kw)
            if r.status_code == 401 and not refreshed:
                self._token(force=True); refreshed = True; continue
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(settings.retry_base_delay * 2**attempt); continue
            if r.status_code >= 400:
                raise ProviderError(f"Google API {r.status_code}: {r.text[:200]}")
            return r.json() if r.content else {}
        raise ProviderError("Google API unavailable (rate limited or down) after retries", retryable=True)

    @staticmethod
    def _body(payload) -> str:
        def walk(p):
            if p.get("mimeType") == "text/plain" and p.get("body", {}).get("data"):
                return base64.urlsafe_b64decode(p["body"]["data"] + "===").decode("utf-8", "ignore")
            for part in p.get("parts", []) or []:
                got = walk(part)
                if got:
                    return got
            return ""
        return walk(payload)

    def list_inbox(self):
        ids = self._req("GET", f"{GMAIL}/messages", params={"q": "in:inbox newer_than:14d", "maxResults": 20}).get("messages", [])
        out = []
        for m in ids:
            full = self._req("GET", f"{GMAIL}/messages/{m['id']}", params={"format": "full"})
            h = {x["name"].lower(): x["value"] for x in full["payload"].get("headers", [])}
            out.append(dict(external_id=full["id"], thread_id=full["threadId"], sender=h.get("from", ""),
                            recipients=", ".join(filter(None, [h.get("to", ""), h.get("cc", "")])), subject=h.get("subject", ""),
                            body=self._body(full["payload"]) or full.get("snippet", ""),
                            received_at=iso(datetime.fromtimestamp(int(full["internalDate"]) / 1000, timezone.utc)), is_demo=False))
        return out

    def freebusy(self, start, end):
        j = self._req("POST", f"{CAL}/freeBusy", json={"timeMin": iso(start), "timeMax": iso(end), "items": [{"id": "primary"}]})
        return [(parse_iso(b["start"]), parse_iso(b["end"])) for b in j["calendars"]["primary"].get("busy", [])]

    def list_events(self, start, end):
        j = self._req("GET", f"{CAL}/calendars/primary/events", params={
            "timeMin": iso(start), "timeMax": iso(end), "singleEvents": "true", "orderBy": "startTime", "maxResults": 50})
        return [dict(id=e["id"], title=e.get("summary", "(no title)"), start=e["start"].get("dateTime", e["start"].get("date")),
                     end=e["end"].get("dateTime", e["end"].get("date")), attendees=[a["email"] for a in e.get("attendees", [])],
                     link=e.get("htmlLink", ""), is_demo=False) for e in j.get("items", [])]

    def create_event(self, title, start, end, attendees, description="", tz="UTC"):
        j = self._req("POST", f"{CAL}/calendars/primary/events", params={"sendUpdates": "all"}, json={
            "summary": title, "description": description,
            "start": {"dateTime": start, "timeZone": "UTC"}, "end": {"dateTime": end, "timeZone": "UTC"},
            "attendees": [{"email": a} for a in attendees]})
        return {"id": j["id"], "link": j.get("htmlLink", "")}

    def get_event(self, event_id):
        try:
            e = self._req("GET", f"{CAL}/calendars/primary/events/{event_id}")
        except ProviderError:
            return None
        if e.get("status") == "cancelled":
            return None
        return dict(id=e["id"], start=e["start"].get("dateTime"), end=e["end"].get("dateTime"))

    def delete_event(self, event_id):
        self._req("DELETE", f"{CAL}/calendars/primary/events/{event_id}", params={"sendUpdates": "all"})
        return {"deleted": True}

    def send_email(self, to, subject, body, thread_id=None):
        msg = MIMEText(body, "plain", "utf-8")
        msg["To"], msg["Subject"] = to, subject
        payload = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
        if thread_id:
            payload["threadId"] = thread_id
        j = self._req("POST", f"{GMAIL}/messages/send", json=payload)
        return {"id": j["id"], "thread_id": j.get("threadId", thread_id or "")}

    def get_sent(self, msg_id):
        try:
            return bool(self._req("GET", f"{GMAIL}/messages/{msg_id}", params={"format": "minimal"}).get("id"))
        except ProviderError:
            return False


def get_provider(user_id: str):
    with SessionLocal() as db:
        user = db.get(User, user_id)
        conn = db.scalars(select(Connection).where(Connection.user_id == user_id, Connection.provider == "google",
                                                   Connection.status == "active")).first()
        if conn:
            return GoogleProvider(conn.id, user.email)
        if settings.mock_mode:
            return MockProvider(user.id, user.org_id, user.email)
    raise ProviderError("No connected Google account. Connect one in Settings (or enable MOCK_MODE for demo).")


def sender_email(sender: str) -> str:
    return parseaddr(sender)[1].lower()
