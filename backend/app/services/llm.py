"""Groq (OpenAI-compatible) JSON chat. Returns None when no key/failure so callers use deterministic fallbacks."""
import json
import logging
import time

import httpx

from ..config import settings

log = logging.getLogger("meetflow.llm")
URL = "https://api.groq.com/openai/v1/chat/completions"


def available() -> bool:
    return bool(settings.groq_api_key)


def chat_json(system: str, user: str, temperature: float = 0.1) -> dict | None:
    if not settings.groq_api_key:
        return None
    body = {
        "model": settings.groq_model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    for attempt in range(3):
        try:
            r = httpx.post(URL, json=body, headers={"Authorization": f"Bearer {settings.groq_api_key}"}, timeout=30)
            if r.status_code in (429, 500, 502, 503):
                time.sleep(settings.retry_base_delay * 2**attempt)
                continue
            r.raise_for_status()
            return json.loads(r.json()["choices"][0]["message"]["content"])
        except Exception as e:  # noqa: BLE001
            log.warning("LLM call failed (%s): %s", attempt, e)
            time.sleep(settings.retry_base_delay)
    return None
