import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user
from ..models import Connection, MockEvent, MockMail, User
from ..security import create_token, decode_token
from ..services.crypto import encrypt_json
from ..services.slots import iso

router = APIRouter(prefix="/integrations", tags=["integrations"])
SCOPES = ["openid", "email", "https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.send",
          "https://www.googleapis.com/auth/calendar.events", "https://www.googleapis.com/auth/calendar.freebusy"]


@router.get("")
def status(u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.scalars(select(Connection).where(Connection.user_id == u.id, Connection.provider == "google")).first()
    return {"google": {"connected": bool(c), "status": c.status if c else None, "account": c.account_email if c else None,
                       "configured": bool(settings.google_client_id and settings.google_client_secret), "scopes": SCOPES},
            "mock_mode": settings.mock_mode, "microsoft": {"available": False, "note": "Microsoft Graph is planned (future integration)."}}


@router.get("/google/auth-url")
def auth_url(u: User = Depends(current_user)):
    if not (settings.google_client_id and settings.google_client_secret):
        raise HTTPException(400, "Google OAuth is not configured. Set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET in .env")
    state = create_token(u.id, {"purpose": "google_oauth"}, minutes=10)
    q = urlencode({"client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri, "response_type": "code",
                   "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "state": state})
    return {"url": f"https://accounts.google.com/o/oauth2/v2/auth?{q}"}


@router.get("/google/callback")
def callback(code: str, state: str, db: Session = Depends(get_db)):
    try:
        data = decode_token(state)
        assert data.get("purpose") == "google_oauth"
    except Exception:
        raise HTTPException(400, "Invalid OAuth state")
    user = db.get(User, data["sub"])
    r = httpx.post("https://oauth2.googleapis.com/token", timeout=20, data={
        "code": code, "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
        "redirect_uri": settings.google_redirect_uri, "grant_type": "authorization_code"})
    if r.status_code != 200:
        raise HTTPException(400, "Google token exchange failed")
    tok = r.json()
    info = httpx.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=20).json()
    blob = {"access_token": tok["access_token"], "refresh_token": tok.get("refresh_token", ""), "expires_at": time.time() + tok.get("expires_in", 3600)}
    c = db.scalars(select(Connection).where(Connection.user_id == user.id, Connection.provider == "google")).first()
    if c:
        if not blob["refresh_token"]:
            from ..services.crypto import decrypt_json
            blob["refresh_token"] = decrypt_json(c.token_enc).get("refresh_token", "")
        c.token_enc, c.status, c.account_email, c.scopes = encrypt_json(blob), "active", info.get("email", ""), tok.get("scope", "")
    else:
        db.add(Connection(org_id=user.org_id, user_id=user.id, account_email=info.get("email", ""), token_enc=encrypt_json(blob), scopes=tok.get("scope", "")))
    db.commit()
    return RedirectResponse(f"{settings.frontend_url}/settings?connected=google")


@router.delete("/google")
def disconnect(u: User = Depends(current_user), db: Session = Depends(get_db)):
    for c in db.scalars(select(Connection).where(Connection.user_id == u.id, Connection.provider == "google")).all():
        db.delete(c)
    db.commit()
    return {"ok": True}


def _next_workdays(tz: str, n: int, start_offset: int = 2):
    z, d, out = ZoneInfo(tz), datetime.now(ZoneInfo(tz)).date() + timedelta(days=start_offset), []
    while len(out) < n:
        if d.weekday() < 5: out.append(d)
        d += timedelta(days=1)
    return out


@router.post("/demo-seed")
def demo_seed(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Creates clearly-labelled DEMO data in the mock provider. Only available in MOCK_MODE."""
    if not settings.mock_mode:
        raise HTTPException(400, "Demo data is disabled (MOCK_MODE=false)")
    if db.scalars(select(MockMail).where(MockMail.user_id == u.id, MockMail.is_demo == True)).first():  # noqa: E712
        return {"seeded": False, "detail": "Demo data already exists"}
    z = ZoneInfo(u.timezone)
    d1, d2, d3, d4 = _next_workdays(u.timezone, 4)
    at = lambda d, h, m=0: datetime(d.year, d.month, d.day, h, m, tzinfo=z)
    fmt = lambda dt: dt.strftime("%a, %d %b %Y at %I:%M %p")
    def evt(title, s, e, att=()):
        db.add(MockEvent(org_id=u.org_id, user_id=u.id, title=f"[DEMO] {title}", start=iso(s), end=iso(e), attendees=list(att), is_demo=True))
    evt("Team standup", at(d1, 10), at(d1, 11)); evt("Design review", at(d3, 14), at(d3, 15))
    evt("Catch-up with Sam", at(d4, 11), at(d4, 11, 30), ["sam@partner.example"])
    now = datetime.now(timezone.utc)
    mails = [
        ("Priya Nair <priya@talentbridge.example>", "Interview scheduling — Backend Engineer",
         f"Hi,\n\nI'd like to schedule a 45 minute interview. Would {fmt(at(d1, 10))} or {fmt(at(d2, 15))} work for you?\n\nThanks,\nPriya"),
        ("Arjun Mehta <arjun@clientco.example>", "Quick sync next week?", "Hello! Could we set up a 30 minute call next week to go over the roadmap? Let me know your availability.\n\nArjun"),
        ("Sam Lee <sam@partner.example>", "Need to cancel our catch-up", "Hi, I'm so sorry but I have to cancel our catch-up meeting this week. Let's talk later.\n\nSam"),
        ("Weekly Digest <no-reply@news.example>", "Your weekly newsletter", "Top stories this week... Click unsubscribe to stop receiving this newsletter."),
    ]
    for i, (sender, subj, body) in enumerate(mails):
        db.add(MockMail(org_id=u.org_id, user_id=u.id, direction="inbound", thread_id=f"demo-thread-{u.id[:6]}-{i}", sender=sender,
                        recipients=u.email, subject=f"[DEMO] {subj}", body=body, received_at=iso(now - timedelta(minutes=i * 7)), is_demo=True))
    db.commit()
    return {"seeded": True, "emails": len(mails), "events": 3}
