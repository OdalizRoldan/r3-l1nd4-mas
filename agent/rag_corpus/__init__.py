"""RAG corpus building package (Phase 2 — Etapa 2.1)."""

from .chunk import Chunk, SERVICES_11, CHROMA_DIR, SCENARIOS_DIR
from .proto_chunks import parse_proto_chunks
from .k8s_chunks import parse_manifest_chunks
from .static_chunks import build_db_schema_chunks, build_topology_chunks
from .scenarios import (
    write_fault_scenarios,
    write_control_scenarios,
    build_fault_log_chunks,
    build_fault_log_chunks_v2,
    build_control_log_chunks,
)
from .docs_chunks import build_docs_chunks
from .indexer import index_chunks, verify_index, COLLECTION_NAME

__all__ = [
    "Chunk", "SERVICES_11", "CHROMA_DIR", "SCENARIOS_DIR",
    "parse_proto_chunks", "parse_manifest_chunks",
    "build_db_schema_chunks", "build_topology_chunks",
    "write_fault_scenarios", "write_control_scenarios",
    "build_fault_log_chunks", "build_fault_log_chunks_v2", "build_control_log_chunks",
    "build_docs_chunks",
    "index_chunks", "verify_index", "COLLECTION_NAME",
]
