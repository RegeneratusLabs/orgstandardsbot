import json
import logging
import time
import uuid
from urllib.parse import urlparse
from typing import AsyncGenerator, Dict, Optional
import httpx
from app.config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    DEFAULT_TEMPERATURE,
    DEFAULT_MAX_TOKENS,
    THINKING_ENABLED,
    THINKING_PARAM_MODE,
    LLM_PROVIDER,
    LLM_LOCAL,
    LLM_REASONING_EFFORT,
    LLM_REASONING_CLEAN_STREAK,
)

logger = logging.getLogger("orgstandardsbot.llm")


def _infer_provider(base_url: str) -> str:
    """Guess the provider name from the base URL for display purposes."""
    host = urlparse(base_url).hostname or ""
    if "openai.com" in host:
        return "openai"
    if "deepseek.com" in host:
        return "deepseek"
    if "opencode.ai" in host:
        return "opencode"
    if "groq.com" in host:
        return "groq"
    if "localhost" in host or "127.0.0.1" in host:
        return "local"
    if "together" in host:
        return "together"
    if "anthropic" in host:
        return "anthropic"
    return "openai-compatible"


class LLMClient:
    """Generic OpenAI-compatible LLM client — works with DeepSeek, OpenAI, Groq, local models, etc."""

    def __init__(self):
        self.api_key = LLM_API_KEY
        self.base_url = LLM_BASE_URL.rstrip("/")
        self.model = LLM_MODEL
        # Explicit override wins. Hostname inference only knows localhost/
        # 127.0.0.1, so a LAN-hosted Ollama needs LLM_PROVIDER=local.
        self.provider = LLM_PROVIDER or _infer_provider(self.base_url)
        self.session_id = str(uuid.uuid4())
        self.client = httpx.AsyncClient(timeout=180.0)
        self._reasoning_clean_streak = 0
        self._budget_latched = False

    @property
    def _is_local(self) -> bool:
        return LLM_LOCAL or self.provider in ("local", "ollama")

    def _get_headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        # OpenCode Go routes chat completions per calling session and rejects
        # requests without this header (400 MissingSessionID). One stable id per
        # client keeps its requests on a single route.
        if self.provider == "opencode":
            headers["x-opencode-session"] = self.session_id
        return headers

    def _get_thinking_param(self) -> dict:
        """Return the thinking mode parameter for the request body.

        The `thinking` field is DeepSeek/OpenCode-specific — OpenAI, Groq,
        and Ollama reject unknown top-level params. Gated by THINKING_PARAM_MODE:
        auto (default) sends it only for DeepSeek-family providers.
        """
        if THINKING_PARAM_MODE == "off":
            return {}
        if THINKING_PARAM_MODE == "auto" and self.provider not in ("deepseek", "opencode"):
            return {}
        mode = "enabled" if THINKING_ENABLED else "disabled"
        return {"thinking": {"type": mode}}

    def _get_reasoning_param(self) -> dict:
        """Return Ollama's OpenAI-endpoint thinking control for local models.

        On Ollama 0.40.16 a top-level `think: false` is ignored by
        /v1/chat/completions; `reasoning_effort: "none"` is honoured. Only send
        this for local providers — hosted providers have their own `thinking`
        field and reject unknown top-level parameters.
        """
        if not self._is_local:
            return {}
        mode = (LLM_REASONING_EFFORT or "").lower()
        if mode in {"none", "off", "disabled"}:
            return {"reasoning_effort": "none"}
        if mode in {"low", "medium", "high"}:
            return {"reasoning_effort": mode}
        return {}

    def _effective_max_tokens(self, requested: int) -> int:
        """Latch the small output budget only after reasoning stays off.

        Start at the normal budget: a 512 cap while thinking is still on would
        truncate an answer mid-sentence, and the presence-only verifier would
        pass it. After N consecutive zero-reasoning responses, the caller's
        smaller budget is safe.
        """
        if not self._is_local:
            return requested
        if getattr(self, "_reasoning_clean_streak", 0) < LLM_REASONING_CLEAN_STREAK:
            return max(requested, DEFAULT_MAX_TOKENS)
        return requested

    def _observe_reasoning(self, reasoning: str) -> None:
        """Update the latch from one completed response."""
        if not self._is_local:
            return
        if reasoning and reasoning.strip():
            if getattr(self, "_budget_latched", False):
                logger.warning(
                    "local model produced reasoning again; reverting max_tokens to %d",
                    DEFAULT_MAX_TOKENS,
                )
            self._reasoning_clean_streak = 0
            self._budget_latched = False
            return
        self._reasoning_clean_streak = getattr(self, "_reasoning_clean_streak", 0) + 1
        if (not getattr(self, "_budget_latched", False)
                and self._reasoning_clean_streak >= LLM_REASONING_CLEAN_STREAK):
            self._budget_latched = True
            logger.info(
                "local model has %d clean reasoning-free responses; small output budget enabled",
                self._reasoning_clean_streak,
            )

    async def generate(
        self,
        prompt: str,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        history: Optional[list] = None,
    ) -> Dict[str, str]:
        """Generate a response from the LLM. Returns {'content': ..., 'reasoning': ...}.

        ``history`` is an optional list of prior {role: 'user'|'assistant', content} turns,
        sent as preceding messages so follow-ups resolve against earlier context.
        """
        messages = [{"role": "user", "content": prompt}]
        if history:
            messages = [{"role": m["role"], "content": m["content"]} for m in history] + messages
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": self._effective_max_tokens(max_tokens),
            **self._get_thinking_param(),
            **self._get_reasoning_param(),
        }
        started = time.perf_counter()

        try:
            response = await self.client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=self._get_headers(),
            )
            response.raise_for_status()
            data = response.json()
            choice = data["choices"][0]
            msg = choice["message"]
            finish_reason = choice.get("finish_reason")
            # DeepSeek exposes thinking as `reasoning_content`; Ollama uses
            # `reasoning`. Accept either so local stacks keep the UI's
            # reasoning display working.
            reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
            content = msg.get("content", "") or ""
            self._observe_reasoning(reasoning)
            if finish_reason == "length":
                logger.warning(
                    "local response hit max_tokens=%d (finish_reason=length); possible truncation",
                    payload["max_tokens"],
                )
            logger.info(
                "llm.generate provider=%s model=%s prompt_chars=%d max_tokens=%d "
                "content_chars=%d reasoning_chars=%d finish_reason=%s elapsed_ms=%.0f budget_latched=%s",
                self.provider, self.model, len(prompt), payload["max_tokens"],
                len(content), len(reasoning), finish_reason,
                (time.perf_counter() - started) * 1000,
                getattr(self, "_budget_latched", False),
            )
            return {
                "content": content,
                "reasoning": reasoning,
            }
        except httpx.HTTPError as e:
            raise RuntimeError(f"LLM API error ({self.provider}): {str(e)}")

    async def generate_stream(
        self,
        prompt: str,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        history: Optional[list] = None,
    ) -> AsyncGenerator[Dict[str, str], None]:
        """Stream a response from the LLM. Yields {'type': 'reasoning'|'content', 'chunk': str}."""
        messages = [{"role": "user", "content": prompt}]
        if history:
            messages = [{"role": m["role"], "content": m["content"]} for m in history] + messages
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": self._effective_max_tokens(max_tokens),
            "stream": True,
            **self._get_thinking_param(),
            **self._get_reasoning_param(),
        }
        reasoning_chars = 0
        content_chars = 0
        finish_reason = None
        started = time.perf_counter()

        async with self.client.stream(
            "POST",
            f"{self.base_url}/chat/completions",
            json=payload,
            headers=self._get_headers(),
        ) as response:
            response.raise_for_status()

            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                if line.startswith("data: "):
                    raw = line[6:]
                    if raw == "[DONE]":
                        break
                    try:
                        chunk = json.loads(raw)
                        choice = chunk["choices"][0]
                        delta = choice["delta"]
                        finish_reason = choice.get("finish_reason") or finish_reason
                        # Reasoning content (DeepSeek `reasoning_content`,
                        # Ollama `reasoning`)
                        rc = delta.get("reasoning_content") or delta.get("reasoning")
                        if rc:
                            reasoning_chars += len(rc)
                            yield {"type": "reasoning", "chunk": rc}
                        # Visible content
                        c = delta.get("content")
                        if c:
                            content_chars += len(c)
                            yield {"type": "content", "chunk": c}
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue
        self._observe_reasoning("x" if reasoning_chars else "")
        if finish_reason == "length":
            logger.warning(
                "local stream hit max_tokens=%d (finish_reason=length); possible truncation",
                payload["max_tokens"],
            )
        logger.info(
            "llm.generate_stream provider=%s model=%s prompt_chars=%d max_tokens=%d "
            "content_chars=%d reasoning_chars=%d finish_reason=%s elapsed_ms=%.0f budget_latched=%s",
            self.provider, self.model, len(prompt), payload["max_tokens"],
            content_chars, reasoning_chars, finish_reason,
            (time.perf_counter() - started) * 1000,
            getattr(self, "_budget_latched", False),
        )

    async def check_health(self) -> bool:
        """Check if the LLM API is reachable and the key is valid."""
        # Local providers (Ollama, LM Studio) need no API key.
        if not self.api_key and not self._is_local:
            return False
        try:
            response = await self.client.get(
                f"{self.base_url}/models",
                headers=self._get_headers(),
                timeout=10.0,
            )
            return response.status_code == 200
        except Exception:
            return False
