import json
import re
import time
from pathlib import Path
from typing import List, Dict, Any, Optional, AsyncGenerator
from app.rag.retriever import VectorStore
from app.llm.llm_client import LLMClient
from app.schemas import SourceDocument
from app.prompts import (
    RAG_PROMPT,
    RAG_RETRY_SUFFIX,
    CONVERSATIONAL_PROMPT,
    AUTHORITY_PROMPT,
    COMPLIANCE_KEYWORDS,
    NOT_COVERED_ANSWER,
)
from app.rag.citations import verify_answer, CitationCheck, is_not_covered
from app.config import (
    DEFAULT_TEMPERATURE,
    DEFAULT_MAX_TOKENS,
    LLM_SMALL_OUTPUT_TOKENS,
    LLM_CONVERSATIONAL_MAX_TOKENS,
    RELEVANCE_THRESHOLD,
    DEFAULT_COUNTRY,
    DATA_DIR,
)
from app.data.manifest import CountryManifest, load_manifest

# ---------------------------------------------------------------------------
# Multi-turn conversation bounds (protect the model's 4096-token context).
# ---------------------------------------------------------------------------
HISTORY_MAX_TURNS = 6
HISTORY_TURN_CHARS = 600

# ---------------------------------------------------------------------------
# Retrieval-only query expansion.
#
# Compliance questions describe the situation ("the neighbour's spray drifted
# in") rather than the clause ("contamination / records / notify the
# certifier"), so dense retrieval ranks adjacent-topic clauses above the one
# that actually governs. Each suffix below is narrow: it only fires for its
# intent, is appended once, and never reaches the reader prompt — the original
# question is what the model is asked to answer.
# ---------------------------------------------------------------------------

# Drift/neighbour questions: buffer-zone clauses plus the contamination-response
# duty (identify the source, keep records, notify the certifier).
_DRIFT_QUERY_RE = re.compile(r"\b(neighbour|neighbor|drift|drifts|overspray|adjacent)\b", re.IGNORECASE)
_DRIFT_RETRIEVAL_SUFFIX = "spray drift contamination records notify certifier"

# Compost/manure application: the clauses sit under "Composts and biological
# amendments" and "manures", and phrase the duty as application records.
_COMPOST_QUERY_RE = re.compile(r"\b(?:compost(?:ed|ing)?|manure)\b", re.IGNORECASE)
_COMPOST_RETRIEVAL_SUFFIX = "composted manure application records"

# Introduced stock: buying steers/ewes/replacement stock from a conventional
# property triggers the quarantine + conversion-period clauses.
_INTRODUCED_STOCK_QUERY_RE = re.compile(
    r"\b(?:buy|buys|buying|bought|purchas(?:e|ed|ing)|introduc(?:e|ed|ing))\b"
    r"[\s\S]{0,80}?\b(?:steers?|ewes?|cattle|sheep|stock|livestock|pigs?|poultry)\b",
    re.IGNORECASE,
)
_INTRODUCED_STOCK_RETRIEVAL_SUFFIX = "introduced stock quarantine conversion period"

# Narrow lexical bridges for input/product/process questions whose everyday
# wording does not match the standards' table language. Each is appended only
# for its intent and never reaches the reader prompt.
_INTENT_EXPANSIONS = [
    (re.compile(r"\bfish\s+emulsion\b", re.I), "fish emulsion fertiliser"),
    (re.compile(r"\burea\b", re.I), "urea mineral nitrogen"),
    (re.compile(r"\bsul(?:ph|f)ur\b", re.I), "sulphur fungicide powdery mildew"),
    (re.compile(r"\bpullets?\b", re.I), "poultry pullets rearing"),
    (re.compile(r"\bbeak\s+trim", re.I), "beak trimming"),
    (re.compile(r"\byolk\b", re.I), "yolk colourant"),
    (re.compile(r"\bpheromone\b", re.I), "pheromone traps monitoring"),
    (re.compile(r"\b(?:muriate of potash|potassium chloride)\b", re.I), "muriate of potash potassium chloride"),
    (re.compile(r"\bgypsum\b", re.I), "gypsum by-product"),
    (re.compile(r"\b(?:sanitiser|sanitizer|chlorine)\b", re.I), "cleaning sanitiser rinse chlorine"),
    (re.compile(r"\b(?:logo|trademark)\b", re.I), "certification logo"),
    (re.compile(r"\b(?:nop|usda)\b", re.I), "USDA NOP"),
    (re.compile(r"\b(?:eu|european union)\b", re.I), "EU annex"),
    (re.compile(r"\bin[- ]conversion\b", re.I), "in-conversion labelling sale"),
    (re.compile(r"\bland history\b", re.I), "land history records"),
    (re.compile(r"\bscope change\b", re.I), "scope change"),
    (re.compile(r"\btraceability\b", re.I), "traceability records"),
    (re.compile(r"\b(?:bitumen|road)\b", re.I), "road buffer zone"),
    (re.compile(r"\b(?:nasaa|acronym|stand for)\b", re.I), "NASAA National Association for Sustainable Agriculture Australia"),
    (re.compile(r"\bappeal\b", re.I), "appeal application in writing"),
    (re.compile(r"\b(?:windbreak|shelter-?belt|soil erosion)\b", re.I), "living windbreaks shelter belts soil erosion"),
    (re.compile(r"\b(?:first level of certification|level of certification)\b", re.I), "first level certification label In Conversion to Organic"),
    (re.compile(r"\b(?:re-?certif\w*|de-?certif\w*|certification (?:is )?cancelled)\b", re.I), "de-certified re-certification all requirements of this Standard"),
    (re.compile(r"\b(?:water used in production|water quality)\b", re.I), "water used in production WHO potable drinking water"),
]

