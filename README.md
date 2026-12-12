# OrgStandardsBot × OpenBMB MiniCPM 🌱

[![OpenBMB MiniCPM](https://img.shields.io/badge/OpenBMB-MiniCPM5-2ea44f)](https://github.com/OpenBMB/MiniCPM)
[![Model license: Apache-2.0](https://img.shields.io/badge/model%20license-Apache--2.0-blue)](https://huggingface.co/openbmb/MiniCPM5-1B)
[![Code license: MIT](https://img.shields.io/badge/code%20license-MIT-yellow)](LICENSE)
[![Local-first](https://img.shields.io/badge/runtime-local--first-2ea44f)](#openbmb-stack-the-default-runtime)

**A local-first organic certification assistant built on OpenBMB MiniCPM.**

OrgStandardsBot is the compliance layer: Australian organic standards, clause-aware
chunking, hybrid retrieval, citation verification, refusal behaviour and the chat UI.
OpenBMB MiniCPM is the local intelligence layer: MiniCPM5-1B (default reader),
MiniCPM5-2B (stronger local option) and MiniCPM-Embedding-Light (retrieval).
The result is a small, self-hostable assistant that answers from the actual
NASAA, ACO and National Standard documents — with citations, not vibes.

| Layer | What it does |
|---|---|
| **MiniCPM5-1B / 2B** | Reads the retrieved clause and writes the answer. Stock model; no fine-tune required. |
| **MiniCPM-Embedding-Light** | Embeds questions and standards chunks for dense retrieval (1024-dim). |
| **OrgStandardsBot** | Standards corpus, clause-aware ingestion, dense+BM25 retrieval, citation gate, refusal path, UI and API. |
| **UltraRAG** | Optional OpenBMB-native pipeline expressing the same retrieval flow. |

Read the model card and deployment notes in [MINICPM.md](MINICPM.md). MiniCPM is
Apache-2.0; the application code is MIT; standards documents keep their own
licences (see [Data licensing](#data-licensing)).

## Quick Start

### Prerequisites

- Python 3.10+
- Node.js 18+
- Ollama for the default local MiniCPM reader — **no hosted API key required**
- Optional: any OpenAI-compatible provider if you want to swap the reader for evaluation

### 1. Clone and configure

```bash
git clone https://github.com/RegeneratusLabs/orgstandardsbot
cd orgstandardsbot/backend
cp .env.example .env
# The committed example defaults to the local OpenBMB stack.
```

**Default local reader — pull MiniCPM5-1B and build the Ollama model:**

```bash
ollama pull hf.co/openbmb/MiniCPM5-1B-GGUF
ollama create orgstandardsbot -f ../Modelfile
```

**Optional hosted readers** — any OpenAI-compatible API:

| Provider | Base URL | Model example |
|----------|----------|---------------|
| DeepSeek (OpenCode Go) | `https://opencode.ai/zen/go/v1` | `deepseek-v4-flash` |
| DeepSeek (direct) | `https://api.deepseek.com/v1` | `deepseek-chat` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| Ollama (local, free) | `http://localhost:11434/v1` | `qwen2.5:0.5b` |
| LM Studio (local) | `http://localhost:1234/v1` | `local-model` |

> **No hosted key:** the default is MiniCPM5-1B through Ollama. If you want a smaller test model, pull any Ollama model and set `LLM_MODEL`; quality will differ. See [SETUP.md](SETUP.md).

### 2. Install backend

```bash
pip install -r requirements.txt
cd ..
```

### 3. Download standards documents

```bash
python scripts/download_docs.py
```

Downloads + sha256-verifies each installed country's standards (see the manifest in `data/<cc>/manifest.json`).

Or manually place PDFs in `data/au/nasaa/`, `data/au/aco/`, `data/au/national/`

### 4. Ingest documents into the vector store

```bash
python scripts/ingest.py             # every installed country
python scripts/ingest.py --country au
```

### 5. Start the app

```bash
./start.sh
```

Or start services separately:

```bash
# Terminal 1 — backend
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8080

# Terminal 2 — frontend
cd frontend
npm install
npm run dev
```

Visit **http://localhost:3000** and start asking questions.

## OpenBMB stack (the default runtime)

The project runs fully on the [OpenBMB](https://www.openbmb.cn) ecosystem —
no hosted LLM required:

- **Reader model** — [MiniCPM5-1B](https://huggingface.co/openbmb/MiniCPM5-1B)
  (Apache-2.0, 1B-class SOTA, hybrid thinking), stock, served locally through
  Ollama with the bot's template and stop tokens:
  `ollama create orgstandardsbot -f Modelfile`. Set
  `LLM_BASE_URL=http://localhost:11434/v1` + `LLM_MODEL=orgstandardsbot`.
  Any OpenAI-compatible provider also works — the model is swappable, the
  retrieval and citation layer is not.
- **Embeddings** — [MiniCPM-Embedding-Light](https://huggingface.co/openbmb/MiniCPM-Embedding-Light)
  (440M, 1024-dim, zh+en, dense+sparse): set `EMBEDDING_FAMILY=minicpm`
  and re-run `scripts/ingest.py`.
- **RAG framework** — [UltraRAG](https://github.com/OpenBMB/UltraRAG)
  (Apache-2.0, MCP-based): the same pipeline expressed as an UltraRAG
  experiment in [`ultrarag/`](ultrarag/README.md) with Milvus.

Any OpenAI-compatible API remains supported for evaluation (see
`backend/.env.example`), but the shipped default is the fully local
OpenBMB stack.

## Evaluation

| Directory | What it does |
|---|---|
| [`evals/`](evals/README.md) | **Human-adjudicated accuracy benchmark** (`make bench-build` / `bench-review` / `bench-score`) plus a self-assessment harness for regression tracking (silver baseline: AU recall@5 95.7%, gate accuracy 95% — model-labelled, see the caveats in the evals README) |
| [`ultrarag/`](ultrarag/README.md) | UltraRAG YAML pipeline (MiniCPM-Embedding-Light + MiniCPM5-1B + Milvus) |

## Multi-country support

The bot answers from **one country's standards per query** — each country is an isolated, versioned set of documents:

```
data/
├── au/
│   ├── manifest.json        # which standards, which editions, sha256 integrity
│   ├── nasaa/*.pdf          # one dir per standards body
│   ├── aco/*.pdf
│   └── national/*.pdf
├── nz/
│   └── manifest.json        # add countries as needed
└── vectorstore/             # one ChromaDB collection per country
```

**Adding a country** (CLI only — no admin UI):

```bash
python scripts/add_country.py --country nz --name "New Zealand"
# 1. edit data/nz/manifest.json — list each standards body + edition
# 2. set "license" + "redistribute" per source (see Data licensing below)
# 3. place PDFs under data/nz/<source-id>/  (or set "url" and re-run download_docs.py)
# 4. python scripts/update_hashes.py --country nz   # pin file hashes
# 5. python scripts/ingest.py --country nz
```

The country then appears in the chat UI's country selector automatically.

Design points:

- **Edition provenance** — every source declares `edition` + `status` (`active` / `superseded`). Superseded editions stay on disk but are excluded from retrieval, and answers cite the edition (e.g. "ACO Standard 2023, Section 4.7.19").
- **Integrity** — `download_docs.py` and `ingest.py` hard-fail on sha256 mismatch, so a silently changed PDF can't poison answers.
- **Per-country tuning** — each manifest can override `relevance_threshold` and `embedding_family` (e.g. `minicpm` for OpenBMB's multilingual MiniCPM-Embedding-Light, 1024-dim zh+en) without touching other countries.
- **Data licensing** — the code is MIT, but standards documents remain the copyright of their issuing bodies. Standards PDFs and generated HTML/vector stores are **never committed** to the repo (fetched at provisioning time from each body's official site). Each manifest source declares its `license` and whether this deployment may **redistribute** full copies (`redistribute: true`). Full-copy endpoints — `GET /api/documents/{country}/{source}/pdf`, `/html`, `/page/{page}` — return `403` unless a source declares redistribution rights (e.g. CC-BY, Crown/OGL, public domain). Retrieval and citation always work regardless. See the per-source flags in `data/*/manifest.json` and [SECURITY.md](SECURITY.md).

## How it works — RAG pipeline

1. You ask a question (e.g. "What are buffer zone requirements?") and pick a country (defaults to Australia)
2. The question is converted to a vector embedding using OpenBMB MiniCPM-Embedding-Light (`EMBEDDING_FAMILY=minicpm`, 1024-dim) — fully local
3. ChromaDB finds the most relevant chunks from that country's standards collection, fusing dense vector search with BM25 lexical search so rare exact terms ("urea", "sulphur", clause numbers) are not smoothed away. Documents are split along their own structure — section headings and numbered clauses are detected, clauses are never broken in half, and each chunk is prefixed with the section it belongs to, so the clause number the model needs is always present in the excerpt
4. Those excerpts are injected into the LLM prompt with source + edition citations. If the top match scores below the relevance threshold (0.40 default, per-country overridable), a low-confidence note is added so the model answers only if the excerpts genuinely cover the question
5. The reader model (MiniCPM5-1B, or any OpenAI-compatible model) answers from the retrieved context — and declines warmly with the closest related guidance if the context doesn't cover the question. Greetings/thanks/off-topic go to a conversational path. Multi-turn history (last few turns) is included so follow-ups resolve in context
6. **Every answer is then verified deterministically.** Each clause number and quantity the answer cites is checked against the retrieved excerpts; if anything is untraceable the answer is regenerated once with a stricter prompt, and failing that replaced with an honest refusal. See [ACCURACY.md](ACCURACY.md)
7. Answers stream in real-time with markdown formatting (bold, lists, code). Compliance answers are verified *before* the first token is sent, so an unverifiable rule is never streamed

> **On accuracy claims:** the model does not get the final say on its own
> citations. `backend/app/rag/citations.py` enforces traceability, and
> [ACCURACY.md](ACCURACY.md) states exactly what is proven, what is not, and
> why the existing eval numbers are regression baselines rather than evidence
> of real-world accuracy. Read it before quoting any figure.

## API

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/query` | POST | Ask a compliance question (non-streaming). Body: `{question, top_k?, country?}` |
| `/api/query/stream` | POST | Stream a response (reasoning + answer tokens) |
| `/api/input-check` | POST | Check if a product input is approved |
| `/api/status` | GET | System status + installed countries + editions |
| `/api/sources` | GET | Loaded document sources (per country) |
| `/api/documents` | GET | Document metadata (per country), incl. `license` + `redistributable` |
| `/api/documents/{country}/{source}/html` | GET | Full HTML rendering of a standard (403 unless source is `redistribute: true`) |
| `/api/documents/{country}/{source}/page/{page}` | GET | Single page HTML (403 unless `redistribute: true`) |
| `/api/documents/{country}/{source}/pdf` | GET | Original PDF (403 unless `redistribute: true`) |

### POST /api/query (streaming)

```json
{"type": "reasoning", "content": "Thinking about the question..."}
{"type": "content", "content": "Section 4.1.2 states that buffer zones..."}
{"done": true}
```

## Configuration

Set these in `backend/.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_API_KEY` | — | Your LLM provider API key |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | API endpoint |
| `LLM_MODEL` | `deepseek-chat` | Model name |
| `PORT` | `8080` | Backend server port |
| `THINKING_ENABLED` | `false` | Enable chain-of-thought reasoning |
| `THINKING_PARAM` | `off` | Send DeepSeek thinking param: `auto`/`force`/`off` (off for OpenBMB) |
| `DEFAULT_TEMPERATURE` | `0.2` | Lower = more factual |
| `DEFAULT_MAX_TOKENS` | `2048` | Max response length |
| `DEFAULT_COUNTRY` | `au` | Country queried when the client doesn't specify one |
| `EMBEDDING_FAMILY` | `minicpm` | `minicpm` (OpenBMB MiniCPM-Embedding-Light, default) or `all-minilm` |
| `HYBRID_RETRIEVAL` | `true` | Fuse dense search with BM25 lexical search (see [ACCURACY.md](ACCURACY.md)) |
| `HYBRID_POOL` | `20` | Candidates per retrieval signal before rank fusion |
| `RELEVANCE_THRESHOLD` | `0.40` | Relevance gate (below → low-confidence note); per-country override in each manifest |
| `API_TOKEN` | — | If set, requests require `Authorization: Bearer <token>` |
| `RATE_LIMIT_PER_MINUTE` | `30` | Max LLM queries per IP per minute (`0` = unlimited) |

## Project Structure

```
OrgStandardsBot/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI server (auth, rate limiting, country routing)
│   │   ├── config.py            # Configuration
│   │   ├── schemas.py           # Pydantic models
│   │   ├── llm/
│   │   │   └── llm_client.py    # OpenAI-compatible LLM client
│   │   ├── rag/
│   │   │   ├── pipeline.py      # RAG orchestration + relevance gating + refusal guard
│   │   │   ├── retriever.py     # ChromaDB wrapper (one collection per country)
│   │   │   └── embeddings.py    # Sentence transformers (all-MiniLM / MiniCPM)
│   │   └── data/
│   │       ├── manifest.py      # Country manifests (editions, sha256 integrity)
│   │       ├── loader.py        # PDF ingestion (country-aware)
│   │       └── html_converter.py
│   ├── tests/                   # pytest suite
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── app/
│   │   ├── page.tsx             # Chat interface (streaming + markdown + country selector)
│   │   ├── layout.tsx
│   │   └── globals.css
│   ├── lib/
│   │   └── api.ts
│   ├── types/
│   │   └── index.ts
│   └── package.json
├── scripts/
│   ├── add_country.py           # Scaffold a new country manifest
│   ├── download_docs.py         # Manifest-driven, sha256-verified downloads
│   ├── ingest.py                # Per-country ingestion
│   ├── update_hashes.py         # Pin sha256 hashes in a manifest
│   ├── validate_manifest.py     # Schema + integrity checks
│   ├── reindex_with_html.py
│   ├── stress_test.py           # Synthetic question stress testing
│   └── test_stream_parser.py    # Streaming parser regression test
├── .github/
│   ├── ISSUE_TEMPLATE/          # Bug + feature request templates
│   └── pull_request_template.md
├── CONTRIBUTING.md
├── data/                        # Standards PDFs + manifests (not committed — see download_docs.py)
│   └── <country_code>/          # e.g. au/, nz/
│       ├── manifest.json
│       └── <source>/*.pdf
├── start.sh
├── LICENSE
└── README.md
```

## License

- **Application code:** MIT — see [LICENSE](LICENSE).
- **MiniCPM5-1B / MiniCPM5-2B:** Apache-2.0; upstream attribution and links are
  in [NOTICE](NOTICE) and [MINICPM.md](MINICPM.md). MiniCPM-Embedding-Light is
  used under its upstream model-card licence.
- **Standards documents:** remain the copyright of their issuing bodies. The ACO
  2023 and NASAA 2016 sources are published here with recorded rights-holder
  permission; the National Standard is CC-BY-4.0. See
  [data/au/PERMISSIONS.md](data/au/PERMISSIONS.md) and the per-source flags in
  `data/*/manifest.json`. If permission is withdrawn, remove the directory and
  restore `redistribute: false`.

---

**Stack:** OpenBMB MiniCPM5-1B/2B · MiniCPM-Embedding-Light · FastAPI · Next.js 16 · ChromaDB
**Compliance layer:** OrgStandardsBot — AU organic standards RAG, citation verification and refusal guard
**Built for:** Australian organic farmers, certifiers, and industry bodies — local-first by default
