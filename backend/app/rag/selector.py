"""Optional hosted context selector.

The local 2B reads a clause well but does not reliably choose the governing
clause among five retrieved candidates. When enabled, this selector asks a
strong hosted model for the single best excerpt index; the reader then sees
only that excerpt. Disabled unless CONTEXT_SELECTOR=deepseek and a key are set.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger("orgstandardsbot")


class ContextSelector:
    def __init__(self, api_key: str, model: str = "deepseek-flash", base_url: str = "https://api.deepseek.com"):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")

    @classmethod
    def from_env(cls) -> Optional["ContextSelector"]:
        if os.getenv("CONTEXT_SELECTOR", "").lower() != "deepseek":
            return None
        key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not key:
            logger.warning("CONTEXT_SELECTOR=deepseek but DEEPSEEK_API_KEY is unset; selector disabled")
            return None
        return cls(key, os.getenv("DEEPSEEK_SELECTOR_MODEL", "deepseek-flash"))

    async def choose(self, question: str, docs: List[Dict[str, Any]]) -> Optional[int]:
        if len(docs) < 2:
            return 1 if docs else None
        parts = []
        for i, d in enumerate(docs, 1):
            m = d.get("metadata") or {}
            parts.append(f"[{i}] source={m.get('source')} page={m.get('page_number')} clauses={m.get('clause_numbers')}\n{d.get('content','')[:1400]}")
        prompt = (
            "Select the single standards excerpt that most directly governs the user's question. "
            "Do not answer the question. Prefer the clause for the exact activity over a related or "
            "cross-referenced clause.\n\n"
            f"Question: {question}\n\nExcerpts:\n" + "\n".join(parts) +
            "\n\nReturn JSON only: {\"index\": <1-based excerpt number>}."
        )
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": 1600,
        }
        try:
            async with httpx.AsyncClient(timeout=25) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"].get("content") or ""
            m = re.search(r"\{.*\}", text, re.S)
            if not m:
                return None
            idx = int(json.loads(m.group(0)).get("index", 0))
            return idx if 1 <= idx <= len(docs) else None
        except Exception as exc:
            logger.warning("context selector failed: %s", type(exc).__name__)
            return None
