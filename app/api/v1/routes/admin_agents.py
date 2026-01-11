from __future__ import annotations

import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import select, delete

from app.api.v1.routes.deps import auth_guard, require_admin
from app.db.database import get_db
from app.db.models import Agent, Document, AgentDocument

router = APIRouter(prefix="/admin/agents", tags=["admin-agents"])

class AgentIn(BaseModel):
    name: str
    system_prompt: str
    model: str | None = None
    temperature: float | None = None
    rag_enabled: bool | None = True

@router.get("")
def list_admin_agents(payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    require_admin(payload)
    tenant_id = uuid.UUID(payload["tenant_id"])
    rows = db.execute(select(Agent).where(Agent.tenant_id == tenant_id).order_by(Agent.created_at.asc())).scalars().all()
    return [{
        "id": str(a.id),
        "name": a.name,
        "system_prompt": a.system_prompt,
        "model": a.model,
        "temperature": float(a.temperature),
        "rag_enabled": bool(a.rag_enabled),
        "created_at": a.created_at.isoformat(),
        "updated_at": a.updated_at.isoformat(),
    } for a in rows]

@router.post("")
def create_agent(b: AgentIn, payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    require_admin(payload)
    tenant_id = uuid.UUID(payload["tenant_id"])
    user_id = uuid.UUID(payload["sub"])

    a = Agent(
        tenant_id=tenant_id,
        name=b.name.strip(),
        system_prompt=b.system_prompt.strip(),
        model=(b.model or "gpt-4o-mini"),
        temperature=float(b.temperature if b.temperature is not None else 0.4),
        rag_enabled=bool(True if b.rag_enabled is None else b.rag_enabled),
        created_by=user_id,
        updated_at=datetime.utcnow(),
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return {"id": str(a.id)}

@router.put("/{agent_id}")
def update_agent(agent_id: str, b: AgentIn, payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    require_admin(payload)
    tenant_id = uuid.UUID(payload["tenant_id"])
    aid = uuid.UUID(agent_id)

    a = db.execute(select(Agent).where(Agent.id == aid, Agent.tenant_id == tenant_id)).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="Agent not found")

    a.name = b.name.strip()
    a.system_prompt = b.system_prompt.strip()
    if b.model is not None:
        a.model = b.model
    if b.temperature is not None:
        a.temperature = float(b.temperature)
    if b.rag_enabled is not None:
        a.rag_enabled = bool(b.rag_enabled)
    a.updated_at = datetime.utcnow()

    db.commit()
    return {"ok": True}

@router.delete("/{agent_id}")
def delete_agent(agent_id: str, payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    require_admin(payload)
    tenant_id = uuid.UUID(payload["tenant_id"])
    aid = uuid.UUID(agent_id)

    # delete links
    db.execute(delete(AgentDocument).where(AgentDocument.tenant_id == tenant_id, AgentDocument.agent_id == aid))
    # delete agent
    a = db.execute(select(Agent).where(Agent.id == aid, Agent.tenant_id == tenant_id)).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="Agent not found")
    db.delete(a)
    db.commit()
    return {"ok": True}

@router.get("/{agent_id}/documents")
def list_agent_documents(agent_id: str, payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    require_admin(payload)
    tenant_id = uuid.UUID(payload["tenant_id"])
    aid = uuid.UUID(agent_id)

    links = db.execute(select(AgentDocument).where(AgentDocument.tenant_id == tenant_id, AgentDocument.agent_id == aid)).scalars().all()
    doc_ids = {l.document_id for l in links}

    docs = db.execute(select(Document).where(Document.tenant_id == tenant_id).order_by(Document.created_at.desc())).scalars().all()
    return [{
        "id": str(d.id),
        "filename": d.filename,
        "status": d.status,
        "created_at": d.created_at.isoformat(),
        "linked": (d.id in doc_ids),
    } for d in docs]

class LinkIn(BaseModel):
    document_ids: list[str]

@router.post("/{agent_id}/documents")
def link_documents(agent_id: str, b: LinkIn, payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    require_admin(payload)
    tenant_id = uuid.UUID(payload["tenant_id"])
    aid = uuid.UUID(agent_id)

    # ensure agent exists
    a = db.execute(select(Agent).where(Agent.id == aid, Agent.tenant_id == tenant_id)).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="Agent not found")

    added = 0
    for did_s in b.document_ids:
        try:
            did = uuid.UUID(did_s)
        except Exception:
            continue
        exists = db.execute(select(AgentDocument).where(
            AgentDocument.tenant_id == tenant_id,
            AgentDocument.agent_id == aid,
            AgentDocument.document_id == did,
        )).scalar_one_or_none()
        if exists:
            continue
        db.add(AgentDocument(tenant_id=tenant_id, agent_id=aid, document_id=did))
        added += 1
    db.commit()
    return {"ok": True, "added": added}

@router.delete("/{agent_id}/documents/{document_id}")
def unlink_document(agent_id: str, document_id: str, payload: dict = Depends(auth_guard), db: Session = Depends(get_db)):
    require_admin(payload)
    tenant_id = uuid.UUID(payload["tenant_id"])
    aid = uuid.UUID(agent_id)
    did = uuid.UUID(document_id)
    db.execute(delete(AgentDocument).where(
        AgentDocument.tenant_id == tenant_id,
        AgentDocument.agent_id == aid,
        AgentDocument.document_id == did,
    ))
    db.commit()
    return {"ok": True}
