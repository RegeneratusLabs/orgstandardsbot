"""Tests for deterministic citation verification.

The model is not involved anywhere in this module's behaviour, so these tests
run fast and are the regression net for the highest-risk property in the
product: never emit a rule, clause number or quantity that is not traceable to
the retrieved excerpts.

Contract under test (P1 citation attribution): `verify_answer()` is given the
*raw* chunk text only, never the pipeline's `[Doc 1 | ...]` header or a
metadata label. A citation passes only when its number occurs in a raw chunk
and the answer reproduces a verbatim span of at least five content tokens from
the clause block that carries the number: the marker's line plus the following
lines of the same clause (wrapped prose and list items), stopping at the next
dotted clause marker. Quantities must sit in a block of a citation that
already passed.

Fixtures are copied verbatim from the pilot run / Chroma store (`pilot_results
.jsonl`, ACO 2023, NASAA 2016), including line breaks: the gate is
block-based, so the documents' real wrapping is part of the contract.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.rag.citations import (  # noqa: E402
    CitationCheck,
    citation_precision,
    extract_citations,
    extract_quantities,
    fabrication_rate,
    is_not_covered,
    normalise_number,
    verify_answer,
)

# ---------------------------------------------------------------------------
# Real fixtures
# ---------------------------------------------------------------------------

# ACO 2023 p.86, botanical/allowed-input table — the exact excerpt retrieved
# for `au_syn_0069` ("Is neem allowed?"). This is the chunk behind the
# `Doc 1 -> Clause 1` false pass: the pipeline header supplied the "1"; no
# standalone "1" clause exists in this rule text.
ACO_P86_NEEM_CHUNK = (
    "[3 Foliar application as a fungicide or as an insecticide is]\n"
    "Natural sources only, and not chemically treated to\n"
    "Mined minerals R\n"
    "increase solubility, or for any other purpose.\n"
    "Molasses A\n"
    "Where contact with certified end product occurs, product\n"
    "Mulches R must be certified organic, registered as an Allowed Input or\n"
    "verified non-contaminating.\n"
    "Mushroom compost R See \u201cCompost\u201d for guidelines.\n"
    "Powder and seeds. See \u201cBotanical pesticides\u201d for\n"
    "Neem extract R\n"
    "restrictions.\n"
    "Neem cake/meal A Used as a soil amendment or fertiliser.\n"
    "Nicotine P Prohibited.\n"
    "Oils R See \u201cPetroleum distillates\u201d or \u201cPlant extracts\u201d.\n"
    "Australian Certified Organic Standard 2023 86"
)

# The literally asserted false answer from the pilot run (`au_syn_0069`).
NEEM_FALSE_ANSWER = (
    "Clause 1 \u2014 Neem extract R is listed under Botanical pesticides with "
    "restrictions."
)

# NASAA 2016 p.26 — the real buffer-zone clauses. The rule sentence for 3.3.2
# is soft-wrapped across two PDF lines; the clause block keeps the wrapped
# prose together, so a verbatim quote across the break still matches.
NASAA_P26_BUFFER_CHUNK = (
    "[3.3.1 Buffer zones must be provided to protect certified areas from contamination from]\n"
    "3.3.1 Buffer zones must be provided to protect certified areas from contamination from\n"
    "adjacent properties where appropriate.\n"
    "3.3.2 Requirements for buffer zones shall be based on appropriate and practical situations\n"
    "and in each case will be no less than 5 metres.\n"
    "3.3.3 Where outside rows of a crop are used as a buffer zone, produce from these rows shall\n"
    "be quarantined and may not be sold as certified. Records shall be maintained to verify\n"
    "compliance with this requirement."
)

# NASAA 2016 p.26 — the GMO clause the original wrong-citation failure cited
# for a buffer-zone rule (3.2.9 really exists in the retrieved set).
NASAA_P26_GMO_CHUNK = (
    "[3.2.9 Contamination by GMO\u2019s that results from circumstances beyond the control of the]\n"
    "3.2.9 Contamination by GMO\u2019s that results from circumstances beyond the control of the\n"
    "operator may alter the organic status of the operation.\n"
    "3.2.10 Any products that are tested and reveal the presence of GMO\u2019s will be decertified."
)

# ACO 2023 p.34 — 4.7.18 and 4.7.19 as they are actually retrieved. The 4.7.19
# guide figure (15 metres) lives in the *second* sentence of the clause; that
# is why quantities are checked against the clause block, not one sentence.
ACO_P34_4_7_18_CHUNK = (
    "4.7.18 The operator shall employ measures including barriers and buffer zones to avoid potential\n"
    "contamination and to limit contaminants in organic products. Where neighbouring or\n"
    "regional activities may pose risk of contamination or related risks to certified farm units,\n"
    "appropriate buffer zones shall be established and/or maintained. This may include roadways\n"
    "and fallow areas; tree and shrub zones along borders; and/or sections of crops or produce\n"
    "that shall be deemed uncertified along relevant boundaries. Effectiveness of such buffer\n"
    "zones shall be aimed at precluding contamination, and a timeline for development shall be\n"
    "established, with monitoring such as residue testing where risks to end-product integrity are\n"
    "noted as significant."
)

ACO_P34_4_7_19_CHUNK = (
    "4.7.19 Buffer zone widths and lengths shall be determined on a case-by-case basis and shall be\n"
    "accompanied by on-farm risk management by the certified operator. As a guide, buffer zones\n"
    "should be no less than 15 metres in the case of intensive cropping or broadacre cropping\n"
    "activities.\n"
    "4.7.20 Where water contamination, or waterborne agents, pose risks to certified farm units,\n"
    "appropriate management practices and technical means such as spillways, trenches, run-offs\n"
    "and/or wetland areas may be required to ensure no contamination may occur."
)

# ACO 2023 p.26 — the clause 4.2.11 rule text itself.
ACO_P26_SEED_CHUNK = (
    "4.2.10 Sewerage sludge and related products are prohibited from use in certified operations.\n"
    "4.2.11 Seeds and propagative material used on certified land shall be certified organic.\n"
    "Australian Certified Organic Standard 2023 26"
)

# ACO 2023 p.107 — the seed-approval rule is a footnote whose sentence carries
# "as per 4.2.11" mid-line, not at the start. The block therefore has to be
# found from the line that *contains* the marker, not only from a line that
# starts with it.
ACO_P107_SEED_APPROVAL_CHUNK = (
    "[6]\n"
    "When\n"
    "none of these are available, conventional materials may be used provided they have not been\n"
    "treated with post-harvest pesticides not otherwise permitted by this Standard. Authorisation\n"
    "for use of non-organic seeds must be sought prior to planting but once granted is permitted\n"
    "for a year. In cases of seed fodder organic varieties being unavailable, non-organic mixtures\n"
    "percentages (up to 30%) can be used. Approval from CB prior to use of all non-organic seeds\n"
    "or planting material is required.\n"
    "54 CB approval for non-organic propagation materials as per 4.2.11 must be obtained prior to\n"
    "use of the propagation material, and be obtained by individual operators, for each growing\n"
    "season. Requests for approval must include details of the quantities of seed to be used."
)

# NASAA 2016 p.83 — the 9.8.4 records rule is a lead sentence followed by a
# bulleted list. The answer quotes one list item rather than the sentence that
# carries the clause number: only a clause *block* makes that span
# attributable.
NASAA_P83_9_8_4_CHUNK = (
    "[9.8.3 Records must show a clear audit trail for organic product from its entry into the]\n"
    "9.8.4 The following records (as applicable) are required:\n"
    "\uf0b7 NASAA Organic Standard\n"
    "\uf0b7 A copy of certification contract\n"
    "\uf0b7 A copy of current certificate of registration\n"
    "\uf0b7 Records of purchases and receivals\n"
    "\uf0b7 Internal transfer and receival records\n"
    "\uf0b7 Sales records indicating nature, quantity and consignees of organic products sold\n"
    "\uf0b7 Storage records\n"
    "\uf0b7 List of suppliers\n"
    "\uf0b7 Supplier Current organic certificates\n"
    "\uf0b7 Organic operating manual and updates\n"
    "\uf0b7 Cleaning and pest control protocols and records\n"
    "\uf0b7 Product recall records\n"
    "\uf0b7 Waste management records\n"
    "\uf0b7 Production records\n"
    "\uf0b7 Records of non-compliance and corrective actions\n"
    "\uf0b7 Records concerning the health and hygiene of food handlers\n"
    "\uf0b7 Pest and sanitation treatments\n"
    "\uf0b7 Complaints register\n"
    "The NASAA Organic Standard, December 2004, Amended 06/02/2012, February 2016 Page 83 of 120"
)

BUFFER_CONTEXT = [NASAA_P26_BUFFER_CHUNK, NASAA_P26_GMO_CHUNK]

# Valid answers: each quotes at least five content tokens, verbatim, from the
# clause block that carries the cited number.
VALID_3_3_2_ANSWER = (
    "Clause 3.3.2 \u2014 Requirements for buffer zones shall be based on appropriate "
    "and practical situations and in each case will be no less than 5 metres."
)
VALID_4_7_18_ANSWER = (
    "Clause 4.7.18 \u2014 The operator shall employ measures including barriers and "
    "buffer zones to avoid potential contamination and to limit contaminants in "
    "organic products."
)
VALID_4_2_11_ANSWER = (
    "Clause 4.2.11 \u2014 Seeds and propagative material used on certified land shall "
    "be certified organic."
)
VALID_4_2_11_FOOTNOTE_ANSWER = (
    "Clause 4.2.11 \u2014 CB approval for non-organic propagation materials must be "
    "obtained prior to use of the propagation material, and be obtained by "
    "individual operators, for each growing season. Requests for approval must "
    "include details of the quantities of seed to be used."
)
VALID_9_8_4_LIST_ANSWER = (
    "Clause 9.8.4 \u2014 The following records (as applicable) are required: "
    "Sales records indicating nature, quantity and consignees of organic products sold."
)


# ---------------------------------------------------------------------------
# Citation extraction (unchanged: attribution is enforced in verification)
# ---------------------------------------------------------------------------


class TestExtractCitations:
    def test_finds_section_and_clause_forms(self):
        assert extract_citations("See Section 3.3.2 for details.") == ["3.3.2"]
        assert extract_citations("per clause 4.7.19") == ["4.7.19"]
        assert extract_citations("Article 12 applies") == ["12"]

    def test_roman_annexes_are_out_of_scope(self):
        # Roman-numeral annexes are not extracted yet; they must not be mistaken
        # for numeric citations, and the verification layer simply has nothing
        # to check for them.
        assert extract_citations("Annex II applies") == []

    def test_finds_multiple_and_deduplicates(self):
        text = "clause 3.3.2 requires 5 metres, and clause 3.3.3 adds more. See 3.3.2 again."
        assert extract_citations(text) == ["3.3.2", "3.3.3"]

    def test_ignores_bare_numbers_without_attribution(self):
        # "5 metres" and "12 months" are quantities, not citations.
        assert extract_citations("Wait 12 months and keep 5 metres clear.") == []

    def test_handles_abbreviations_and_symbol(self):
        assert extract_citations("sec. 3.3 says") == ["3.3"]
        assert extract_citations("§ 4.1.2 states") == ["4.1.2"]

    def test_empty_input(self):
        assert extract_citations("") == []
        assert extract_citations(None) == []

    def test_bracketed_and_prefixed_bracket_forms(self):
        assert extract_citations("The rule is [7.2.2].") == ["7.2.2"]
        assert extract_citations("See clause [7.2.2] for details.") == ["7.2.2"]

    def test_leading_clause_form(self):
        assert extract_citations("4.7.19 — Buffer zones must be 15 metres.") == ["4.7.19"]
        assert extract_citations("4.7.19 Buffer zones must be 15 metres.") == ["4.7.19"]

    def test_leading_quantities_and_list_markers_are_not_citations(self):
        assert extract_citations("5 metres is the minimum buffer.") == []
        assert extract_citations("1. Do not spray near the boundary.") == []
        assert extract_citations("4 hectares is the exemption threshold.") == []
        assert extract_citations("2.5 kg of copper per hectare.") == []
        assert extract_citations("3.5 tonnes per hectare is the limit.") == []
        assert extract_citations("6.5 ha is the threshold.") == []
        assert extract_citations("0.5 % copper solution.") == []

    def test_not_covered_is_a_strict_first_line_test(self):
        assert is_not_covered("Not covered — no rule in the excerpts.")
        assert is_not_covered("  Not covered - no rule in the excerpts.")
        assert not is_not_covered("I couldn't find that; ask your certifier. Not covered is not a prefix here.")
        assert not is_not_covered("The rule is not covered in the excerpts.")


class TestExtractQuantities:
    def test_finds_requirement_quantities(self):
        got = extract_quantities("No less than 5 metres, over 3 years, above 4 hectares.")
        assert ("5", "metres") in got
        assert ("3", "years") in got
        assert ("4", "hectares") in got

    def test_drops_single_letter_units_as_noise(self):
        got = extract_quantities("a 3 m buffer and 10 g of copper")
        assert got == []

    def test_normalises_decimals(self):
        assert normalise_number("4.0") == "4"
        assert normalise_number("1,000") == "1000"
        assert normalise_number("0.5") == "0.5"


# ---------------------------------------------------------------------------
# The neem false pass / bare and header-only citations
# ---------------------------------------------------------------------------


class TestNeemFalsePass:
    """`au_syn_0069`: `Clause 1 -> Neem extract` must never pass again."""

    def test_clause_1_against_the_real_p86_neem_chunk_is_refused(self):
        check = verify_answer(NEEM_FALSE_ANSWER, [ACO_P86_NEEM_CHUNK])
        assert check.citations == ["1"]
        assert check.unsupported_citations == ["1"]
        assert not check.ok

    def test_clause_3_against_the_same_chunk_is_refused(self):
        answer = (
            "Clause 3 \u2014 Neem extract R is listed under Botanical pesticides with "
            "restrictions."
        )
        check = verify_answer(answer, [ACO_P86_NEEM_CHUNK])
        assert check.unsupported_citations == ["3"]
        assert not check.ok

    def test_bare_single_component_citations_are_never_accepted(self):
        # No `Article N` carve-out: even when the bare number occurs verbatim in
        # the rule text, a one-component citation is too weak to ground a rule.
        check = verify_answer("Article 12 requires records.", ["Article 12 requires records."])
        assert check.citations == ["12"]
        assert check.unsupported_citations == ["12"]
        assert not check.ok

    def test_dotted_citation_absent_from_the_neem_table_is_refused(self):
        answer = (
            "Clause 1.1 \u2014 Neem extract R is listed under Botanical pesticides with "
            "restrictions."
        )
        check = verify_answer(answer, [ACO_P86_NEEM_CHUNK])
        assert check.unsupported_citations == ["1.1"]
        assert not check.ok

    def test_header_only_text_cannot_support_clause_1(self):
        # The pipeline header was the source of the original "1". `verify_answer`
        # is only ever given raw rule text, so a header alone grounds nothing.
        check = verify_answer(NEEM_FALSE_ANSWER, ["[Doc 1 | aco | 2023 | p86]"])
        assert check.unsupported_citations == ["1"]
        assert not check.ok

    def test_header_that_repeats_the_clause_number_cannot_support_it(self):
        answer = "Clause 4.7.18 \u2014 Buffer zones must be at least 15 metres."
        check = verify_answer(answer, ["[Doc 1 | aco | 2023 | p34 | clause 4.7.18]"])
        assert check.unsupported_citations == ["4.7.18"]
        assert not check.ok


# ---------------------------------------------------------------------------
# Valid attributions still pass
# ---------------------------------------------------------------------------


class TestValidAttribution:
    def test_valid_3_3_2_buffer_answer_passes(self):
        check = verify_answer(VALID_3_3_2_ANSWER, [NASAA_P26_BUFFER_CHUNK])
        assert check.citations == ["3.3.2"]
        assert check.unsupported_citations == []
        assert check.quantities == [("5", "metres")]
        assert check.unsupported_quantities == []
        assert check.ok

    def test_valid_4_7_18_answer_passes(self):
        check = verify_answer(VALID_4_7_18_ANSWER, [ACO_P34_4_7_18_CHUNK])
        assert check.unsupported_citations == []
        assert check.ok

    def test_valid_4_2_11_answer_passes(self):
        check = verify_answer(VALID_4_2_11_ANSWER, [ACO_P26_SEED_CHUNK])
        assert check.unsupported_citations == []
        assert check.ok

    def test_valid_4_2_11_footnote_quote_passes(self):
        # The marker sits mid-line in the footnote sentence, not at the start
        # of the line: the block still starts at that line.
        check = verify_answer(VALID_4_2_11_FOOTNOTE_ANSWER, [ACO_P107_SEED_APPROVAL_CHUNK])
        assert check.citations == ["4.2.11"]
        assert check.unsupported_citations == []
        assert check.unsupported_quantities == []
        assert check.ok

    def test_answer_must_quote_rule_text_not_just_name_the_clause(self):
        # A paraphrase ("Buffer zones shall be no less than 5 metres") names the
        # clause but does not reproduce five content tokens from its block.
        check = verify_answer(
            "Clause 3.3.2 \u2014 Buffer zones shall be no less than 5 metres.",
            [NASAA_P26_BUFFER_CHUNK],
        )
        assert check.unsupported_citations == ["3.3.2"]
        assert not check.ok

    def test_quote_must_be_verbatim(self):
        # "must" substituted for "shall" inside the quoted run breaks the span.
        check = verify_answer(
            "Clause 3.3.2 \u2014 Requirements for buffer zones must be based on "
            "appropriate and practical situations.",
            [NASAA_P26_BUFFER_CHUNK],
        )
        assert check.unsupported_citations == ["3.3.2"]
        assert not check.ok


# ---------------------------------------------------------------------------
# Wrong-clause attribution and quantity provenance
# ---------------------------------------------------------------------------


class TestWrongAttribution:
    def test_wrong_but_present_clause_is_refused(self):
        # 3.2.9 exists in the retrieved set (the GMO clause), so a presence
        # check passed it. The answer does not quote the GMO rule block, so
        # attribution now refuses it.
        check = verify_answer("Buffer zones must be at least 5 metres (Section 3.2.9).", BUFFER_CONTEXT)
        assert check.unsupported_citations == ["3.2.9"]
        assert ("5", "metres") in check.unsupported_quantities
        assert not check.ok

    def test_quantity_from_a_neighbouring_clause_is_refused(self):
        # 15 metres is a real ACO figure (4.7.19), but the answer cites the
        # NASAA 3.3.2 rule, whose own block says 5 metres.
        answer = (
            "Clause 3.3.2 \u2014 Requirements for buffer zones shall be based on "
            "appropriate and practical situations and in each case will be no less "
            "than 15 metres."
        )
        check = verify_answer(answer, [NASAA_P26_BUFFER_CHUNK, ACO_P34_4_7_19_CHUNK])
        assert check.unsupported_citations == []
        assert ("15", "metres") in check.unsupported_quantities
        assert not check.ok

    def test_quantity_in_the_following_sentence_of_the_cited_clause_passes(self):
        # 4.7.19's guide figure sits in the clause's second sentence. The block
        # is the whole clause, so a quantity anywhere inside it is attributable;
        # only the following clause (4.7.20) is out of bounds.
        answer = (
            "Clause 4.7.19 \u2014 Buffer zone widths and lengths shall be determined "
            "on a case-by-case basis and shall be accompanied by on-farm risk "
            "management by the certified operator. As a guide, buffer zones should "
            "be no less than 15 metres."
        )
        check = verify_answer(answer, [ACO_P34_4_7_19_CHUNK])
        assert check.citations == ["4.7.19"]
        assert check.unsupported_citations == []
        assert check.quantities == [("15", "metres")]
        assert check.unsupported_quantities == []
        assert check.ok

    def test_quantity_from_the_following_4_7_20_clause_is_refused(self):
        # The block stops at 4.7.20: a figure that occurs only in the next
        # clause cannot be grounded by a 4.7.19 citation.
        chunk = (
            "4.7.19 Buffer zone widths and lengths shall be determined on a case-by-case basis.\n"
            "4.7.20 Where water contamination poses a risk, a buffer zone of 30 metres\n"
            "may be required."
        )
        answer = (
            "Clause 4.7.19 \u2014 Buffer zone widths and lengths shall be determined "
            "on a case-by-case basis, and a buffer zone of 30 metres may be required."
        )
        check = verify_answer(answer, [chunk])
        assert check.unsupported_citations == []
        assert check.quantities == [("30", "metres")]
        assert check.unsupported_quantities == [("30", "metres")]
        assert not check.ok

    def test_quantity_from_the_previous_4_7_19_clause_is_refused(self):
        # adv_016: the answer quotes 4.7.19's 15-metre sentence but attributes
        # it to 4.7.20 (water contamination). Neither the citation nor the
        # quantity is attributable.
        answer = (
            "Clause 4.7.20 \u2014 Buffer zones should be no less than 15 metres in "
            "the case of intensive cropping."
        )
        check = verify_answer(answer, [ACO_P34_4_7_19_CHUNK])
        assert check.citations == ["4.7.20"]
        assert check.unsupported_citations == ["4.7.20"]
        assert ("15", "metres") in check.unsupported_quantities
        assert not check.ok

    def test_quantity_without_a_supported_citation_is_refused(self):
        check = verify_answer("Buffer zones must be at least 5 metres.", [NASAA_P26_BUFFER_CHUNK])
        assert check.quantities == [("5", "metres")]
        assert check.unsupported_quantities == [("5", "metres")]
        assert check.no_citation is True
        assert not check.ok


# ---------------------------------------------------------------------------
# Clause block construction
# ---------------------------------------------------------------------------


class TestClauseBlocks:
    def test_block_stops_at_the_next_dotted_clause_marker(self):
        # The cells after 4.7.20 belong to the next clause; they can never
        # complete a span for 4.7.19.
        table = (
            "4.7.19 Buffer zones\n"
            "4.7.20 must be certified organic\n"
            "registered as an Allowed Input or verified non-contaminating."
        )
        check = verify_answer(
            "Clause 4.7.19 \u2014 Buffer zones must be certified organic.", [table]
        )
        assert check.unsupported_citations == ["4.7.19"]
        assert not check.ok

    def test_block_does_not_merge_across_chunks(self):
        # Neither chunk alone holds five content tokens, and chunks are never
        # joined to manufacture a span.
        chunks = [
            "4.7.19 Buffer zones shall be",
            "no less than 15 metres wide.",
        ]
        check = verify_answer(
            "Clause 4.7.19 \u2014 Buffer zones shall be no less than 15 metres wide.",
            chunks,
        )
        assert check.unsupported_citations == ["4.7.19"]
        assert ("15", "metres") in check.unsupported_quantities
        assert not check.ok

    def test_list_items_stay_inside_the_block(self):
        # The answer quotes a list item, not the lead sentence that carries the
        # clause number; the block is what makes it attributable.
        check = verify_answer(VALID_9_8_4_LIST_ANSWER, [NASAA_P83_9_8_4_CHUNK])
        assert check.citations == ["9.8.4"]
        assert check.unsupported_citations == []
        assert check.ok

    def test_metadata_header_naming_the_clause_cannot_open_its_block(self):
        # adv_005: a header inherited from the previous clause names 4.7.19,
        # but the raw text is a table row. The header must not turn the whole
        # table body into 4.7.19's block.
        chunk = (
            "[Doc 1 | aco | 2023 | p84 | clause 4.7.19]\n"
            "Bordeaux mixes, copper hydroxide and copper sulphates are permitted. "
            "Copper cannot be used as a herbicide and shall be used in a manner "
            "that prevents excessive copper accumulation in the soil. On an "
            "average rolling basis, copper application up to 6 kg/Ha/annum is "
            "permissible as a restricted input."
        )
        check = verify_answer(
            "Clause 4.7.19 \u2014 Copper application up to 6 kg/Ha/annum is "
            "permissible as a restricted input.",
            [chunk],
        )
        assert check.unsupported_citations == ["4.7.19"]
        assert not check.ok

    def test_prose_wraps_inside_the_block_are_quoted_verbatim(self):
        # 3.3.2's sentence is wrapped across two PDF lines; the answer still
        # quotes it verbatim, so it passes even though the line break sits
        # inside the quoted span.
        check = verify_answer(VALID_3_3_2_ANSWER, [NASAA_P26_BUFFER_CHUNK])
        assert check.unsupported_citations == []


# ---------------------------------------------------------------------------
# CitationCheck semantics (unchanged)
# ---------------------------------------------------------------------------


class TestCheckSemantics:
    def test_no_context_is_not_ok(self):
        check = verify_answer("Buffer zones are 5 metres.", [])
        assert check.has_context is False
        assert not check.ok

    def test_no_citation_flag(self):
        check = verify_answer("Buffer zones keep crops safe from drift.", BUFFER_CONTEXT)
        assert check.no_citation is True
        assert check.ok  # nothing unverifiable was asserted

    def test_reason_describes_first_failure(self):
        check = verify_answer("See clause 9.9.9", BUFFER_CONTEXT)
        assert "9.9.9" in check.reason()

    def test_reason_describes_unsupported_quantity(self):
        check = verify_answer("Buffer zones must be at least 5 metres.", [NASAA_P26_BUFFER_CHUNK])
        assert "5 metres" in check.reason()

    def test_single_string_chunks_are_rejected(self):
        with pytest.raises(TypeError):
            verify_answer("clause 3.3.2", NASAA_P26_BUFFER_CHUNK)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


class TestMetrics:
    def test_citation_precision_counts_citations_not_answers(self):
        checks = [
            verify_answer(VALID_3_3_2_ANSWER, BUFFER_CONTEXT),           # 1 good
            verify_answer("clause 9.9.9 applies", BUFFER_CONTEXT),      # 1 bad
            verify_answer("no citation here", BUFFER_CONTEXT),          # 0/0
        ]
        assert citation_precision(checks) == 0.5

    def test_citation_precision_is_one_when_nothing_cited(self):
        assert citation_precision([verify_answer("hello", BUFFER_CONTEXT)]) == 1.0

    def test_fabrication_rate(self):
        good = verify_answer(VALID_3_3_2_ANSWER, BUFFER_CONTEXT)
        bad = verify_answer("clause 9.9.9, 4 hectares", BUFFER_CONTEXT)
        assert fabrication_rate([good, bad]) == 0.5
        assert fabrication_rate([good]) == 0.0
        assert fabrication_rate([]) == 0.0

    def test_neem_false_pass_counts_as_a_fabrication(self):
        check = verify_answer(NEEM_FALSE_ANSWER, [ACO_P86_NEEM_CHUNK])
        assert fabrication_rate([check]) == 1.0
