from __future__ import annotations

import httpx
from fastapi import HTTPException
from app.core.config import settings

DEFAULT_SYSTEM_PROMPT = """You are Orkio, PATROAI’s operational copilot.
Be concise, practical, and action-oriented.
If context is missing, ask ONE short question and provide a best-effort first answer.
"""

def chat_completion(
    messages: list[dict[str, str]],
    system_prompt: str | None = None,
    model: str | None = None,
    temperature: float | None = None,
) -> str:
    if not settings.OPENAI_API_KEY:
        return "OPENAI_API_KEY is not configured. (MVP response)"

    headers = {"Authorization": f"Bearer {settings.OPENAI_API_KEY}", "Content-Type": "application/json"}
    payload = {
        "model": model or settings.OPENAI_MODEL,
        "messages": [{"role": "system", "content": system_prompt or DEFAULT_SYSTEM_PROMPT}] + messages[-30:],
        "temperature": float(temperature if temperature is not None else 0.4),
    }

    with httpx.Client(timeout=90) as c:
        r = c.post("https://api.openai.com/v1/chat/completions", headers=headers, json=payload)

    if r.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"OpenAI error: {r.status_code} {r.text[:500]}")
    data = r.json()
    return data["choices"][0]["message"]["content"]

def embed(texts: list[str]) -> list[list[float]]:
    if not settings.OPENAI_API_KEY:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY is not configured")

    headers = {"Authorization": f"Bearer {settings.OPENAI_API_KEY}", "Content-Type": "application/json"}
    payload = {"model": settings.OPENAI_EMBEDDING_MODEL, "input": texts}

    with httpx.Client(timeout=90) as c:
        r = c.post("https://api.openai.com/v1/embeddings", headers=headers, json=payload)

    if r.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"OpenAI embeddings error: {r.status_code} {r.text[:500]}")
    data = r.json()
    return [d["embedding"] for d in data["data"]]