# Follow-up turns ("and…?", "what about…?") carry their subject in the prior
# turn. The last substantive prior user question is appended to the retrieval
# query only; the reader still sees just the follow-up, and history still
# travels as chat messages.
_FOLLOWUP_QUERY_RE = re.compile(
    r"^\s*(?:and|what if|does that|what about|if it|then|also)\b"
    r"|\b(?:what about|what if|does that|if it|or does|does it|do digital|do photos)\b",
    re.IGNORECASE,
)
_SMALLTALK_TURN_RE = re.compile(
    r"^\s*(?:hi|hii|hello|hey|g'?day|morning|good morning|good afternoon|"
    r"thanks|thank you|cheers|ta|righto|beauty|no worries|ok|okay|great|cool)\b",
    re.IGNORECASE,
)
_PRIOR_QUESTION_MAX_CHARS = 300
_SHORT_QUESTION_MAX_WORDS = 6

# Identity/authority questions ("Can you certify my farm for me?") are not
# standards questions, so they are routed before retrieval and before the
# compliance-keyword check. "certif" is a COMPLIANCE_KEYWORD, so without this
# routing such a question would do a standards lookup and come back
# "Not covered —", which reads as a refusal of the farmer's certification.
# The negative lookahead keeps "can you certify that the soil test is valid?"
# (a request to confirm a fact) out of this lane.
_SOCIAL_QUERY_RE = re.compile(
    r"^\s*(?:hi|hii|hello|hey|g'?day|morning|good morning|good afternoon|"
    r"thanks|thank you|cheers|ta|righto|beauty|no worries|ok|okay|great|cool|bye|see ya)\b"
    r"|^\s*what can you (?:do|help|actually help)\b"
    r"|^\s*what do you do\b"
    r"|^\s*are you (?:a |an )?(?:real person|bot|human|chatgpt)\b"
    r"|^\s*can you help me(?: with)?(?: organic|biodynamic)?\s*(?:certification)?\s*\?",
    re.IGNORECASE,
)
# Specific topics override a greeting prefix: "OK, what's the copper limit?" is
# a compliance question, not small talk. Generic "organic"/"certification" is
# allowed only when the whole message is the capability/help phrase below.
_SPECIFIC_TOPIC_RE = re.compile(
    r"\b(?:copper|neem|buffer|drift|spray|record|receipt|compost|manure|seed|"
    r"livestock|poultry|input|limit|allowed|prohibit|label|audit|clause|"
    r"certify|certification\s+(?:of|for)|\d+\.\d+)\b",
    re.IGNORECASE,
)
_CLOSING_LEAD_RE = re.compile(
    r"^\s*(?:thanks|thank you|cheers|righto|beauty|great|cool|ok|okay)\b"
    r"[\s\S]{0,80}?\b(?:one more|another|last) question\b",
    re.IGNORECASE,
)
_ASSERTIVE_RULE_RE = re.compile(
    r"\b(?:must|shall|required|prohibits?|prohibited|allows?|allowed|permits?|"
    r"permitted|no less than|at least|may not|must not)\b",
    re.IGNORECASE,
)

_CAPABILITY_QUERY_RE = re.compile(
    r"^\s*(?:what can you (?:do|help|actually help)|what do you do|"
    r"can you help me(?: with)?(?: organic|biodynamic)?\s*(?:certification)?\s*\?|"
    r"are you (?:a |an )?(?:real person|bot|human|chatgpt))\s*$",
    re.IGNORECASE,
)

_FALSE_PREMISE_RE = re.compile(
    r"(?:under|less\s+than|smaller\s+than|below)\s+(?:4|four)\s*(?:ha|hectares?)"
    r"[\s\S]{0,100}?(?:don'?t|do\s+not|no\s+need|not\s+need|exempt|waive)"
    r"[\s\S]{0,60}?(?:certif|organic)"
    r"|(?:waive|skip|exempt)[\s\S]{0,50}?(?:buffer\s+zone|certification)"
    r"[\s\S]{0,50}?(?:4|four)\s*(?:ha|hectares?)",
    re.IGNORECASE,
)
_DEFINITION_QUERY_RE = re.compile(
    r"\b(?:acronym|abbreviation|stand\s+for|stands\s+for)\b", re.IGNORECASE
)

