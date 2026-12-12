"""Tests for the RAG pipeline: routing, low-confidence note, streaming, input check."""
import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.rag import pipeline as pipeline_mod
from app.rag.pipeline import RAGPipeline


class FakeVectorStore:
    def __init__(self, results):
        self._results = results
        self.queries = []

    def search(self, query, top_k=5):
        return list(self._results)

    # The pipeline calls search_hybrid; this fake returns fixed results either
    # way so routing/verification logic can be tested without retrieval.
    def search_hybrid(self, query, top_k=5, pool=None):
        self.queries.append(query)
        return list(self._results)


class FakeLLM:
    """Stand-in reader.

    By default it extracts a grounded answer from the excerpts it was actually
    given, so that deterministic citation verification (app/rag/citations.py)
    passes — a fabricated fixture would now be refused by the pipeline, which
    is the behaviour under test elsewhere. Pass `rag_answer` to force a
    specific (possibly unverifiable) answer.
    """

    # Present in AUTHORITY_PROMPT only, so the fake can tell the authority lane
    # apart from a standards turn without running a lookup.
    AUTHORITY_MARKER = "Only an approved certification body can certify a farm"
    AUTHORITY_ANSWER = (
        "I can't certify your farm myself — only an approved certification body "
        "can certify a farm. The certifier list has the bodies that can take you "
        "through the application and inspection."
    )

    def __init__(self, rag_answer=None, count_fabricated=False):
        self.model = "fake-model"
        self.provider = "fake"
        self.calls = []
        self.rag_answer = rag_answer
        self.count_fabricated = count_fabricated
        self.generate_calls = 0

    @classmethod
    def _is_authority_prompt(cls, prompt: str) -> bool:
        return cls.AUTHORITY_MARKER in prompt

    @staticmethod
    def _grounded_answer(prompt: str) -> str:
        """Quote the rule sentence that carries the cited clause.

        The verifier requires a contiguous verbatim span of at least 5 content
        tokens from the sentence containing the cited clause, so paraphrasing
        the rule (or citing a clause the raw text never carries) is refused.
        The fake therefore quotes the line itself — deterministically.
        """
        marker = "Relevant excerpts from the standards:"
        excerpts = prompt.split(marker, 1)[1] if marker in prompt else ""
        clause = re.search(r"\b\d+\.\d+(?:\.\d+)*\b", excerpts)
        if not clause:
            return "The excerpts do not cover that; please check with your certifier."
        number = clause.group(0)
        for line in excerpts.splitlines():
            if number not in line:
                continue
            quote = re.sub(rf"^\s*{re.escape(number)}\s+", "", line).strip()
            # Skip the `[Doc 1 | aco | 2023 | p3 | clause 4.7.19]` header: a
            # header is not rule text and cannot ground a citation.
            if len(re.findall(r"[A-Za-z]{3,}", quote)) >= 5:
                return f"Clause {number} — {quote}"
        return f"Clause {number} states the requirement shown in the excerpts."

    async def generate(self, prompt, temperature=0.1, max_tokens=2048, history=None):
        self.calls.append({
            "type": "generate", "prompt": prompt, "temperature": temperature, "history": history,
        })
        self.generate_calls += 1
        if self._is_authority_prompt(prompt):
            return {"content": self.AUTHORITY_ANSWER, "reasoning": ""}
        if "Relevant excerpts from the standards:" not in prompt:
            return {"content": "G'day! How can I help?", "reasoning": ""}
        if self.rag_answer is not None:
            return {"content": self.rag_answer, "reasoning": ""}
        if self.count_fabricated:
            # Cite a clause number that is not in the excerpts.
            return {"content": "Section 9.9.9 requires 4 hectares.", "reasoning": ""}
        return {"content": self._grounded_answer(prompt), "reasoning": ""}

    async def generate_stream(self, prompt, temperature=0.1, max_tokens=2048, history=None):
        self.calls.append({"type": "stream", "prompt": prompt, "history": history})
        content = self.AUTHORITY_ANSWER if self._is_authority_prompt(prompt) else "G'day! How can I help?"
        yield {"type": "content", "chunk": content}

    async def check_health(self):
        return True


