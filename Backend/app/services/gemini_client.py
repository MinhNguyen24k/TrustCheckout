"""Gemini client — the optional LLM layer for the chatbots.

One function, ``generate_reply``. It is deliberately thin:

- No API key configured (``GEMINI_API_KEY`` blank) → returns
  ``None`` immediately, without any network call, so the chatbots
  keep working rule-based-only.
- On any failure (timeout, 429, 4xx/5xx, unparsable response) →
  logs a warning and returns ``None``; the caller falls back
  silently to the rule-based answer.

The API key is read from settings (environment at runtime) and is
NEVER logged — neither the key itself nor the full prompt. Only the
failure type is logged.
"""

from __future__ import annotations

import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


async def generate_reply(
    *, system_prompt: str, context: str, message: str, lang: str, max_output_tokens: int = 800
) -> str | None:
    """Ask Gemini to answer ``message`` using only ``context``.

    Returns the reply text, or ``None`` when Gemini is not
    configured or the call failed / produced no usable text.

    ``max_output_tokens`` is 800 for the chatbots; the unified
    report narrative (batch 26.12) asks for more, since one JSON
    narrative is longer than a short chat answer.
    """
    settings = get_settings()
    if not settings.gemini_api_key:
        return None

    lang_label = "Tiếng Việt" if lang == "vi" else "English"
    prompt = (
        f"{system_prompt}\n\n"
        f"Ngôn ngữ trả lời / Reply language: {lang_label}\n\n"
        f"Ngữ cảnh — chỉ dùng thông tin dưới đây, không bịa thêm:\n{context}\n\n"
        f"Câu hỏi của người dùng:\n{message}"
    )
    try:
        async with httpx.AsyncClient(timeout=settings.gemini_timeout_seconds) as client:
            response = await client.post(
                _GEMINI_ENDPOINT.format(model=settings.gemini_model),
                headers={"x-goog-api-key": settings.gemini_api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "temperature": 0.2,
                        "maxOutputTokens": max_output_tokens,
                    },
                },
            )
            response.raise_for_status()
            data = response.json()
    except Exception as exc:  # httpx timeout / 429 / 4xx / 5xx / bad JSON
        logger.warning("Gemini generate_reply failed: %s", type(exc).__name__)
        return None

    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts).strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        logger.warning("Gemini generate_reply: unparsable response")
        return None
    return text or None
