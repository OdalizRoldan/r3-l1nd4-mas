# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Research thesis: **SRE AI Agent with Knowledge Graph for Kubernetes Microservices**. The goal is to build an AI agent that reasons about a heterogeneous microservices cluster (Online Boutique) using a structured Knowledge Graph in Memgraph rather than raw `kubectl` output.

The cluster under study is a fork of Google's microservices-demo, mounted as a git submodule at `infrastructure/k8s-cluster/` pointing to the `research/thesis` branch. That branch adds a PostgreSQL deployment to `checkoutservice`, creating three distinct persistence technologies: Redis (CartService), PostgreSQL (CheckoutService), JSON file (ProductCatalogService).

---

## Running the Agent Scripts

All scripts live in `agent/`. They share a common interface:

```bash
# Default: print results as table to stdout
python agent/phase1_proto_parser.py
python agent/phase2_manifest_parser.py
python agent/phase3_db_schema_extractor.py

# Output structured JSON (progress goes to stderr)
python agent/phaseN_*.py --output json

# Execute Cypher against local Memgraph (Bolt on localhost:7687, no auth)
python agent/phaseN_*.py --execute
```

Phase 3 also accepts connection overrides for live DB introspection:
```bash
python agent/phase3_db_schema_extractor.py \
  --pg-host 127.0.0.1 --pg-port 5432 \
  --redis-host 127.0.0.1 --redis-port 6379
```

### Optional dependencies (for live DB access)
```bash
pip install psycopg2-binary   # PostgreSQL live introspection
pip install redis              # Redis live keyspace inspection
pip install neo4j              # Memgraph/Neo4j execution (--execute flag)
pip install pyyaml             # Required for phase2
```

Core `requirements.txt` covers the LangChain agent stack (langchain, langgraph, chromadb, etc.) for the baseline agents in `agent/naive_agent.py`, `agent/naive-rag.py`, and `agent/k8s_tools.py`.

---

## Knowledge Graph Architecture

The graph is built incrementally across three phases, each adding a layer:

| Phase | Script | Cypher output | What it adds |
|---|---|---|---|
| 1 | `phase1_proto_parser.py` | `knowledge_graph/phase1_knowledge_graph.cypher` | Service nodes, RpcMethod nodes, CALLS/EXPOSES/OWNS_DB edges |
| 2 | `phase2_manifest_parser.py` | `knowledge_graph/phase2_k8s_enrichment.cypher` | Enriches CALLS edges with k8s metadata; adds USES_DB edges |
| 3 | `phase3_db_schema_extractor.py` | `knowledge_graph/phase3_db_schema_enrichment.cypher` | SchemaTable, SchemaColumn, RedisKeyPattern, SchemaField nodes |

**Run order matters.** Phase 1 clears the graph (`MATCH (n) DETACH DELETE n`) and rebuilds from scratch. Phases 2 and 3 use `MERGE` to enrich — they must run after Phase 1. Always run Phase 1 first when repopulating Memgraph.

**Memgraph is in-memory by default.** The graph is lost on restart. Re-populate by running all three scripts with `--execute` in order.

### Graph node/relationship taxonomy

```
Service         -[:CALLS {method, k8s_env_var, k8s_port}]->  Service
Service         -[:EXPOSES]->                                  RpcMethod
Service         -[:OWNS_DB | :USES_DB]->                      Database
Database        -[:HAS_TABLE]->                                SchemaTable
SchemaTable     -[:HAS_COLUMN]->                               SchemaColumn
Database        -[:HAS_SCHEMA]->                               RedisKeyPattern
RedisKeyPattern -[:HAS_FIELD]->                                SchemaField
Database        -[:HAS_FIELD]->                                SchemaField  (JSON)
SchemaField     -[:HAS_FIELD]->                                SchemaField  (nested)
```

### `certainty` flag

Phase 3 nodes carry `certainty: "live" | "inferred" | "static"`. PostgreSQL and Redis schemas are `inferred` because: the PostgreSQL DB has no DDL applied yet (the Go code doesn't write to it — by design for Phase 1), and Redis values are protobuf blobs not inspectable via keyspace scan alone.

---

## Cypher Generation Conventions

- Each generated statement is **fully autonomous** — no variable sharing across statements. This is required because `execute_on_memgraph` splits on `;` and runs each statement independently.
- PostgreSQL `SchemaColumn` nodes carry `table` as a discriminator property to prevent `MERGE` collisions between same-named columns in different tables (e.g., `order_id` exists in both `orders` and `order_items`).
- The `execute_on_memgraph` helper (duplicated in all phase scripts) strips `//` comment lines before executing to avoid the bug where block comments prepended to statements caused them to be silently dropped.

---

## Submodule

```bash
# After cloning
git submodule update --init --recursive
# The submodule points to OdalizRoldan/microservices-demo-thesis @ research/thesis
```

The submodule path is `infrastructure/k8s-cluster/`. All phase scripts derive paths from `Path(__file__).parent.parent / "infrastructure" / "k8s-cluster"`.

---

## Documentation & Bitácora

- `docs/phase{1,2,3}_*_explained.md` — detailed technical docs per script (in Spanish)
- `docs/bitacora/` — daily work logs; one file per session, named `N_weekday_DD-MM-YY.md`

When a session ends, write a bitácora entry that covers: what was accomplished, bugs found and fixed, and next steps.

---

## Conventional Commits

This repo follows [Conventional Commits](https://www.conventionalcommits.org/):
```
feat(phase1): step 3 - heterogeneous DB schema extractor
fix: strip comment lines before executing Cypher statements
docs: update phase1/2 docs with bug fixes
```
