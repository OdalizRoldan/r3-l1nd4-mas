"""
KG construction pipeline — extracts the Knowledge Graph from the cluster's
heterogeneous artifacts into Memgraph, one layer per phase.

  phase1_proto_parser        — Service / RpcMethod nodes, CALLS/EXPOSES/OWNS_DB edges
  phase2_manifest_parser     — enriches CALLS with k8s metadata; adds USES_DB edges
  phase3_db_schema_extractor — SchemaTable/Column, RedisKeyPattern, SchemaField nodes
  phase4_benchmark_runner    — BENCHMARKS: the 7 KG benchmark queries used by evaluation

Run order matters: phase1 clears the graph and rebuilds; phases 2-3 MERGE-enrich.
"""
