import logging
import chromadb
from typing import List, Dict, Any
from app.config import (
    CHROMA_PERSIST_DIR,
    TOP_K_RETRIEVAL,
    HYBRID_RETRIEVAL,
    HYBRID_POOL,
)
from app.rag.embeddings import EmbeddingService

logger = logging.getLogger("orgstandardsbot")

COLLECTION_PREFIX = "organic_standards"
EMBEDDING_DIM_METADATA = "embedding_dim"


class VectorStore:
    """ChromaDB vector store — one collection per country."""

    def __init__(self, country: str = "au", collection_name: str = None):
        self.country = country.lower()
        self.client = chromadb.PersistentClient(path=str(CHROMA_PERSIST_DIR))

        # Cached lexical index for hybrid search; built lazily on first use.
        self._hybrid = None

        self.embedding_service = EmbeddingService()

        if collection_name is None:
            collection_name = f"{COLLECTION_PREFIX}_{self.country}"

        existing = None
        try:
            existing = self.client.get_collection(name=collection_name)
        except Exception:
            pass

        # Embedding dimension guard: a collection built with a different
        # embedding model (or vector dim) must not receive mismatched vectors.
        if existing is not None:
            stored_dim = existing.metadata.get(EMBEDDING_DIM_METADATA)
            if stored_dim is not None and int(stored_dim) != self.embedding_service.dimension:
                logger.warning(
                    "Collection '%s' was built with embedding dim %s but the active "
                    "embedding model produces dim %s — rebuilding the collection. "
                    "Re-run scripts/ingest.py to repopulate it.",
                    collection_name, stored_dim, self.embedding_service.dimension,
                )
                self.client.delete_collection(name=collection_name)
                existing = None

        self.collection = existing or self.client.get_or_create_collection(
            name=collection_name,
            metadata={
                "hnsw:space": "cosine",
                EMBEDDING_DIM_METADATA: self.embedding_service.dimension,
            },
        )

    def search_keyword(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Literal keyword fallback for acronyms/glossary terms that dense+BM25 miss.

        This is intentionally a last resort and returns low scores; the normal
        hybrid search still runs first. Candidates are ranked by how many
        distinct query terms they contain, so a rare term is not buried by the
        first five common words.
        """
        import re as _re
        stop = {"what", "does", "stand", "for", "the", "and", "with", "from",
                "that", "this", "have", "into", "about", "when", "where", "which",
                "how", "why", "can", "could", "should", "would", "organic",
                "crops", "livestock", "provided", "protect", "help", "reduce",
                "must", "shall", "need", "used", "use", "using"}
        terms = []
        for word in _re.findall(r"[A-Za-z][A-Za-z0-9-]{3,}", query or ""):
            if word.lower() not in stop and word not in terms:
                terms.append(word)
        candidates = {}
        for term in terms[:20]:
            for variant in (term, term.upper(), term.capitalize()):
                try:
                    got = self.collection.get(where_document={"$contains": variant}, limit=top_k)
                except Exception:
                    continue
                for doc, meta in zip(got.get("documents") or [], got.get("metadatas") or []):
                    meta = meta or {}
                    key = (meta.get("source"), meta.get("page_number"), meta.get("clause_numbers"), doc[:80])
                    entry = candidates.setdefault(key, {"content": doc, "metadata": meta, "hits": 0})
                    entry["hits"] += 1
        ranked = sorted(candidates.values(), key=lambda x: (-x["hits"], -(x["metadata"].get("clause_numbers") or "").count(".")))
        return [{"content": x["content"], "metadata": x["metadata"], "score": 0.45} for x in ranked[:top_k]]

    def add_documents(
        self,
        documents: List[str],
        metadatas: List[Dict[str, Any]],
        ids: List[str],
        batch_size: int = 128,
        progress: bool = False,
    ):
        """Add documents to the vector store.

        Embedding and writing are done in batches so that a long ingest shows
        progress and, if interrupted, a partially-populated collection reflects
        a clear high-water mark rather than an opaque stall.
        """
        total = len(documents)
        for start in range(0, total, batch_size):
            end = min(start + batch_size, total)
            embeddings = self.embedding_service.embed_batch(documents[start:end])
            self.collection.add(
                embeddings=embeddings,
                documents=documents[start:end],
                metadatas=metadatas[start:end],
                ids=ids[start:end],
            )
            if progress:
                print(f"    embedded+stored {end}/{total}", flush=True)

    def search(self, query: str, top_k: int = TOP_K_RETRIEVAL) -> List[Dict[str, Any]]:
        """Search for similar documents.

        Dense-only by default for the raw store; `search_hybrid` adds lexical
        fusion. The pipeline uses `search_hybrid` when HYBRID_RETRIEVAL is on.
        """
        query_embedding = self.embedding_service.embed(query)

        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"],
        )

        # Format results
        documents = []
        if results["documents"] and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                documents.append(
                    {
                        "content": doc,
                        "metadata": results["metadatas"][0][i]
                        if results["metadatas"]
                        else {},
                        "score": 1 - results["distances"][0][i]
                        if results["distances"]
                        else 0,  # Convert distance to similarity
                    }
                )

        return documents

    def search_hybrid(
        self, query: str, top_k: int = TOP_K_RETRIEVAL, pool: int = HYBRID_POOL
    ) -> List[Dict[str, Any]]:
        """Dense search fused with BM25 lexical search (see app/rag/hybrid.py).

        Falls back to dense-only when hybrid retrieval is disabled, so callers
        can use this unconditionally.
        """
        if not HYBRID_RETRIEVAL:
            return self.search(query, top_k=top_k)

        if getattr(self, "_hybrid", None) is None:
            from app.rag.hybrid import HybridRetriever

            self._hybrid = HybridRetriever(self, enable_lexical=True)
        return self._hybrid.search(query, top_k=top_k, pool=pool)

    def get_document_count(self) -> int:
        """Get total number of documents in the store.

        `Collection.count()` can lag or report a partial state after a batch
        write in the local Chroma build; counting IDs is slower but accurate.
        """
        return len(self.collection.get(include=[])["ids"])

    def clear(self):
        """Clear all documents from the store"""
        self._hybrid = None  # drop any cached lexical index
        self.client.delete_collection(self.collection.name)
        self.collection = self.client.get_or_create_collection(
            name=self.collection.name,
            metadata={
                "hnsw:space": "cosine",
                EMBEDDING_DIM_METADATA: self.embedding_service.dimension,
            },
        )
