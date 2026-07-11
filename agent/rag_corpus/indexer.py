"""ChromaDB indexing and verification."""

import sys

from .chunk import Chunk, CHROMA_DIR, SERVICES_11
from .embeddings import OllamaEmbeddingFunction

COLLECTION_NAME = "rag_baseline"


def _get_collection(model: str, create: bool = True, reset: bool = False,
                     collection_name: str = COLLECTION_NAME):
    import chromadb

    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    ef     = OllamaEmbeddingFunction(model=model)

    if reset:
        try:
            client.delete_collection(collection_name)
            print("  [RESET] deleted existing collection", file=sys.stderr)
        except Exception:
            pass

    if create:
        return client.get_or_create_collection(
            name=collection_name,
            embedding_function=ef,
            metadata={"hnsw:space": "cosine"},
        )
    return client.get_collection(collection_name, embedding_function=ef)


def index_chunks(chunks: list[Chunk], model: str, reset: bool = False,
                  collection_name: str = COLLECTION_NAME) -> None:
    collection = _get_collection(model, create=True, reset=reset,
                                  collection_name=collection_name)
    total = len(chunks)
    for i, chunk in enumerate(chunks, 1):
        print(f"  [{i:02d}/{total}] {chunk.id}", file=sys.stderr)
        collection.upsert(
            ids=[chunk.id],
            documents=[chunk.text],
            metadatas=[chunk.metadata],
        )
    print(f"\n  [OK] {collection.count()} chunks in ChromaDB at {CHROMA_DIR} "
          f"(collection: {collection_name})", file=sys.stderr)


def verify_index(model: str, collection_name: str = COLLECTION_NAME) -> None:
    if not CHROMA_DIR.exists():
        print("[FAIL] ChromaDB not found. Run without --verify first.")
        return

    try:
        collection = _get_collection(model, create=False, collection_name=collection_name)
    except Exception:
        print(f"[FAIL] Collection '{collection_name}' not found.")
        return

    total = collection.count()
    print(f"Collection: {collection_name} | Total chunks: {total}")

    all_meta = collection.get(include=["metadatas"])["metadatas"]
    services_found = {m["service"] for m in all_meta if m.get("service") != "all"}
    artifact_counts: dict[str, int] = {}
    for m in all_meta:
        at = m.get("artifact_type", "unknown")
        artifact_counts[at] = artifact_counts.get(at, 0) + 1

    print(f"\nServices with dedicated chunks: {len(services_found)}/11")
    for svc in SERVICES_11:
        mark = "[OK]     " if svc in services_found else "[MISSING]"
        print(f"  {mark}  {svc}")

    print("\nChunks by artifact type:")
    for at, count in sorted(artifact_counts.items()):
        print(f"  {at:<22} {count}")

    print("\nRound-trip retrieval test:")
    q = "Which service manages the Redis shopping cart and what happens when it fails?"
    results = collection.query(query_texts=[q], n_results=3, include=["documents", "metadatas"])
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        print(f"  [{meta.get('artifact_type')}/{meta.get('service')}] {doc[:120]}...")
