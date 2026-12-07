"""Chat schemas — public sales bot and authenticated product assistant."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    language: str = Field(default="vi", pattern="^(vi|en)$")
    # Assistant only: scope website-dependent answers (funnel,
    # process mining) to one website. When omitted, the org's first
    # website is used and named in the answer.
    website_id: uuid.UUID | None = None


class ChatResponse(BaseModel):
    answer: str
    language: str
    # Public bot: KB topic ("pricing", "modules", ...). Assistant:
    # None (the intent field carries it instead).
    topic: str | None = None
    intent: str | None = None
    matched: bool
    sources: list[str] = []
    # Which engine produced the answer: "gemini" or "rule_based".
    source: str = "rule_based"


class PublicTopic(BaseModel):
    id: str
    topic: str
    sample_question: str
