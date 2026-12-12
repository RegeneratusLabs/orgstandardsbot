"""Optional semantic citation verifier.

The deterministic gate proves that a clause/quantity exists in the raw text. It
cannot prove that the cited clause answers the question. This verifier adds that
check when SEMANTIC_VERIFY=deepseek; it is deliberately off by default.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import List, Optional

import httpx

logger = logging.getLogger("orgstandardsbot")


class SemanticVerifier:
    def __init__(self, api_key: str, model: str = "deepseek-flash", base_url: str = "https://api.deepseek.com"):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")

    @classmethod
    def from_env(cls) -> Optional["SemanticVerifier"]:
        if os.getenv("SEMANTIC_VERIFY", "").lower() != "deepseek":
            return None
        key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not key:
            logger.warning("SEMANTIC_VERIFY=deepseek but DEEPSEEK_API_KEY is unset; verifier disabled")
            return None
        return cls(key, os.getenv("DEEPSEEK_VERIFIER_MODEL", "deepseek-flash"))

    async def supports(self, question: str, answer: str, chunks: List[str]) -> bool:
        excerpt = "\n\n".join(chunks)[:5000]
        prompt = (
            "You are a citation verifier. Does the excerpt directly answer the user's question, "
            "and does the candidate answer stay within it?\n\n"
            f"Question: {question}\nCandidate answer: {answer}\nExcerpt:\n{excerpt}\n\n"
            'Return JSON only: {"supported": true|false, "reason":"one sentence"}. '
            "supported=false if the answer cites a clause not in the excerpt, contradicts it, "
            "omits the governing rule, or the excerpt is off-topic."
        )
        try:
            async with httpx.AsyncClient(timeout=25) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json={"model": self.model, "messages": [{"role": "user", "content": prompt}],
                          "temperature": 0, "max_tokens": 1000},
                )
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"].get("content") or ""
            m = re.search(r"\{.*\}", text, re.S)
            if not m:
                return False
            return bool(json.loads(m.group(0)).get("supported"))
        except Exception as exc:
            logger.warning("semantic verifier failed: %s", type(exc).__name__)
            return False