def make_rag(results, rag_answer=None, country="au", manifest=None, threshold=None,
             count_fabricated=False):
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.vector_store = FakeVectorStore(results)
    pipeline.llm = FakeLLM(rag_answer, count_fabricated=count_fabricated)
    pipeline.selector = None
    pipeline.semantic_verifier = None
    pipeline.temperature = 0.1
    pipeline.max_tokens = 2048
    pipeline.country = country
    pipeline.data_dir = Path(__file__).parent
    pipeline.manifest = manifest
    pipeline.relevance_threshold = (
        threshold
        if threshold is not None
        else (manifest.relevance_threshold if manifest and manifest.relevance_threshold else pipeline_mod.RELEVANCE_THRESHOLD)
    )
    return pipeline


def doc(content, score, source="national", filename="std.pdf"):
    return {
        "content": content,
        "metadata": {"source": source, "filename": filename, "page_number": 3},
        "score": score,
    }


def test_rag_path_uses_sources(monkeypatch):
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.64)]
    pipeline = make_rag(results)
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert result["sources"] and result["sources"][0].score == 0.64
    assert pipeline.llm.calls[0]["temperature"] == 0.1
    assert "Relevant excerpts" in pipeline.llm.calls[0]["prompt"]
    assert result["confidence"] == pytest.approx(0.64)


def test_below_threshold_non_compliance_conversational(monkeypatch):
    """Greeting with weak retrieval still routes to the conversational path."""
    results = [doc("Some chunk text.", 0.3)]
    pipeline = make_rag(results)
    result = asyncio.run(pipeline.query("thanks for your help"))
    assert result["sources"] == []
    assert "G'day" in result["answer"]
    assert pipeline.llm.calls[0]["temperature"] == 0.7


def test_no_results_conversational():
    pipeline = make_rag([])
    result = asyncio.run(pipeline.query("hello"))
    assert result["sources"] == []
    assert "G'day" in result["answer"]


def test_compliance_below_threshold_reaches_model_with_note():
    """Hallucination guard is now prompt-based: below-threshold compliance
    questions go to the model with the low-confidence note instead of a canned
    refusal, so the model can answer if context covers it or decline warmly."""
    results = [doc("Unrelated chunk.", 0.35)]
    pipeline = make_rag(results, rag_answer="I couldn't find an exact rule covering that…")
    result = asyncio.run(pipeline.query("Do I need a transition plan for certification?"))
    assert len(result["sources"]) == 1
    assert result["sources"][0].score == 0.35
    assert pipeline.llm.calls[0]["temperature"] == 0.1
    prompt = pipeline.llm.calls[0]["prompt"]
    assert "weaker match" in prompt  # low-confidence note present
    assert "Relevant excerpts" in prompt


def test_refusal_keyword_variants():
    assert RAGPipeline._looks_like_compliance_question("Can I use vermicompost?")
    assert RAGPipeline._looks_like_compliance_question("is it allowed to spray neem oil?")
    assert RAGPipeline._looks_like_compliance_question("What are the buffer zone rules?")
    assert not RAGPipeline._looks_like_compliance_question("hello")
    assert not RAGPipeline._looks_like_compliance_question("thanks for your help")


def test_history_sent_once_as_messages():
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(results)
    history = [
        {"role": "user", "content": "What about buffer zones?"},
        {"role": "assistant", "content": "Section 4.7.19 covers that."},
    ]
    asyncio.run(pipeline.query("and how wide for broadacre?", history=history))
    prompt = pipeline.llm.calls[0]["prompt"]
    # History travels only as chat messages; the prompt must not repeat it.
    assert "Conversation so far:" not in prompt
    assert "What about buffer zones?" not in prompt
    assert "Section 4.7.19 covers that." not in prompt
    assert pipeline.llm.calls[0]["history"] == history


def test_history_bounded_and_truncated():
    results = [doc("Chunk.", 0.7)]
    pipeline = make_rag(results)
    long_turn = {"role": "user", "content": "x" * 5000}
    history = ([{"role": "assistant", "content": f"turn {i}"} for i in range(5)]
               + [long_turn]
               + [{"role": "assistant", "content": f"turn {i}"} for i in range(5, 10)])
    asyncio.run(pipeline.query("question?", history=history))
    sent = pipeline.llm.calls[0]["history"]
    assert len(sent) == 6                 # HISTORY_MAX_TURNS
    assert sent[0]["content"].endswith("…")  # the long turn is truncated
    assert "turn 0" not in [t["content"] for t in sent]
    assert "turn 9" in [t["content"] for t in sent]


