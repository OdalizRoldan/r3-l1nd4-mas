"""
Etapa 2.1 — RAG Corpus Builder (CLI entry-point)
=================================================
Builds the ChromaDB corpus for the RAG Baseline experiment (Phase 2 of TFG).

Sources indexed (same artifacts SPADE analyzes):
  - protos/demo.proto (9 gRPC services)
  - kubernetes-manifests/*.yaml (11 services)
  - experiments/fault_scenarios/*.json (synthetic fault logs)
  - docs/phase{1,2,3}_*.md (split by section)
  - Static topology and DB schema chunks (hardcoded knowledge)

The actual logic lives in the `agent.rag_corpus` package — one module per concern.

Usage:
    python agent/rag_corpus_builder.py            # write JSONs + index in ChromaDB
    python agent/rag_corpus_builder.py --dry-run  # show chunks without indexing
    python agent/rag_corpus_builder.py --verify   # inspect existing ChromaDB
    python agent/rag_corpus_builder.py --reset    # delete collection and rebuild
    python agent/rag_corpus_builder.py --model nomic-embed-text  # embedding model
"""

import argparse
import sys

# Windows consoles default to cp1252 and choke on chunk text containing
# characters like "→". Force UTF-8 so --verify / --dry-run can print freely.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from rag_corpus import (
    SERVICES_11,
    build_db_schema_chunks,
    build_fault_log_chunks,
    build_topology_chunks,
    index_chunks,
    parse_manifest_chunks,
    parse_proto_chunks,
    verify_index,
    write_fault_scenarios,
)


def _collect_all_chunks() -> dict:
    # docs/phase{1,2,3}_*_explained.md are excluded by design: they describe
    # the KG implementation (mentioning :CALLS, :OWNS_DB, etc.) and would leak
    # graph-thinking to the RAG. Only cluster artifacts belong in the corpus.
    return {
        "proto":     parse_proto_chunks(),
        "k8s":       parse_manifest_chunks(),
        "db_schema": build_db_schema_chunks(),
        "topology":  build_topology_chunks(),
        "fault_log": build_fault_log_chunks(),
    }


def _print_summary(groups: dict) -> list:
    all_chunks = []
    for name, chunks in groups.items():
        print(f"  {name:<10} {len(chunks)}", file=sys.stderr)
        all_chunks.extend(chunks)
    print(f"  {'TOTAL':<10} {len(all_chunks)}", file=sys.stderr)

    covered = {c.metadata["service"] for c in all_chunks if c.metadata.get("service") != "all"}
    missing = [s for s in SERVICES_11 if s not in covered]
    if missing:
        print(f"  [WARN] Missing services: {missing}", file=sys.stderr)
    return all_chunks


def _dry_run_preview(chunks: list) -> None:
    print("\n=== Chunk preview ===")
    for chunk in chunks:
        print(f"\n{'- ' * 32}")
        print(f"ID:       {chunk.id}")
        print(f"Metadata: {chunk.metadata}")
        preview = chunk.text[:300] + ("..." if len(chunk.text) > 300 else "")
        print(f"Text ({len(chunk.text)} chars):\n{preview}")


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG Corpus Builder — Etapa 2.1")
    parser.add_argument("--dry-run", action="store_true", help="Show chunks without indexing")
    parser.add_argument("--verify",  action="store_true", help="Inspect existing ChromaDB")
    parser.add_argument("--reset",   action="store_true", help="Delete and rebuild collection")
    parser.add_argument("--model",   default="nomic-embed-text", help="Ollama embedding model")
    args = parser.parse_args()

    if args.verify:
        verify_index(args.model)
        return

    print("Step 1 — Fault scenario JSONs", file=sys.stderr)
    write_fault_scenarios()

    print("\nStep 2 — Building chunks", file=sys.stderr)
    groups     = _collect_all_chunks()
    all_chunks = _print_summary(groups)

    if args.dry_run:
        _dry_run_preview(all_chunks)
        return

    print("\nStep 3 — Indexing in ChromaDB", file=sys.stderr)
    index_chunks(all_chunks, args.model, reset=args.reset)
    print("\nDone. Run --verify to inspect the collection.", file=sys.stderr)


if __name__ == "__main__":
    main()
