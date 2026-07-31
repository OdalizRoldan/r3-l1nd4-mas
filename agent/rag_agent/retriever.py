"""ChromaDB retriever — reuses the collection built in Etapa 2.1."""

import sys

from langsmith import traceable

from .types import RetrievedChunk

# Reuse the Ollama embedding function from the corpus builder package
from rag_corpus.chunk import CHROMA_DIR
from rag_corpus.embeddings import OllamaEmbeddingFunction
from rag_corpus.indexer import COLLECTION_NAME


class ChromaRetriever:
    def __init__(self, embed_model: str = "nomic-embed-text",
                 collection_name: str = COLLECTION_NAME):
        try:
            import chromadb
        except ImportError:
            print("[FAIL] chromadb not installed. Run: pip install chromadb", file=sys.stderr)
            sys.exit(1)

        if not CHROMA_DIR.exists():
            print(f"[FAIL] ChromaDB not found at {CHROMA_DIR}.\n"
                  f"       Run: python agent/rag_corpus_builder.py", file=sys.stderr)
            sys.exit(1)

        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        ef     = OllamaEmbeddingFunction(model=embed_model)
        try:
            self.collection = client.get_collection(collection_name, embedding_function=ef)
        except Exception:
            print(f"[FAIL] Collection '{collection_name}' not found.\n"
                  f"       Run: python agent/rag_corpus_builder.py --collection "
                  f"{'v2' if collection_name != COLLECTION_NAME else 'v1'}", file=sys.stderr)
            sys.exit(1)
        self.embed_model = embed_model
        self.collection_name = collection_name

    @traceable(name="rag_retrieve", run_type="retriever")
    def retrieve(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        result = self.collection.query(
            query_texts=[query],
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )
        ids        = result["ids"][0]
        documents  = result["documents"][0]
        metadatas  = result["metadatas"][0]
        distances  = result["distances"][0]

        return [
            RetrievedChunk(id=i, text=t, metadata=m, distance=d)
            for i, t, m, d in zip(ids, documents, metadatas, distances)
        ]
