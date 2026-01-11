from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.api.v1.routes.deps import auth_guard
from app.db.database import get_db
from app.db.models import Agent

router = APIRouter(prefix="/agents", tags=["agents"])

@router.get("")
def list_agents(payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    tenant_id = uuid.UUID(payload["tenant_id"])
    rows = db.execute(select(Agent).where(Agent.tenant_id == tenant_id).order_by(Agent.created_at.asc())).scalars().all()
    return [{
        "id": str(a.id),
        "name": a.name,
        "model": a.model,
        "temperature": float(a.temperature),
        "rag_enabled": bool(a.rag_enabled),
    } for a in rows]
