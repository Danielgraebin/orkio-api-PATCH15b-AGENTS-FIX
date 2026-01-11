from __future__ import annotations

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, EmailStr, SecretStr
from sqlalchemy.orm import Session
from sqlalchemy import select
from datetime import datetime, timedelta
import jwt

from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.db.database import get_db
from app.db.models import Tenant, User

router = APIRouter(prefix="/auth", tags=["auth"])

class LoginIn(BaseModel):
    email: EmailStr
    password: SecretStr

class UserOut(BaseModel):
    id: str
    tenant_id: str
    email: str
    role: str

class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut

def _get_or_create_default_tenant(db: Session) -> Tenant:
    slug = "default"
    t = db.execute(select(Tenant).where(Tenant.slug == slug)).scalar_one_or_none()
    if t:
        return t
    t = Tenant(name="Default Tenant", slug=slug)
    db.add(t)
    db.commit()
    db.refresh(t)
    return t

@router.post("/login", response_model=TokenOut)
def login(b: LoginIn, db: Session = Depends(get_db)):
    tenant = _get_or_create_default_tenant(db)

    u = db.execute(select(User).where(User.tenant_id == tenant.id, User.email == b.email)).scalar_one_or_none()
    pw = b.password.get_secret_value()

    if not u:
        # First user becomes admin
        is_first = db.execute(select(User).where(User.tenant_id == tenant.id)).first() is None
        role = "admin" if is_first else "user"
        u = User(tenant_id=tenant.id, email=b.email, role=role, password_hash=hash_password(pw))
        db.add(u)
        db.commit()
        db.refresh(u)
    else:
        # If password_hash missing, set it on first login.
        if not u.password_hash:
            u.password_hash = hash_password(pw)
            db.commit()
        else:
            if not verify_password(pw, u.password_hash):
                raise HTTPException(status_code=401, detail="Invalid credentials")

    now = datetime.utcnow()
    exp = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(u.id),
        "tenant_id": str(u.tenant_id),
        "role": u.role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": str(u.id), "tenant_id": str(u.tenant_id), "email": u.email, "role": u.role},
    }
