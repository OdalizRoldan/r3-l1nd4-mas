# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Research thesis: **SRE AI Agent with Knowledge Graph for Kubernetes Microservices**. The goal is to build an AI agent that reasons about a heterogeneous microservices cluster (Online Boutique) using a structured Knowledge Graph in Memgraph rather than raw `kubectl` output.

The cluster under study is a fork of Google's microservices-demo, mounted as a git submodule at `infrastructure/k8s-cluster/` pointing to the `research/thesis` branch. That branch adds a PostgreSQL deployment to `checkoutservice`, creating three distinct persistence technologies: Redis (CartService), PostgreSQL (CheckoutService), JSON file (ProductCatalogService).

---

## Spec-Driven Development (SDD)

This repo follows lightweight **Spec-Driven Development**: engineering work is specced
before it is coded.

- **`specs/constitution.md`** — project-wide invariants (hypothesis, fairness rules, KG
  gotchas, scope discipline). **Read it before implementing anything.**
- **`specs/NNN-name/`** — one folder per feature: `spec.md` (WHAT/WHY + acceptance
  criteria), `plan.md` (HOW), `tasks.md` (ordered, verifiable tasks).
- **`tasks.md` is the source of truth for tasks** — Jira mirrors it, not the reverse.
  Mark `[x]` and reference the commit as tasks land.
- **Active feature:** `specs/001-mas-etapa1/` — the MAS-KG (Objetivo 3).
- Scope and deviations from the approved profile:
  `docs/planning/{alcance_y_delimitacion,desviaciones_perfil}.md`.

---

## Memgraph (Docker)

The Knowledge Graph lives in a local Memgraph instance. The canonical stack is defined in `infrastructure/memgraph/docker-compose.yml` — **use only this; do not run ad-hoc `docker run` containers** (multiple Memgraphs all bind `:7687` and collide).

- **Engine:** `memgraph/memgraph-mage` (Memgraph 3.10.1 + MAGE graph algorithms). Chosen over the deprecated `memgraph/memgraph-platform` bundle: current, ~half the size, and ships betweenness/pagerank/community algorithms the MAS will use.
- **Topology:** one DB container (`memgraph`) + one Lab UI container (`memgraph-lab`).

```bash
cd infrastructure/memgraph
docker compose up -d     # start DB (Bolt :7687) + Lab UI (http://localhost:3000)
docker compose down      # stop; the graph snapshot persists in the named volume
docker compose down -v   # stop AND wipe the graph volume
```

- **Bolt** `localhost:7687` (no auth) — phase scripts and agents connect here.
- **Lab UI** `http://localhost:3000` — visual KG explorer (auto-connects to the DB).
- Snapshots are enabled (`--storage-snapshot-on-exit`, `--data-recovery-on-startup`), so the graph survives `docker compose down`. To rebuild from scratch, re-run the three phase scripts with `--execute` in order (Phase 1 clears the graph first).

---

## Running the Agent Scripts

Dependencies are managed by `uv` (`pyproject.toml` / `uv.lock`); prefix commands
with `uv run`. The KG extractors live in `agent/kg_pipeline/` and share a common
interface:

```bash
# Default: print results as table to stdout
uv run python agent/kg_pipeline/phase1_proto_parser.py
uv run python agent/kg_pipeline/phase2_manifest_parser.py
uv run python agent/kg_pipeline/phase3_db_schema_extractor.py

# Output structured JSON (progress goes to stderr)
uv run python agent/kg_pipeline/phaseN_*.py --output json

# Execute Cypher against local Memgraph (Bolt on localhost:7687, no auth)
uv run python agent/kg_pipeline/phaseN_*.py --execute
```

Phase 3 also accepts connection overrides for live DB introspection:
```bash
uv run python agent/kg_pipeline/phase3_db_schema_extractor.py \
  --pg-host 127.0.0.1 --pg-port 5432 \
  --redis-host 127.0.0.1 --redis-port 6379
```

The RAG baseline entry points live at the `agent/` root:
`rag_corpus_builder.py` (build the ChromaDB corpus), `rag_baseline_agent.py`
(smoke-test the agent), and `rag_eval_runner.py` (full evaluation; `--from-json`
regenerates the report offline). Pre-RAG experiments are archived in `legacy/`.

---

## Knowledge Graph Architecture

The graph is built incrementally across three phases, each adding a layer. The
extractor scripts live in `agent/kg_pipeline/`:

| Phase | Script | Cypher output | What it adds |
|---|---|---|---|
| 1 | `kg_pipeline/phase1_proto_parser.py` | `knowledge_graph/phase1_knowledge_graph.cypher` | Service nodes, RpcMethod nodes, CALLS/EXPOSES/OWNS_DB edges |
| 2 | `kg_pipeline/phase2_manifest_parser.py` | `knowledge_graph/phase2_k8s_enrichment.cypher` | Enriches CALLS edges with k8s metadata; adds USES_DB edges |
| 3 | `kg_pipeline/phase3_db_schema_extractor.py` | `knowledge_graph/phase3_db_schema_enrichment.cypher` | SchemaTable, SchemaColumn, RedisKeyPattern, SchemaField nodes |

**Run order matters.** Phase 1 clears the graph (`MATCH (n) DETACH DELETE n`) and rebuilds from scratch. Phases 2 and 3 use `MERGE` to enrich — they must run after Phase 1. Always run Phase 1 first when repopulating Memgraph.

**Memgraph runs in RAM but persists via snapshots.** The compose stack enables `--storage-snapshot-on-exit`, `--storage-snapshot-interval-sec=300`, and `--data-recovery-on-startup`, storing snapshots in the `memgraph_data` named volume. The graph therefore **survives container/Docker restarts and `docker compose down`** — it is recovered automatically on startup. It is only wiped by `docker compose down -v` (or removing the volume). To rebuild from scratch, re-run all three phase scripts with `--execute` in order (Phase 1 clears the graph first).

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

**Service node labeling (gotcha):** there is **no generic `:Service` label**. Each service is a node whose **label is its PascalCase name** (`:CheckoutService`, `:PaymentService`, `:Frontend`, …) and which also carries a `name` property of the same value. Match services by the `name` property, not by a `:Service` label:

```cypher
MATCH (a {name: "CheckoutService"})-[:CALLS]->(b)  RETURN b.name   // correct
MATCH (a:Service)-[:CALLS]->(b)                     RETURN b.name   // returns nothing
```

Note also that `CALLS` is **one edge per RPC method**, so multiple parallel `CALLS` edges can exist between the same service pair (e.g. CheckoutService→ShippingService via both `GetQuote` and `ShipOrder`). The RAG/agent answers refer to services in lowercase k8s form (`checkoutservice`); normalize case when matching mentions against KG node names.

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

The submodule path is `infrastructure/k8s-cluster/`. Phase scripts (in `agent/kg_pipeline/`) derive paths from `Path(__file__).parent.parent.parent / "infrastructure" / "k8s-cluster"`.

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
