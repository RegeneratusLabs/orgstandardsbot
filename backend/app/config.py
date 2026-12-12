import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# data/ layout:
#   host dev:  <repo>/data  (sibling of backend/ = BASE_DIR.parent/data)
#   container: /app/data    (sibling of app/ = BASE_DIR/data)
# Env override wins in both cases.
_default_data = BASE_DIR.parent / "data"
DATA_DIR = Path(
    os.getenv("DATA_DIR", _default_data if _default_data.exists() else BASE_DIR / "data")
).resolve()

# LLM — any OpenAI-compatible API
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")

DEFAULT_TEMPERATURE = float(os.getenv("DEFAULT_TEMPERATURE", "0.1"))
DEFAULT_MAX_TOKENS = int(os.getenv("DEFAULT_MAX_TOKENS", "2048"))

CORS_ORIGINS = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000,http://127.0.0.1:3001",
).split(",")

CHROMA_PERSIST_DIR = DATA_DIR / "vectorstore"

# Embeddings — two supported families:
#   all-minilm (default): sentence-transformers/all-MiniLM-L6-v2, 384-dim
#   minicpm (OpenBMB):    openbmb/MiniCPM-Embedding-Light, 1024-dim, needs
#                         trust_remote_code + "Query: " instruction prefix
EMBEDDING_FAMILY = os.getenv("EMBEDDING_FAMILY", "all-minilm").lower()
EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL",
    "sentence-transformers/all-MiniLM-L6-v2"
    if EMBEDDING_FAMILY == "all-minilm"
    else "openbmb/MiniCPM-Embedding-Light",
)

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "512"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
TOP_K_RETRIEVAL = int(os.getenv("TOP_K_RETRIEVAL", "5"))

# Hybrid retrieval: fuse dense vector search with BM25 lexical search via
# Reciprocal Rank Fusion. Lexical search recovers rare exact terms ("urea",
# "sulphur", clause numbers) that a single averaged embedding can smooth away.
# Disable to fall back to dense-only retrieval.
HYBRID_RETRIEVAL = os.getenv("HYBRID_RETRIEVAL", "true").lower() == "true"
# Candidates each signal contributes before fusion; must exceed top_k.
HYBRID_POOL = int(os.getenv("HYBRID_POOL", "20"))

# RAG relevance gate — below this similarity, treat as out-of-scope / conversational.
# Default lowered from 0.50 → 0.40: MiniCPM-Embedding-Light scores natural-language
# questions lower, and the eval sweep showed 0.40–0.45 improves gate F1.
RELEVANCE_THRESHOLD = float(os.getenv("RELEVANCE_THRESHOLD", "0.40"))

# Default country whose standards are queried when the client doesn't specify one
DEFAULT_COUNTRY = os.getenv("DEFAULT_COUNTRY", "au")

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Thinking mode — "enabled" or "disabled". DeepSeek defaults to enabled.
# Disable to reduce verbose chain-of-thought reasoning.
THINKING_ENABLED = os.getenv("THINKING_ENABLED", "false").lower() == "true"

# Whether to send the DeepSeek-specific `thinking` param in requests.
# auto = only send for DeepSeek/OpenCode Go (other providers reject unknown params)
# force = always send | off = never send
THINKING_PARAM_MODE = os.getenv("THINKING_PARAM", "auto").lower()

# Explicit provider override. Set this to "local" for a LAN-hosted Ollama:
# hostname inference only recognises localhost/127.0.0.1, so a LAN host would
# otherwise look like a generic OpenAI-compatible server and thinking would be
# left on. Empty = infer from the base URL (backwards compatible).
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "").strip().lower()
LLM_LOCAL = os.getenv("LLM_LOCAL", "").lower() in {"1", "true", "yes", "on"}

# Ollama 0.40.16 honours `reasoning_effort: "none"` on its OpenAI endpoint;
# a top-level `think: false` is ignored there. Only sent for local providers.
# none/off = disable thinking; low/medium/high = explicit effort; auto = don't send.
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "none").strip().lower()

# Small-output latch: start at 2048 max_tokens and only enable the smaller
# compliance/conversational budgets after N consecutive responses with zero
# reasoning chars on the deployed Ollama. A non-empty observation reverts it.
LLM_REASONING_CLEAN_STREAK = int(os.getenv("LLM_REASONING_CLEAN_STREAK", "5"))
LLM_SMALL_OUTPUT_TOKENS = int(os.getenv("LLM_SMALL_OUTPUT_TOKENS", "512"))
LLM_CONVERSATIONAL_MAX_TOKENS = int(os.getenv("LLM_CONVERSATIONAL_MAX_TOKENS", "256"))

# Server
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8080"))

# Security / abuse controls
# If set, requests must include `Authorization: Bearer <API_TOKEN>`.
API_TOKEN = os.getenv("API_TOKEN", "")
# Max questions per IP per minute for LLM-backed endpoints (0 = unlimited)
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
# Request validation caps
MAX_QUESTION_LENGTH = int(os.getenv("MAX_QUESTION_LENGTH", "500"))
MAX_TOP_K = int(os.getenv("MAX_TOP_K", "10"))
MAX_INGREDIENTS = int(os.getenv("MAX_INGREDIENTS", "50"))
