from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import select, desc

from app.api.v1.routes.deps import auth_guard
from app.core.config import settings
from app.db.database import get_db
from app.db.models import Message, Thread, Chunk, Document, Agent, AgentDocument
from app.services.openai_service import chat_completion, embed
from app.services.rag import cosine

router = APIRouter(prefix="/messages", tags=["messages"])

class MessageIn(BaseModel):
    thread_id: str
    message: str

def _retrieve(db: Session, tenant_id: uuid.UUID, query: str, allowed_document_ids: set[uuid.UUID] | None):
    q_emb = embed([query])[0]
    stmt = (
        select(Chunk, Document)
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.tenant_id == tenant_id, Document.status == "processed")
        .order_by(desc(Chunk.created_at))
        .limit(settings.RAG_MAX_CANDIDATES)
    )
    if allowed_document_ids is not None and len(allowed_document_ids) > 0:
        stmt = stmt.where(Document.id.in_(allowed_document_ids))

    rows = db.execute(stmt).all()

    scored = []
    for (chunk, doc) in rows:
        emb = chunk.embedding
        if not isinstance(emb, list):
            continue
        score = cosine(q_emb, emb)
        scored.append((score, chunk, doc))

    scored.sort(key=lambda x: x[0], reverse=True)
    hits = scored[: settings.RAG_TOP_K]

    citations = []
    context_parts = []
    for i, (score, chunk, doc) in enumerate(hits):
        citations.append({
            "document_id": str(doc.id),
            "filename": doc.filename,
            "chunk_id": str(chunk.id),
            "snippet": (chunk.text[:280] + ("…" if len(chunk.text) > 280 else "")),
            "score": float(score),
        })
        context_parts.append(f"[{i+1}] {chunk.text}")

    return citations, "\n\n".join(context_parts)

@router.post("")
def send_message(
    b: MessageIn,
    payload: dict = Depends(auth_guard),
    db: Session = Depends(get_db),
    x_orkio_rag: str | None = Header(None, alias="X-Orkio-RAG"),
):
    tenant_id = uuid.UUID(payload["tenant_id"])
    user_id = uuid.UUID(payload["sub"])

    if not b.message or not b.message.strip():
        raise HTTPException(status_code=400, detail="Empty message")

    tid = uuid.UUID(b.thread_id)
    t = db.execute(select(Thread).where(Thread.id == tid, Thread.tenant_id == tenant_id)).scalar_one_or_none()
    if not t:
        raise HTTPException(status_code=404, detail="Thread not found")

    # persist user message
    db.add(Message(tenant_id=tenant_id, thread_id=tid, role="user", content=b.message.strip()))
    db.commit()

    # history
    hist = db.execute(
        select(Message)
        .where(Message.thread_id == tid, Message.tenant_id == tenant_id)
        .order_by(Message.created_at.asc())
        .limit(30)
    ).scalars().all()
    msgs = [{"role": m.role, "content": m.content} for m in hist]

    # agent settings
    agent = None
    if t.agent_id:
        agent = db.execute(select(Agent).where(Agent.id == t.agent_id, Agent.tenant_id == tenant_id)).scalar_one_or_none()

    system_prompt = agent.system_prompt if agent else None
    model = agent.model if agent else None
    temperature = float(agent.temperature) if agent else None
    rag_enabled = bool(agent.rag_enabled) if agent else True

    # RAG
    citations = []
    context = ""
    rag_requested = (x_orkio_rag or "").strip().lower() in ("1", "true", "yes", "on")
    if rag_requested and rag_enabled:
        allowed_doc_ids = None
        if agent:
            links = db.execute(select(AgentDocument).where(AgentDocument.tenant_id == tenant_id, AgentDocument.agent_id == agent.id)).scalars().all()
            if links:
                allowed_doc_ids = {l.document_id for l in links}
        citations, context = _retrieve(db, tenant_id, b.message.strip(), allowed_doc_ids)

    if context:
        msgs = [
            {"role": "system", "content": "Use the provided context when helpful. If not relevant, ignore it."},
            {"role": "system", "content": "CONTEXT:\n" + context},
        ] + msgs

    answer = chat_completion(msgs, system_prompt=system_prompt, model=model, temperature=temperature)

    db.add(Message(tenant_id=tenant_id, thread_id=tid, role="assistant", content=answer))
    db.commit()

    return {"assistant": answer, "citations": citations}