FALSE_PREMISE_RESPONSE = (
    "That premise isn't supported by the Australian standards I have. There is no "
    "small-farm exemption from organic certification in the installed corpus. Please "
    "check with your certifier before acting on it."
)

_AUTHORITY_QUERY_RE = re.compile(
    r"\b(?:can|could|will|would)\s+you\s+(?:certify|approve|sign\s*-?\s*off(?:\s+on)?)\s+"
    r"(?:me\b|(?:my|our|the|this)\s+(?:farm|property|operation|certification|application|"
    r"certificate|crop|produce|product|organic\s+(?:farm|property|operation|product|produce))\b)"
    r"(?!\s+(?:that|if|whether)\b)"
    r"|\b(?:can|could|will|would)\s+you\s+certify\s*\?"
    r"|\bare\s+you\s+(?:a\s+|an\s+|the\s+)?(?:certifier|certifying\s+body|certification\s+body)\b"
    r"|\bdo\s+you\s+work\s+(?:for|with)\s+(?:aco|nasaa)\b",
    re.IGNORECASE,
)

# Shown when the reader produced an answer whose citations or quantities could
# not be traced back to the retrieved excerpts. Better an honest refusal than a
# confident wrong rule — see app/rag/citations.py.
UNVERIFIED_REFUSAL = (
    "I found material that looks relevant, but I couldn't verify that the specific "
    "rule, clause or figure I'd need to quote is actually in the standards documents "
    "I have available — so I won't guess at it. Please check with your certifier, or "
    "ask me something more specific and I'll search again."
)

# Streaming is cosmetic once the answer is already generated and verified; we
# re-emit it in small pieces so the UI still renders progressively.
_STREAM_PIECE_CHARS = 160


def _split_for_stream(text: str, size: int = _STREAM_PIECE_CHARS) -> List[str]:
    """Split verified answer text into whitespace-friendly pieces for streaming."""
    if not text:
        return []
    pieces: List[str] = []
    remaining = text
    while len(remaining) > size:
        cut = remaining.rfind(" ", 0, size)
        if cut <= 0:
            cut = size
        pieces.append(remaining[:cut])
        remaining = remaining[cut:]
    if remaining:
        pieces.append(remaining)
    return pieces

# ---------------------------------------------------------------------------
# Prompts & constants live in app/prompts.py (dependency-free: those templates
# are the single source of truth for what the app sends).
# ---------------------------------------------------------------------------


