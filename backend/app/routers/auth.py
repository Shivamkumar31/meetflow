from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from zoneinfo import ZoneInfo

from ..db import get_db
from ..deps import current_user, require_role
from ..models import Organization, User
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    org_name: str = Field(min_length=2, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    email: str
    password: str = Field(min_length=8, max_length=200)
    timezone: str = "UTC"


class LoginIn(BaseModel):
    email: str
    password: str


class NewUserIn(BaseModel):
    name: str
    email: str
    password: str = Field(min_length=8)
    role: str = "member"
    timezone: str = "UTC"


def user_out(u: User) -> dict:
    return {"id": u.id, "org_id": u.org_id, "email": u.email, "name": u.name, "role": u.role, "timezone": u.timezone}


def _email(e: str) -> str:
    try:
        return validate_email(e, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise HTTPException(422, "Invalid email address")


def _tz(tz: str) -> str:
    try:
        ZoneInfo(tz)
        return tz
    except Exception:
        raise HTTPException(422, f"Unknown timezone {tz}")


@router.post("/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    email = _email(body.email)
    if db.scalars(select(User).where(User.email == email)).first():
        raise HTTPException(409, "Email already registered")
    org = Organization(name=body.org_name)
    db.add(org); db.flush()
    u = User(org_id=org.id, email=email, name=body.name, password_hash=hash_password(body.password), role="admin", timezone=_tz(body.timezone))
    db.add(u); db.commit()
    return {"token": create_token(u.id), "user": user_out(u)}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalars(select(User).where(User.email == body.email.lower())).first()
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Invalid credentials")
    return {"token": create_token(u.id), "user": user_out(u)}


@router.get("/me")
def me(u: User = Depends(current_user)):
    return user_out(u)


@router.patch("/me")
def update_me(body: dict, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if "timezone" in body: u.timezone = _tz(body["timezone"])
    if "name" in body and body["name"]: u.name = str(body["name"])[:200]
    db.commit()
    return user_out(u)


@router.get("/org/users")
def org_users(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [user_out(x) for x in db.scalars(select(User).where(User.org_id == u.org_id)).all()]


@router.post("/org/users")
def add_user(body: NewUserIn, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    if body.role not in ("admin", "hr", "member"):
        raise HTTPException(422, "role must be admin, hr or member")
    email = _email(body.email)
    if db.scalars(select(User).where(User.email == email)).first():
        raise HTTPException(409, "Email already registered")
    u = User(org_id=admin.org_id, email=email, name=body.name, password_hash=hash_password(body.password), role=body.role, timezone=_tz(body.timezone))
    db.add(u); db.commit()
    return user_out(u)
