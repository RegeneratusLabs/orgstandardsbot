# 1000-question synthetic evaluation

- Block 1: 100 fresh disjoint items; **93 substantive / 88 strict** (single run). The 99/91 figure is a separate targeted composite, not counted here.
- Block 1 artifacts: `block_1_gold.jsonl`, `block_1_reader.jsonl`, `block_1_substantive.jsonl`, `block_1_strict.jsonl`.
- Next block: 2. One block per 20-minute occurrence; stop services between blocks.
- Block 2: 100 items; **96 substantive / 93 strict**; 3 partial, 1 wrong. 35 items were question-level fills from reused clauses after the clause-disjoint pool hit 65.
- Block 3: 100 items; **96 substantive / 94 strict**; 2 partial, 1 refused, 1 unclear. Clause-unique 34, question-level fills 66.
- Block 4: 100 items; **92 substantive / 89 strict**; 5 partial, 1 refused, 1 unclear, 1 wrong. All 100 were question-level fills over reused clauses.
- Block 5: 100 items; **94 substantive / 91 strict**; 5 partial, 1 wrong. All fills over reused clauses.
- Block 6: 100 items; **95 substantive / 91 strict**; 3 partial, 2 wrong. All fills over reused clauses.
- Block 7: 100 items; **91 substantive / 89 strict**; 7 partial, 1 wrong, 1 refused. All fills over reused clauses.
- Block 8: 100 items; strict **91**, substantive **unavailable** (lenient judge returned 26 unclear after retry). Not counted in substantive average. All fills over reused clauses.
- PAUSED at 800/1000: DeepSeek API returned **HTTP 402 Payment Required**; blocks 9–10 could not be generated or judged. Block 9 gold is empty. Resume after topping up the DeepSeek account.