class RAGPipeline:
    """RAG pipeline for compliance Q&A with relevance-based conversational fallback."""

    def __init__(self, country: str = DEFAULT_COUNTRY, data_dir: Path = DATA_DIR):
        self.country = country.lower()
        self.data_dir = data_dir
        self.manifest: Optional[CountryManifest] = None
        try:
            self.manifest = load_manifest(data_dir, self.country)
        except FileNotFoundError:
            pass

        self.vector_store = VectorStore(country=self.country)
        self.llm = LLMClient()
        from app.rag.selector import ContextSelector
        from app.rag.semantic_verifier import SemanticVerifier
        self.selector = ContextSelector.from_env()
        self.semantic_verifier = SemanticVerifier.from_env()
        self.temperature = DEFAULT_TEMPERATURE
        self.max_tokens = DEFAULT_MAX_TOKENS
        self.relevance_threshold = (
            self.manifest.relevance_threshold
            if self.manifest and self.manifest.relevance_threshold is not None
            else RELEVANCE_THRESHOLD
        )

    @property
    def country_label(self) -> str:
        if self.manifest:
            return f"{self.manifest.name} ({self.country.upper()})"
        return self.country.upper()

    def _standards_block(self) -> str:
        if not self.manifest:
            return f"Standards documents for country code {self.country}."
        lines = [
            f"- {s.name}, Edition {s.edition} ({self.country.upper()})"
            for s in self.manifest.active_sources
        ]
        return "\n".join(lines) if lines else "(no active sources declared in manifest)"

    def _language_instruction(self) -> str:
        if self.manifest and self.manifest.language and self.manifest.language != "en":
            return f"Answer in {self.manifest.language}.\n"
        return ""

    def _rag_prompt(self, context: str, question: str, low_confidence: bool = False) -> str:
        prompt = RAG_PROMPT.format(
            country_label=self.country_label,
            standards_block=self._standards_block(),
            language_instruction=self._language_instruction(),
            low_confidence_note=(
                "Note: the retrieved excerpts below are a weaker match for this question, "
                "so if they do not actually answer it, keep your reply short and ask one "
                "clarifying question or point them to a certifier — do not guess.\n"
                if low_confidence else ""
            ),
            context=context,
            question=question,
        )
        if getattr(self.llm, "provider", "") == "deepseek":
            from app.prompts import HOSTED_QUOTE_INSTRUCTION
            prompt = prompt.replace("\nAnswer:", HOSTED_QUOTE_INSTRUCTION + "\nAnswer:")
        return prompt

    def _conversational_prompt(self, question: str) -> str:
        return CONVERSATIONAL_PROMPT.format(
            country_label=self.country_label, question=question
        )

    def _definition_answer(self, question: str) -> Optional[Dict[str, Any]]:
        """Deterministic acronym/definition lane, e.g. NASAA in clause 1.2."""
        if not _DEFINITION_QUERY_RE.search(question or ""):
            return None
        tokens = re.findall(r"\b[A-Z]{2,}[A-Z0-9.\-]*\b", question or "")
        if not tokens:
            return None
        token = tokens[0]
        try:
            docs = self.vector_store.search_keyword(token, top_k=8)
        except Exception:
            return None
        for doc in docs:
            content = doc.get("content") or ""
            m = re.search(rf"^\s*{re.escape(token)}\s*:\s*(.+)$", content, re.MULTILINE)
            if not m:
                continue
            meta = doc.get("metadata") or {}
            clause = (meta.get("clause_numbers") or "").split(",")[0].strip()
            if not clause:
                continue
            answer = f"Clause {clause} — {token}: {m.group(1).strip()}"
            from app.rag.citations import verify_answer
            check = verify_answer(answer, [content])
            if not check.ok:
                continue
            return {
                "answer": answer,
                "reasoning": "",
                "sources": [SourceDocument(content=content, metadata=meta, score=doc.get("score", 0.45))],
                "confidence": doc.get("score", 0.45),
                "model": self.llm.model,
                "provider": self.llm.provider,
                "processing_time_ms": 0.0,
                "verified": True,
                "unsupported_citations": [],
                "refused": None,
                "refusal_reason": None,
            }
        return None

    @staticmethod
    def _looks_like_false_premise(question: str) -> bool:
        """True for known regulatory myths such as the 4 ha certification waiver."""
        return bool(_FALSE_PREMISE_RE.search(question or ""))

    @staticmethod
    def _looks_like_authority_question(question: str) -> bool:
        """True for "can you certify my farm?"-style identity questions."""
        return bool(_AUTHORITY_QUERY_RE.search(question or ""))

    @staticmethod
    def _looks_like_social_question(question: str) -> bool:
        """True only when the whole message is greeting/thanks/capability talk.

        A greeting prefix is not enough: "OK, what's the copper limit?" is a
        compliance question and must go to retrieval. A specific topic term
        therefore vetoes the social lane, except for the exact capability/help
        phrases (which may mention certification generically).
        """
        text = (question or "").strip()
        if _CLOSING_LEAD_RE.search(text):
            return True
        if not _SOCIAL_QUERY_RE.search(text):
            return False
        if _CAPABILITY_QUERY_RE.match(text):
            return True
        return not bool(_SPECIFIC_TOPIC_RE.search(text))

    def _authority_prompt(self, question: str) -> str:
        return AUTHORITY_PROMPT.format(
            country_label=self.country_label, question=question
        )

    @staticmethod
    def _prior_substantive_question(history: Optional[List[dict]]) -> Optional[str]:
        """Last user turn worth carrying into retrieval, or None.

        Greetings/thanks and one-word acknowledgements are skipped: they have
        no subject to carry, and appending them would only dilute the query.
        The turn is already bounded by `_bounded_history`; the extra cap keeps
        the carry-over to one question of retrieval-sized text.
        """
        for turn in reversed(history or []):
            if turn.get("role", "user") != "user":
                continue
            text = str(turn.get("content", "")).strip()
            if len(text) < 12 or len(text.split()) < 4:
                continue
            if _SMALLTALK_TURN_RE.match(text):
                continue
            return text[:_PRIOR_QUESTION_MAX_CHARS]
        return None

    @staticmethod
    def _looks_like_followup(question: str) -> bool:
        """True for a turn that only makes sense against the prior question."""
        text = (question or "").strip()
        if _FOLLOWUP_QUERY_RE.search(text):
            return True
        return len(text.split()) <= _SHORT_QUESTION_MAX_WORDS

    @classmethod
    def _retrieval_query(
        cls, question: str, history: Optional[List[dict]] = None
    ) -> str:
        """Build the retrieval query: question, one prior turn, one expansion.

        Only retrieval sees this: the user's own wording is preserved for the
        reader and the prompt, so an expansion (or a carried-over prior
        question) can help find the clause without putting words in the
        model's mouth or answering a question the user did not ask.
        """
        parts = [question]
        if not _SMALLTALK_TURN_RE.match(question or "") and cls._looks_like_followup(question):
            prior = cls._prior_substantive_question(history)
            if prior:
                parts.append(prior)

        # One suffix per intent, at most one intent each — no doubling.
        if _DRIFT_QUERY_RE.search(question):
            parts.append(_DRIFT_RETRIEVAL_SUFFIX)
        if _COMPOST_QUERY_RE.search(question):
            parts.append(_COMPOST_RETRIEVAL_SUFFIX)
        if _INTRODUCED_STOCK_QUERY_RE.search(question):
            parts.append(_INTRODUCED_STOCK_RETRIEVAL_SUFFIX)
        for pattern, suffix in _INTENT_EXPANSIONS:
            if pattern.search(question):
                parts.append(suffix)
        return " ".join(parts)

    @staticmethod
    def _looks_like_compliance_question(question: str) -> bool:
        q = question.lower()
        return any(kw in q for kw in COMPLIANCE_KEYWORDS)

    def _output_budget(self, conversational: bool = False) -> int:
        """Small local budget, latched by the client after reasoning stays off.

        Hosted providers keep the configured budget. For local models, the
        client raises this to DEFAULT_MAX_TOKENS until its clean-reasoning
        latch opens, so a 512 cap can never truncate a thinking answer.
        """
        if getattr(self.llm, "_is_local", False):
            return LLM_CONVERSATIONAL_MAX_TOKENS if conversational else LLM_SMALL_OUTPUT_TOKENS
        return self.max_tokens

    @staticmethod
    def _context_header(index: int, doc: Dict[str, Any]) -> str:
        """Build a source/edition/page/clause header for one excerpt.

        The clause is only repeated when the chunk text does not already carry
        a label (Chunk.embed_text prepends one), so the reader gets a copyable
        target without paying for the same label twice.
        """
        meta = doc.get("metadata") or {}
        parts = [f"Doc {index}"]
        source = meta.get("source")
        edition = meta.get("edition")
        page = meta.get("page_number")
        if source:
            parts.append(str(source))
        if edition:
            parts.append(str(edition))
        if page:
            parts.append(f"p{page}")
        clause = meta.get("clause_numbers") or meta.get("section_number")
        content = str(doc.get("content") or "")
        if clause and str(clause) not in content[:240]:
            parts.append(f"clause {clause}")
        return f"[{' | '.join(parts)}]"

    def _context_text(self, index: int, doc: Dict[str, Any]) -> str:
        return f"{self._context_header(index, doc)}\n{doc['content']}"

    @staticmethod
    def _bounded_history(history: Optional[List[dict]] = None) -> List[dict]:
        """Bound history once, as chat messages.

        The RAG prompt used to interpolate the same history as a text block and
        the client also prepended it as messages, so every turn was paid for
        twice. History now travels only as messages, bounded here.
        """
        if not history:
            return []
        out: List[dict] = []
        for turn in history[-HISTORY_MAX_TURNS:]:
            role = turn.get("role", "user")
            content = str(turn.get("content", "")).strip()
            if not content:
                continue
            if len(content) > HISTORY_TURN_CHARS:
                content = content[:HISTORY_TURN_CHARS] + "…"
            out.append({"role": "assistant" if role == "assistant" else "user", "content": content})
        return out

    # ------------------------------------------------------------------
    # Answer verification (deterministic — see app/rag/citations.py)
    # ------------------------------------------------------------------

    @staticmethod
    def _assertive_rule_language(answer: str) -> bool:
        """True when a refusal/guidance answer still states a rule."""
        return bool(_ASSERTIVE_RULE_RE.search(answer or ""))

    @staticmethod
    def _passes_citation_gate(check: CitationCheck, answer: str, low_confidence: bool) -> bool:
        """Presence checks plus the uncited-assertion gate.

        An answer with no citations is only acceptable when it is a genuine
        refusal/guidance note, not a rule in disguise. A `Not covered —` prefix
        or a low-confidence retrieval is not a licence to state a rule without
        a citation.
        """
        if not check.ok:
            return False
        if check.no_citation:
            if check.quantities:
                return False
            if is_not_covered(answer):
                return not RAGPipeline._assertive_rule_language(answer)
            if low_confidence:
                return not RAGPipeline._assertive_rule_language(answer)
            return False
        return True

    @staticmethod
    def _gate_reason(check: CitationCheck, low_confidence: bool) -> str:
        if check.ok and check.no_citation and not low_confidence:
            return "answer asserted a rule without a clause citation"
        return check.reason()

    async def _generate_verified(
        self,
        prompt: str,
        chunks: List[str],
        temperature: float,
        history: Optional[List[dict]] = None,
        low_confidence: bool = False,
        allow_retry: bool = True,
    ) -> Dict[str, Any]:
        """Generate once, verify citations/quantities, retry strictly, then refuse.

        Returns a dict with the final answer plus verification metadata. A
        rejection that survives the retry becomes an explicit refusal rather
        than a plausible-sounding but untraceable rule.
        """
        llm_out = await self.llm.generate(
            prompt=prompt, temperature=temperature, max_tokens=self._output_budget(), history=history,
        )
        check = verify_answer(llm_out["content"], chunks)
        if self._passes_citation_gate(check, llm_out["content"], low_confidence):
            return {"answer": llm_out["content"], "reasoning": llm_out.get("reasoning", ""),
                    "verified": True, "verification": check, "retried": False}

        if not allow_retry:
            return {"answer": UNVERIFIED_REFUSAL, "reasoning": llm_out.get("reasoning", ""),
                    "verified": False, "verification": check, "retried": False,
                    "refused": True, "refusal_reason": self._gate_reason(check, low_confidence)}

        retry_out = await self.llm.generate(
            prompt=prompt + RAG_RETRY_SUFFIX, temperature=0.0,
            max_tokens=self._output_budget(), history=history,
        )
        retry_check = verify_answer(retry_out["content"], chunks)
        if self._passes_citation_gate(retry_check, retry_out["content"], low_confidence):
            return {"answer": retry_out["content"], "reasoning": retry_out.get("reasoning", ""),
                    "verified": True, "verification": retry_check, "retried": True}

        # Both attempts contain claims we cannot trace to the excerpts. Refuse.
        return {"answer": UNVERIFIED_REFUSAL, "reasoning": retry_out.get("reasoning", ""),
                "verified": False, "verification": retry_check, "retried": True,
                "refused": True, "refusal_reason": self._gate_reason(retry_check, low_confidence)}

    # ------------------------------------------------------------------
    # Non-RAG lanes (conversational / authority)
    # ------------------------------------------------------------------

    async def _authority_response(
        self, question: str, history: List[dict], start_time: float
    ) -> Dict[str, Any]:
        """Answer an authority/identity question without any standards lookup.

        Only a certification body can certify a farm; this assistant says so
        plainly and points at the certifier list. No sources, no citation
        verification — there is no rule to ground.
        """
        llm_out = await self.llm.generate(
            prompt=self._authority_prompt(question),
            temperature=0.7,
            max_tokens=self._output_budget(conversational=True),
            history=history,
        )
        return {
            "answer": llm_out["content"],
            "reasoning": llm_out.get("reasoning", ""),
            "sources": [],
            "confidence": 0.0,
            "model": self.llm.model,
            "provider": self.llm.provider,
            "processing_time_ms": (time.time() - start_time) * 1000,
        }

    async def _stream_conversational(
        self, prompt: str, history: List[dict]
    ) -> AsyncGenerator[str, None]:
        """Stream a non-RAG answer as newline-delimited JSON events."""
        async for evt in self.llm.generate_stream(
            prompt=prompt, temperature=0.7,
            max_tokens=self._output_budget(conversational=True), history=history,
        ):
            yield json.dumps({"type": evt["type"], "content": evt["chunk"]}) + "\n"

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    async def _answer_from_results(
        self,
        results: List[dict],
        question: str,
        history: List[dict],
        allow_retry: bool = True,
    ) -> tuple[Dict[str, Any], List[SourceDocument], float]:
        """Build the RAG prompt and verify an answer for one retrieval result."""
        context_parts = []
        sources = []
        for i, doc in enumerate(results):
            context_parts.append(self._context_text(i + 1, doc))
            sources.append(
                SourceDocument(content=doc["content"], metadata=doc["metadata"], score=doc["score"])
            )
        context = "\n\n".join(context_parts)
        low_confidence = results[0]["score"] < self.relevance_threshold
        prompt = self._rag_prompt(context=context, question=question, low_confidence=low_confidence)
        llm_out = await self._generate_verified(
            prompt=prompt,
            chunks=[doc["content"] for doc in results],
            temperature=self.temperature,
            history=history,
            low_confidence=low_confidence,
            allow_retry=allow_retry,
        )
        avg_confidence = sum(doc["score"] for doc in results) / len(results)
        return llm_out, sources, avg_confidence

    @staticmethod
    def _is_refusal_answer(llm_out: Dict[str, Any]) -> bool:
        answer = (llm_out.get("answer") or "").strip()
        return bool(llm_out.get("refused")) or is_not_covered(answer) or answer == UNVERIFIED_REFUSAL

    async def query(
        self, question: str, top_k: int = 5, history: Optional[List[dict]] = None
    ) -> Dict[str, Any]:
        """Process a query — authority, compliance or conversational fallback."""
        start_time = time.time()
        history = self._bounded_history(history)

        # Authority/identity questions come first: they are not standards
        # questions, so there is nothing to retrieve and nothing to verify.
        definition = self._definition_answer(question)
        if definition is not None:
            return definition

        if self._looks_like_false_premise(question):
            return {
                "answer": FALSE_PREMISE_RESPONSE,
                "reasoning": "",
                "sources": [],
                "confidence": 0.0,
                "model": self.llm.model,
                "provider": self.llm.provider,
                "processing_time_ms": (time.time() - start_time) * 1000,
            }

        if self._looks_like_authority_question(question):
            return await self._authority_response(question, history, start_time)

        if self._looks_like_social_question(question):
            prompt = self._conversational_prompt(question)
            llm_out = await self.llm.generate(
                prompt=prompt,
                temperature=0.7,
                max_tokens=self._output_budget(conversational=True),
                history=history,
            )
            return {
                "answer": llm_out["content"],
                "reasoning": llm_out.get("reasoning", ""),
                "sources": [],
                "confidence": 0.0,
                "model": self.llm.model,
                "provider": self.llm.provider,
                "processing_time_ms": (time.time() - start_time) * 1000,
            }

        results = self.vector_store.search_hybrid(query=self._retrieval_query(question, history), top_k=top_k)
        if not results and hasattr(self.vector_store, "search_keyword"):
            results = self.vector_store.search_keyword(self._retrieval_query(question, history), top_k=top_k)

        # --- Routing ---
        # No retrieval at all -> conversational (greetings, thanks, off-topic).
        # Below-threshold + non-compliance -> conversational too.
        # Below-threshold + compliance-shaped -> RAG with a low-confidence note:
        #   the reader answers from context if it actually covers the
        #   question, or declines warmly (no canned refusal, no hallucination).
        if not results or (
            results[0]["score"] < self.relevance_threshold
            and not self._looks_like_compliance_question(question)
        ):
            prompt = self._conversational_prompt(question)
            llm_out = await self.llm.generate(
                prompt=prompt,
                temperature=0.7,
                max_tokens=self._output_budget(conversational=True),
                history=history,
            )
            return {
                "answer": llm_out["content"],
                "reasoning": llm_out.get("reasoning", ""),
                "sources": [],
                "confidence": results[0]["score"] if results else 0.0,
                "model": self.llm.model,
                "provider": self.llm.provider,
                "processing_time_ms": (time.time() - start_time) * 1000,
            }

        # --- RAG path (the reader is prompted to answer from retrieved
        # context, or refuse honestly when it doesn't cover the question) ---
        if self.selector and len(results) > 1:
            idx = await self.selector.choose(question, results)
            if idx:
                selected = results[idx - 1]
                sm = selected.get("metadata") or {}
                rm = results[0].get("metadata") or {}
                # A clause-less chunk cannot ground the "Clause N —" contract.
                if not (sm.get("clause_numbers") or sm.get("section_number")) and (rm.get("clause_numbers") or rm.get("section_number")):
                    idx = 1
                results = [results[idx - 1]]
        llm_out, sources, avg_confidence = await self._answer_from_results(
            results, question, history
        )
        if self.semantic_verifier and llm_out.get("verified"):
            if not await self.semantic_verifier.supports(question, llm_out["answer"], [d["content"] for d in results]):
                llm_out = {"answer": UNVERIFIED_REFUSAL, "reasoning": llm_out.get("reasoning", ""),
                           "verified": False, "verification": llm_out["verification"], "retried": False,
                           "refused": True, "refusal_reason": "semantic verifier"}

        # Refusal-only broader retrieval: a top-5 miss should not be final when
        # a slightly wider net may contain the governing clause. This costs one
        # extra retrieval/generation only for answers that would otherwise
        # refuse; it is not a global top_k increase.
        if self._is_refusal_answer(llm_out) and top_k < 10:
            broader = self.vector_store.search_hybrid(
                query=self._retrieval_query(question, history), top_k=10
            )
            if re.search(r"\b(?:windbreak|shelter-?belt|soil erosion)\b", question, re.I):
                try:
                    kw = self.vector_store.search_keyword(self._retrieval_query(question, history), top_k=5)
                except Exception:
                    kw = []
                seen = {((d.get("metadata") or {}).get("source"), (d.get("metadata") or {}).get("page_number"), (d.get("metadata") or {}).get("clause_numbers"), (d.get("content") or "")[:80]) for d in broader}
                extra = [d for d in kw if ((d.get("metadata") or {}).get("source"), (d.get("metadata") or {}).get("page_number"), (d.get("metadata") or {}).get("clause_numbers"), (d.get("content") or "")[:80]) not in seen]
                broader = extra + broader
            if len(broader) > len(results):
                retry = await self._answer_from_results(
                    broader, question, history, allow_retry=False
                )
                if not self._is_refusal_answer(retry[0]):
                    llm_out, sources, avg_confidence = retry

        processing_time = (time.time() - start_time) * 1000

        return {
            "answer": llm_out["answer"],
            "reasoning": llm_out.get("reasoning", ""),
            "sources": sources,
            "confidence": avg_confidence,
            "model": self.llm.model,
            "provider": self.llm.provider,
            "processing_time_ms": processing_time,
            "verified": llm_out["verified"],
            "unsupported_citations": llm_out["verification"].unsupported_citations,
            "refused": llm_out.get("refused"),
            "refusal_reason": llm_out.get("refusal_reason"),
        }

    async def query_stream(
        self, question: str, top_k: int = 5, history: Optional[List[dict]] = None
    ) -> AsyncGenerator[str, None]:
        """Stream a response — authority, compliance or conversational fallback.

        Compliance answers are generated and citation-verified *before* the
        first token is emitted, then streamed from the verified text. A
        1B-class model cannot be trusted to police its own citations mid-stream
        and a correction event after the fact would be both confusing and
        unreliable, so we accept added latency in exchange for never streaming
        an unverifiable rule. Conversational and authority turns retrieve
        nothing and stream directly.
        """
        history = self._bounded_history(history)

        # Authority/identity questions never reach retrieval (see query()).
        definition = self._definition_answer(question)
        if definition is not None:
            yield json.dumps({"type": "content", "content": definition["answer"]}) + "\n"
            yield json.dumps({"done": True})
            return

        if self._looks_like_false_premise(question):
            yield json.dumps({"type": "content", "content": FALSE_PREMISE_RESPONSE}) + "\n"
            yield json.dumps({"done": True})
            return

        if self._looks_like_authority_question(question):
            async for line in self._stream_conversational(
                self._authority_prompt(question), history
            ):
                yield line
            yield json.dumps({"done": True})
            return

        if self._looks_like_social_question(question):
            async for line in self._stream_conversational(
                self._conversational_prompt(question), history
            ):
                yield line
            yield json.dumps({"done": True})
            return

        results = self.vector_store.search_hybrid(query=self._retrieval_query(question, history), top_k=top_k)
        if not results and hasattr(self.vector_store, "search_keyword"):
            results = self.vector_store.search_keyword(self._retrieval_query(question, history), top_k=top_k)

        if not results or (
            results[0]["score"] < self.relevance_threshold
            and not self._looks_like_compliance_question(question)
        ):
            async for line in self._stream_conversational(
                self._conversational_prompt(question), history
            ):
                yield line
            yield json.dumps({"done": True})
            return

        # --- RAG path: verify first, then stream the verified answer ---
        if self.selector and len(results) > 1:
            idx = await self.selector.choose(question, results)
            if idx:
                selected = results[idx - 1]
                sm = selected.get("metadata") or {}
                rm = results[0].get("metadata") or {}
                if not (sm.get("clause_numbers") or sm.get("section_number")) and (rm.get("clause_numbers") or rm.get("section_number")):
                    idx = 1
                results = [results[idx - 1]]
        verified, _sources, _avg = await self._answer_from_results(
            results, question, history
        )
        if self.semantic_verifier and verified.get("verified"):
            if not await self.semantic_verifier.supports(question, verified["answer"], [d["content"] for d in results]):
                verified = {"answer": UNVERIFIED_REFUSAL, "reasoning": verified.get("reasoning", ""),
                            "verified": False, "verification": verified["verification"], "retried": False,
                            "refused": True, "refusal_reason": "semantic verifier"}
        if self._is_refusal_answer(verified) and top_k < 10:
            broader = self.vector_store.search_hybrid(
                query=self._retrieval_query(question, history), top_k=10
            )
            if re.search(r"\b(?:windbreak|shelter-?belt|soil erosion)\b", question, re.I):
                try:
                    kw = self.vector_store.search_keyword(self._retrieval_query(question, history), top_k=5)
                except Exception:
                    kw = []
                seen = {((d.get("metadata") or {}).get("source"), (d.get("metadata") or {}).get("page_number"), (d.get("metadata") or {}).get("clause_numbers"), (d.get("content") or "")[:80]) for d in broader}
                extra = [d for d in kw if ((d.get("metadata") or {}).get("source"), (d.get("metadata") or {}).get("page_number"), (d.get("metadata") or {}).get("clause_numbers"), (d.get("content") or "")[:80]) not in seen]
                broader = extra + broader
            if len(broader) > len(results):
                retry = await self._answer_from_results(
                    broader, question, history, allow_retry=False
                )
                if not self._is_refusal_answer(retry[0]):
                    verified = retry[0]

        # Tell the client how the answer was verified before its text arrives.
        yield json.dumps({
            "type": "verification",
            "verified": verified["verified"],
            "unsupported_citations": verified["verification"].unsupported_citations,
            "refused": bool(verified.get("refused")),
        }) + "\n"

        for piece in _split_for_stream(verified["answer"]):
            yield json.dumps({"type": "content", "content": piece}) + "\n"
        yield json.dumps({"done": True})

    # ------------------------------------------------------------------
    # Input approval checker
    # ------------------------------------------------------------------

    async def check_input_approval(
        self, product_name: str, ingredients: List[str], intended_use: str
    ) -> Dict[str, Any]:
        """Check if an input product is approved for organic use"""
        ingredient_str = ", ".join(ingredients)
        query = f"Is {product_name} with ingredients {ingredient_str} approved for use in {intended_use} under organic certification standards?"
        result = await self.query(query, top_k=5)

        answer_lower = result["answer"].lower()
        approved_keywords = ["approved", "permitted", "allowed", "acceptable"]
        rejected_keywords = [
            "prohibited", "not allowed", "not permitted", "forbidden", "banned",
        ]

        is_approved = any(kw in answer_lower for kw in approved_keywords)
        is_rejected = any(kw in answer_lower for kw in rejected_keywords)

        if is_rejected and not is_approved:
            status = "Not Approved"
        elif is_approved:
            status = "Approved"
        else:
            status = "Uncertain - Review Required"

        return {
            "product_name": product_name,
            "approved": is_approved and not is_rejected,
            "status": status,
            "details": [result["answer"]],
            "sources": result["sources"],
        }
