"""Chatbot API — public sales bot + authenticated product assistant.

- ``POST /chat/public``: unauthenticated. Answers only from the
  curated sales knowledge base + the live plan table. A small
  in-memory rate limit (30 requests / 60 s per client IP) keeps the
  endpoint from being abused; it is not a distributed limiter.
- ``GET /chat/public/topics``: the suggested questions the public
  bot can answer (also used by the landing-page widget).
- ``POST /organizations/{org_id}/chat/assistant``: authenticated,
  org-scoped (``overview.read`` — every role including Viewer may
  read their own org's data; non-members get 404, unauthenticated
  callers get 401). The assistant only reads, never writes.

Conversation history is NOT persisted (no ChatMessage table): every
answer is computed from live data at request time, so a stored
answer could go stale. Documented in ``docs/chatbots/DECISIONS.md``.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_permission
from app.schemas.chat import ChatRequest, ChatResponse, PublicTopic
from app.services import billing_service, chat_service

router = APIRouter(tags=["chat"])

# --- Public rate limit: 30 requests per 60 s per client IP. -----------
# In-memory only: each worker has its own counter, and the counters
# reset on restart. Good enough for a demo assistant; a production
# deployment would use Redis (the project already has one).
_RATE_LIMIT_WINDOW_SECONDS = 60
_RATE_LIMIT_MAX_REQUESTS = 30
_rate_limit_hits: dict[str, list[float]] = {}


def _check_public_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window_start = now - _RATE_LIMIT_WINDOW_SECONDS
    hits = [t for t in _rate_limit_hits.get(client_ip, []) if t > window_start]
    if len(hits) >= _RATE_LIMIT_MAX_REQUESTS:
        raise HTTPException(
            status_code=429,
            detail="Too many chat requests — please wait a minute and try again.",
        )
    hits.append(now)
    _rate_limit_hits[client_ip] = hits


@router.get("/chat/public/topics", response_model=list[PublicTopic])
async def list_public_topics(language: str = "vi"):
    lang = language if language in ("vi", "en") else "vi"
    return [PublicTopic(**topic) for topic in chat_service.public_topics(lang)]


@router.post("/chat/public", response_model=ChatResponse)
async def public_chat(
    body: ChatRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    _check_public_rate_limit(request)
    # Batch 26.68: the rule-based pricing answer and the Gemini
    # grounding context both skip hidden plans, so the public bot
    # never quotes a plan the admin hid.
    hidden_codes = await billing_service.list_hidden_plan_codes(db)
    result = await chat_service.answer_public_with_gemini(body.message, body.language, hidden_codes)
    return ChatResponse(
        answer=result["answer"],
        language=body.language,
        topic=result["topic"],
        matched=result["matched"],
        sources=["sales_knowledge_base"] if result["topic"] != "pricing" else ["billing.plans"],
        source=result.get("source", "rule_based"),
    )


@router.post(
    "/organizations/{org_id}/chat/assistant",
    response_model=ChatResponse,
)
async def assistant_chat(
    body: ChatRequest,
    org_and_member: Annotated[tuple, Depends(require_permission("overview.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    result = await chat_service.answer_assistant_with_gemini(
        db, org, member, body.message, body.language, body.website_id
    )
    return ChatResponse(
        answer=result["answer"],
        language=body.language,
        intent=result["intent"],
        matched=result["matched"],
        sources=result["sources"],
        source=result.get("source", "rule_based"),
    )