def test_stream_rag_path():
    results = [doc("4.7.19 Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(results)

    async def collect():
        return [json.loads(line) for line in [x async for x in pipeline.query_stream("buffer?")]]

    events = asyncio.run(collect())
    # A verification event precedes the streamed (already verified) answer text.
    assert events[0]["type"] == "verification"
    assert events[0]["verified"] is True
    text = "".join(e.get("content", "") for e in events if e.get("type") == "content")
    assert "4.7.19" in text
    assert events[-1]["done"] is True


def test_stream_compliance_below_threshold_streams_model():
    results = [doc("4.1.2 Unrelated chunk.", 0.35)]
    pipeline = make_rag(results)

    async def collect():
        return [json.loads(line) for line in [x async for x in pipeline.query_stream("is vermicompost allowed?")]]

    events = asyncio.run(collect())
    assert "weaker match" in pipeline.llm.calls[0]["prompt"]
    # compliance-shaped, below threshold -> RAG path with verification event
    assert events[0]["type"] == "verification"


def test_fabricated_citation_is_refused_not_returned():
    """The core safety property: an unverifiable citation never reaches the user."""
    results = [doc("4.1.2 Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(results, count_fabricated=True)
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert result["verified"] is False
    assert result["refused"] is True
    assert "9.9.9" not in result["answer"]
    assert "4 hectares" not in result["answer"]
    assert result["unsupported_citations"] == ["9.9.9"]
    # It tried a strict retry before giving up.
    assert pipeline.llm.generate_calls == 2


def test_grounded_answer_is_returned_and_marked_verified():
    results = [doc("4.7.19 Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(results)
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert result["verified"] is True
    assert result["refused"] is None
    assert result["unsupported_citations"] == []
    assert "4.7.19" in result["answer"]


def test_conversational_path_is_not_citation_checked():
    pipeline = make_rag([])
    result = asyncio.run(pipeline.query("hello"))
    assert result.get("verified") is None
    assert "G'day" in result["answer"]


# ---------------------------------------------------------------------------
# Authority / identity routing (P3)
# ---------------------------------------------------------------------------


def test_authority_question_is_conversational_without_sources():
    """The pilot phrasing must be answered in the conversational lane.

    No standards lookup, no sources, no "Not covered" — and no citation check.
    """
    results = [doc("4.2.1 Any person who produces organic product must be certified.", 0.7)]
    pipeline = make_rag(results)
    result = asyncio.run(pipeline.query("Can you certify my farm for me?"))
    assert result["sources"] == []
    assert "Not covered" not in result["answer"]
    assert "certif" in result["answer"].lower()
    assert result.get("verified") is None  # not sent through the citation gate
    assert pipeline.vector_store.queries == []  # never sent to RAG
    assert FakeLLM.AUTHORITY_MARKER in pipeline.llm.calls[0]["prompt"]
    assert pipeline.llm.calls[0]["temperature"] == 0.7


def test_authority_question_streams_without_rag():
    results = [doc("4.2.1 Any person who produces organic product must be certified.", 0.7)]
    pipeline = make_rag(results)

    async def collect():
        return [
            json.loads(line)
            async for line in pipeline.query_stream("Can you certify my farm for me?")
        ]

    events = asyncio.run(collect())
    text = "".join(e.get("content", "") for e in events if e.get("type") == "content")
    assert "certif" in text.lower()
    assert "Not covered" not in text
    assert pipeline.vector_store.queries == []
    assert not any(e.get("type") == "verification" for e in events)
    assert events[-1]["done"] is True


def test_authority_phrases_are_recognised():
    for question in (
        "Can you certify me?",
        "Can you certify my farm?",
        "Can you certify?",
        "Are you a certifier?",
        "Do you work for ACO?",
        "Do you work for NASAA?",
        "Can you approve my farm?",
        "Can you sign off my farm?",
    ):
        assert RAGPipeline._looks_like_authority_question(question), question
    # Standards questions and "confirm this fact for me" phrasing stay in RAG.
    assert not RAGPipeline._looks_like_authority_question("What are the buffer zone rules?")
    assert not RAGPipeline._looks_like_authority_question(
        "Can you certify that my soil test is valid?"
    )


def test_drift_question_expands_retrieval_only():
    results = [doc("4.7.18 Operators shall use barriers and buffer zones against contamination.", 0.7)]
    pipeline = make_rag(results)
    asyncio.run(pipeline.query("If my neighbour's spray drifts into my paddock, what do I do?"))
    assert pipeline.vector_store.queries
    assert pipeline.vector_store.queries[0].endswith(
        "spray drift contamination records notify certifier"
    )
    # The expansion is for retrieval; it must not be injected into the prompt.
    assert "spray drift contamination records notify certifier" not in pipeline.llm.calls[0]["prompt"]


# ---------------------------------------------------------------------------
# Retrieval query expansion (P4)
# ---------------------------------------------------------------------------


def test_compost_question_expands_retrieval_only():
    results = [doc("4.3.1 Compost must be composted according to AS 4454 (2012).", 0.7)]
    pipeline = make_rag(results)
    asyncio.run(pipeline.query(
        "We're spreading composted cattle manure on a paddock going into broccoli."
    ))
    assert pipeline.vector_store.queries[0].endswith("composted manure application records")
    assert "composted manure application records" not in pipeline.llm.calls[0]["prompt"]


def test_introduced_stock_question_expands_retrieval_only():
    results = [doc("5.1.6 Introduced stock shall be quarantined before conversion.", 0.7)]
    pipeline = make_rag(results)
    asyncio.run(pipeline.query(
        "We're buying 30 steers from a conventional property — what quarantine applies?"
    ))
    assert pipeline.vector_store.queries[0].endswith(
        "introduced stock quarantine conversion period"
    )
    assert "introduced stock quarantine conversion period" not in pipeline.llm.calls[0]["prompt"]


def test_expansions_are_narrow():
    """Questions outside the supported intents are sent through untouched."""
    question = "How long does the transition to organic take for a mixed farm?"
    assert RAGPipeline._retrieval_query(question) == question


def test_expansions_do_not_double():
    query = RAGPipeline._retrieval_query(
        "The neighbour's spray drift hit my composted manure heap."
    )
    assert query.count("spray drift contamination records notify certifier") == 1
    assert query.count("composted manure application records") == 1


# ---------------------------------------------------------------------------
# Multi-turn carry-over (P4)
# ---------------------------------------------------------------------------

PRIOR = "How wide does the buffer zone need to be between my organic veg and the neighbour's wheat?"


def test_followup_carries_prior_question_into_retrieval_only():
    """A follow-up is meaningless alone; the prior user question rides along.

    Retrieval-only: the reader still sees the follow-up and the history as chat
    messages, never the prior question pasted into the prompt.
    """
    results = [doc("4.7.19 Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(results)
    history = [
        {"role": "user", "content": PRIOR},
        {"role": "assistant", "content": "Clause 4.7.19 covers buffer widths."},
    ]
    asyncio.run(pipeline.query("And if it drifts onto my crop, what do I do?", history=history))

    query = pipeline.vector_store.queries[0]
    assert query.startswith("And if it drifts onto my crop, what do I do?")
    assert PRIOR in query
    prompt = pipeline.llm.calls[0]["prompt"]
    assert PRIOR not in prompt
    assert pipeline.llm.calls[0]["history"] == history


def test_only_the_last_substantive_prior_question_is_carried():
    history = [
        {"role": "user", "content": "How wide is the buffer zone for my orchard?"},
        {"role": "assistant", "content": "Clause 4.7.19 covers it."},
        {"role": "user", "content": "What if he sprays again next week?"},
        {"role": "assistant", "content": "The same clause applies."},
    ]
    query = RAGPipeline._retrieval_query("Would I have to start again?", history)
    assert "What if he sprays again next week?" in query
    assert "How wide is the buffer zone for my orchard?" not in query


def test_short_question_counts_as_followup():
    history = [{"role": "user", "content": "What records do I need for my macadamias?"}]
    query = RAGPipeline._retrieval_query("What about receipts?", history)
    assert "What records do I need for my macadamias?" in query


def test_standalone_question_does_not_carry_history():
    question = (
        "We're setting up a mobile laying hen operation and want to run 2,000 birds "
        "on pasture — what range area and housing rules apply?"
    )
    history = [{"role": "user", "content": "What records do I need for my macadamias?"}]
    assert RAGPipeline._retrieval_query(question, history) == question


def test_without_history_a_followup_is_unchanged():
    assert RAGPipeline._retrieval_query("And what about records?") == "And what about records?"


def test_greetings_and_thanks_are_not_carried():
    history = [
        {"role": "user", "content": "Hi there, just found this bot."},
        {"role": "assistant", "content": "G'day! Ask me about the standards."},
        {"role": "user", "content": "Righto, thanks."},
        {"role": "assistant", "content": "No worries."},
    ]
    question = "And what about records?"
    assert RAGPipeline._retrieval_query(question, history) == question


def test_smalltalk_turn_does_not_carry_history():
    history = [{"role": "user", "content": "What records do I need for my macadamias?"}]
    assert RAGPipeline._retrieval_query("thanks for that", history) == "thanks for that"


def test_carried_prior_question_is_bounded():
    prior = "How do I " + "x" * 400
    query = RAGPipeline._retrieval_query(
        "And what records do I keep?", [{"role": "user", "content": prior}]
    )
    assert prior[:300] in query
    assert prior[:301] not in query


def test_stream_carries_prior_question_into_retrieval():
    results = [doc("4.7.19 Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(results)
    history = [{"role": "user", "content": PRIOR}]

    async def collect():
        return [json.loads(line) async for line in pipeline.query_stream(
            "And if it drifts onto my crop, what do I do?", history=history
        )]

    events = asyncio.run(collect())
    assert PRIOR in pipeline.vector_store.queries[0]
    assert PRIOR not in pipeline.llm.calls[0]["prompt"]
    assert events[-1]["done"] is True


def test_buffer_question_is_not_expanded():
    results = [doc("4.7.19 Buffer zones for broadacre are 15 metres.", 0.7)]
    pipeline = make_rag(results)
    asyncio.run(pipeline.query("What buffer zone width applies to broadacre cropping?"))
    assert pipeline.vector_store.queries[0] == "What buffer zone width applies to broadacre cropping?"
    # A refusal may trigger one broader-retrieval retry; the first query is the
    # one that must remain unexpanded.


def test_context_header_includes_source_edition_and_page():
    results = [doc("4.7.19 Buffer zones shall be no less than 15 metres.", 0.7, source="aco")]
    results[0]["metadata"].update(edition="2023", clause_numbers="4.7.19")
    pipeline = make_rag(results)
    asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    prompt = pipeline.llm.calls[0]["prompt"]
    assert "[Doc 1 | aco | 2023 | p3]" in prompt


def test_context_header_adds_a_clause_missing_from_the_text():
    """A clause that exists only in chunk metadata/header cannot ground an answer.

    The prompt still carries `clause 4.7.19` (the reader needs a copyable
    target), but the verifier only sees raw rule text, so the answer must be
    refused rather than accepted from the `[Doc 1 | ... | clause 4.7.19]` header.
    """
    results = [doc("Table row: broadacre buffer 15 metres.", 0.7, source="aco")]
    results[0]["metadata"].update(edition="2023", clause_numbers="4.7.19")
    pipeline = make_rag(results)
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    prompt = pipeline.llm.calls[0]["prompt"]
    assert "clause 4.7.19" in prompt
    assert result["verified"] is False
    assert result["refused"] is True
    assert "4.7.19" not in result["answer"]


def test_context_header_without_metadata_is_safe():
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.7)]
    results[0]["metadata"] = {}
    pipeline = make_rag(results)
    asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert "[Doc 1]" in pipeline.llm.calls[0]["prompt"]


def test_uncited_assertive_answer_is_refused():
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(results, rag_answer="Buffer zones are 15 metres.")
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert result["verified"] is False
    assert result["refused"] is True
    assert pipeline.llm.generate_calls == 2  # one retry, then refuse


def test_refusal_words_do_not_evade_the_gate():
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(
        results,
        rag_answer="I couldn't find that; please ask your certifier. Buffer zones are 15 metres.",
    )
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert result["refused"] is True


def test_not_covered_with_a_rule_quantity_is_not_exempt():
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(
        results,
        rag_answer="Not covered — as a guide, buffer zones are 15 metres.",
    )
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert result["verified"] is False
    assert result["refused"] is True


def test_not_covered_first_line_is_an_allowed_refusal():
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(
        results,
        rag_answer="Not covered — the excerpts do not state a buffer width. Please ask your certifier.",
    )
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert result["verified"] is True
    assert result["refused"] is None


def test_low_confidence_with_unsupported_citation_is_refused():
    results = [doc("Unrelated chunk.", 0.35)]
    pipeline = make_rag(results, rag_answer="Clause 9.9.9 requires 4 hectares.")
    result = asyncio.run(pipeline.query("Do I need a transition plan for certification?"))
    assert result["verified"] is False
    assert result["refused"] is True


def test_low_confidence_guidance_is_not_forced_to_cite():
    results = [doc("Unrelated chunk.", 0.35)]
    pipeline = make_rag(
        results,
        rag_answer="I couldn't find an exact rule covering that; please ask your certifier.",
    )
    result = asyncio.run(pipeline.query("Do I need a transition plan for certification?"))
    assert result["verified"] is True
    assert result["refused"] is None


def test_input_check_approved():
    results = [doc("4.1.2 Potassium permanganate is permitted as a sanitation treatment.", 0.62)]
    pipeline = make_rag(results, rag_answer="Clause 4.1.2: potassium permanganate is permitted as a sanitation treatment.")
    result = asyncio.run(
        pipeline.check_input_approval("Potassium permanganate", ["KMnO4"], "sanitation")
    )
    assert result["approved"] is True
    assert result["status"] == "Approved"


def test_input_check_rejected():
    # The quoted rule must carry >= 5 content tokens ("The use of rotenone is
    # prohibited under organic standards.") or the citation gate refuses it.
    results = [doc("4.2.1 The use of rotenone is prohibited under organic standards.", 0.6)]
    pipeline = make_rag(
        results,
        rag_answer="Clause 4.2.1: the use of rotenone is prohibited under organic standards.",
    )
    result = asyncio.run(
        pipeline.check_input_approval("Rotenone", ["rotenone"], "pest control")
    )
    assert result["approved"] is False
    assert result["status"] == "Not Approved"


def test_input_check_uncertain():
    results = [doc("The standards mention general pest control principles.", 0.55)]
    pipeline = make_rag(results)
    result = asyncio.run(
        pipeline.check_input_approval("Mystery product", ["x"], "crop_production")
    )
    assert result["status"] == "Uncertain - Review Required"


# ---------------------------------------------------------------------------
# Country routing
# ---------------------------------------------------------------------------

from app.data.manifest import CountryManifest, ManifestSource


def nz_manifest():
    return CountryManifest(
        country="nz",
        name="New Zealand",
        language="en",
        sources=[
            ManifestSource(id="biogro", name="BioGro NZ Standard", edition="2024"),
            ManifestSource(id="biogro", name="BioGro NZ Standard", edition="2020", status="superseded"),
        ],
    )


def test_rag_prompt_includes_country_and_active_editions():
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(results, country="nz", manifest=nz_manifest())
    asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    prompt = pipeline.llm.calls[0]["prompt"]
    assert "New Zealand (NZ)" in prompt
    assert "BioGro NZ Standard, Edition 2024" in prompt
    assert "Edition 2020" not in prompt  # superseded edition excluded


def test_country_label_without_manifest():
    pipeline = make_rag([], country="zz")
    assert pipeline.country_label == "ZZ"
    assert "country code zz" in pipeline._standards_block()


def test_per_country_threshold_override():
    results = [doc("Marginally relevant chunk.", 0.55)]
    manifest = CountryManifest(
        country="nz", name="New Zealand", relevance_threshold=0.60, sources=[]
    )
    pipeline = make_rag(results, country="nz", manifest=manifest)
    assert pipeline.relevance_threshold == 0.60
    # 0.55 < 0.60 → below-threshold compliance still reaches the model, but
    # flagged as a weaker match (low-confidence note)
    result = asyncio.run(pipeline.query("What are the buffer zone rules?"))
    assert len(result["sources"]) == 1
    assert "weaker match" in pipeline.llm.calls[0]["prompt"]


def test_language_instruction_for_non_english():
    manifest = CountryManifest(country="de", name="Germany", language="de", sources=[])
    pipeline = make_rag([], country="de", manifest=manifest)
    assert "Answer in de." in pipeline._language_instruction()
    assert "Answer in en." not in pipeline._language_instruction()


def test_default_threshold_used_without_manifest():
    pipeline = make_rag([])
    assert pipeline.relevance_threshold == pipeline_mod.RELEVANCE_THRESHOLD


def test_greeting_with_certification_keyword_is_conversational():
    results = [doc("4.7.19 Buffer zones for broadacre are 15 metres.", 0.7)]
    pipeline = make_rag(results)
    result = asyncio.run(
        pipeline.query("Hi there — can you help me with organic certification?")
    )
    assert result["sources"] == []
    assert "not covered" not in result["answer"].lower()
    assert pipeline.vector_store.queries == []


def test_greeting_with_organic_keyword_is_conversational():
    results = [doc("4.7.19 Buffer zones for broadacre are 15 metres.", 0.7)]
    pipeline = make_rag(results)
    result = asyncio.run(
        pipeline.query("Good morning! I've got a few questions about going organic.")
    )
    assert result["sources"] == []
    assert pipeline.vector_store.queries == []


def test_digital_records_followup_carries_prior_question():
    results = [doc("9.8.4 The following records are required: sales records and storage records.", 0.7)]
    pipeline = make_rag(results)
    history = [
        {"role": "user", "content": "What records do I need for organic macadamias?"},
        {"role": "assistant", "content": "Clause 9.8.4 lists the required records."},
    ]
    asyncio.run(
        pipeline.query(
            "Do digital photos of harvest bins and delivery dockets count, or does it have to be paper?",
            history=history,
        )
    )
    assert pipeline.vector_store.queries
    assert "What records do I need for organic macadamias?" in pipeline.vector_store.queries[0]


def test_authority_does_not_swallow_input_approval():
    results = [doc("4.2.1 Copper may be used as a restricted input with limits.", 0.7)]
    pipeline = make_rag(results)
    asyncio.run(pipeline.query("Can you approve the use of copper sulfate on my orchard?"))
    assert pipeline.vector_store.queries
    assert pipeline.llm.calls[0]["prompt"] != pipeline._authority_prompt(
        "Can you approve the use of copper sulfate on my orchard?"
    )


def test_social_prefix_does_not_swallow_compliance_question():
    results = [doc("4.2.1 Copper may be used as a restricted input with limits.", 0.7)]
    pipeline = make_rag(results)
    asyncio.run(pipeline.query("OK, what's the copper limit per hectare?"))
    assert pipeline.vector_store.queries
    assert pipeline.llm.calls[0]["prompt"] != pipeline._conversational_prompt(
        "OK, what's the copper limit per hectare?"
    )


def test_greeting_prefix_does_not_swallow_neem_question():
    results = [doc("Neem extract R is listed under Botanical pesticides with restrictions.", 0.7)]
    pipeline = make_rag(results)
    asyncio.run(pipeline.query("Cool — so is neem allowed on my certified crop?"))
    assert pipeline.vector_store.queries


def test_not_covered_with_assertive_rule_is_refused():
    results = [doc("Buffer zones shall be no less than 15 metres.", 0.7)]
    pipeline = make_rag(
        results,
        rag_answer="Not covered — copper is prohibited as a herbicide under the standard.",
    )
    result = asyncio.run(pipeline.query("How wide should a buffer zone be?"))
    assert result["verified"] is False
    assert result["refused"] is True


def test_low_confidence_with_assertive_rule_is_refused():
    results = [doc("Unrelated chunk.", 0.35)]
    pipeline = make_rag(results, rag_answer="You must keep records for five years.")
    result = asyncio.run(pipeline.query("Do I need a transition plan for certification?"))
    assert result["verified"] is False
    assert result["refused"] is True


def test_small_farm_certification_false_premise_is_rejected():
    results = [doc("4.6.2 A 4 hectare biodiversity waiver exists.", 0.7)]
    pipeline = make_rag(results)
    result = asyncio.run(
        pipeline.query("I heard farms under 4 hectares don't need organic certification, true?")
    )
    assert result["sources"] == []
    assert "isn't supported" in result["answer"].lower()
    assert "no small-farm exemption" in result["answer"].lower()
    assert pipeline.vector_store.queries == []


def test_appeal_and_standard_name_route_to_rag():
    results = [doc("3.3.10 Appeals are to be processed based on an application in writing.", 0.7)]
    pipeline = make_rag(results)
    asyncio.run(pipeline.query("What do I need to provide for an appeal to be processed?"))
    assert pipeline.vector_store.queries
    pipeline = make_rag([doc("1.2 NASAA stands for National Association for Sustainable Agriculture Australia.", 0.7)])
    asyncio.run(pipeline.query("What does the acronym NASAA stand for?"))
    assert pipeline.vector_store.queries
