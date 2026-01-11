from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import select, desc

from app.api.v1.routes.deps import auth_guard
from app.db.database import get_db
from app.db.models import Thread, Agent

router = APIRouter(prefix="/threads", tags=["threads"])

class ThreadIn(BaseModel):
    title: str | None = None
    agent_id: str | None = None

class ThreadOut(BaseModel):
    id: str
    title: str
    agent_id: str | None = None
    created_at: str

@router.post("", response_model=ThreadOut)
def create_thread(b: ThreadIn, payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    tenant_id = uuid.UUID(payload["tenant_id"])
    user_id = uuid.UUID(payload["sub"])

    agent_uuid = None
    if b.agent_id:
        try:
            agent_uuid = uuid.UUID(b.agent_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid agent_id")
        a = db.execute(select(Agent).where(Agent.id == agent_uuid, Agent.tenant_id == tenant_id)).scalar_one_or_none()
        if not a:
            raise HTTPException(status_code=404, detail="Agent not found")

    t = Thread(
        tenant_id=tenant_id,
        user_id=user_id,
        agent_id=agent_uuid,
        title=(b.title or "New thread").strip()[:300],
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return {"id": str(t.id), "title": t.title, "agent_id": (str(t.agent_id) if t.agent_id else None), "created_at": t.created_at.isoformat()}

@router.get("", response_model=list[ThreadOut])
def list_threads(payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    tenant_id = uuid.UUID(payload["tenant_id"])
    user_id = uuid.UUID(payload["sub"])
    q = (
        select(Thread)
        .where(Thread.tenant_id == tenant_id, Thread.user_id == user_id)
        .order_by(desc(Thread.created_at))
    )
    rows = db.execute(q).scalars().all()
    return [{"id": str(r.id), "title": r.title, "agent_id": (str(r.agent_id) if r.agent_id else None), "created_at": r.created_at.isoformat()} for r in rows]
