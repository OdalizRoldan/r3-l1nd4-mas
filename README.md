# SRE AI Agent with a Knowledge Graph for Kubernetes Microservices

> Undergraduate thesis (TFG) — Universidad Privada Boliviana.
> Author: **Odaliz Rojas Roldán** · Advisor: **Ph.D. Da Silva Ovando**.

A research project that builds an SRE diagnosis agent which reasons about a
heterogeneous microservices cluster (Google's **Online Boutique**) through a
structured **Knowledge Graph in Memgraph**, instead of raw `kubectl` output or a
flat vector index.

## Abstract

Centralized vector RAG is **blind to dependencies**: it answers what fits in a
single retrieved chunk but collapses on multi-hop traversal, shortest-path,
set-complement and causal-discrimination queries — and, when forced, fabricates
non-existent dependency edges (*structural hallucination*). This work (a) builds a
typed Knowledge Graph of the cluster's topology, persistence and call structure,
(b) empirically characterizes the vector-RAG baseline's failure modes as a control
group, and (c) proposes a **Multi-Agent System (MAS-KG)** that performs Root-Cause
Analysis by deterministic graph traversal over that KG.

The cluster under study is a fork of `microservices-demo` that adds a PostgreSQL
deployment to `checkoutservice`, yielding three persistence technologies —
**Redis** (CartService), **PostgreSQL** (CheckoutService) and a **JSON file**
(ProductCatalogService) — so cross-database traceability can be tested.

## Architecture

```
              cluster artifacts (submodule)
        protos · k8s manifests · fault scenarios
                        │
          ┌─────────────┴──────────────┐
          ▼  agent/kg_pipeline/         ▼  agent/rag_corpus/
   phase1 proto  ─┐               ChromaDB vector corpus
   phase2 manifest├─►  Memgraph KG            │
   phase3 db schema┘   (bolt :7687)           │
   phase4 benchmarks         │                ▼
                             │        agent/rag_agent/  (RAG baseline)
                             │                │
                             └──────►  agent/rag_eval_runner.py
                                   (12 queries × 3 reps, T=0)
                                   ├─ detect_hallucination()  vs KG
                                   ├─ judge_rca()  (independent DeepSeek judge)
                                   └─ blast_radius_metrics()
                                              │
                                              ▼
                                   experiments/ (frozen results + figures)
```

## Project status

| Obj. | Goal | Status |
|---|---|---|
| **O1** | KG base (topology, dependencies, DB schema) in Memgraph | ✅ built & benchmarked (67 nodes / 79 rels / 20 CALLS) |
| **O2** | Diagnose the vector-RAG baseline (control group) | ✅ frozen — see [analysis](docs/experiments/experiment_iteration_1_rag_baseline_analysis.md) |
| **O3** | Design the Multi-Agent System over the KG | 🚧 in progress |
| **O4** | Fair comparison MAS-KG vs RAG (stats + ablations) | ⏳ pending |

## Quickstart

**Prerequisites:** [`uv`](https://docs.astral.sh/uv/), Docker, and the cluster submodule.

```bash
# 1. Clone with the submodule (Online Boutique fork @ research/thesis)
git submodule update --init --recursive

# 2. Install dependencies (uv manages the venv from pyproject.toml / uv.lock)
uv sync

# 3. Secrets — copy the template and fill in your API keys
cp .env.example .env        # ANTHROPIC_API_KEY (system) + DEEPSEEK_API_KEY (judge)

# 4. Start Memgraph (DB on bolt :7687 + Lab UI on http://localhost:3000)
cd infrastructure/memgraph && docker compose up -d && cd ../..

# 5. Build the Knowledge Graph (run phases IN ORDER; phase 1 clears the graph)
uv run python agent/kg_pipeline/phase1_proto_parser.py        --execute
uv run python agent/kg_pipeline/phase2_manifest_parser.py     --execute
uv run python agent/kg_pipeline/phase3_db_schema_extractor.py --execute

# 6. Build the RAG corpus and run the baseline evaluation
uv run python agent/rag_corpus_builder.py
uv run python agent/rag_eval_runner.py        # 12 queries × 3 reps, with judge
```

## Reproduce the frozen baseline (no API calls)

The control-group results are versioned, so the analysis and figures can be
regenerated **without** re-running the (non-deterministic, T=0) evaluation:

```bash
uv run python agent/rag_eval_runner.py --from-json   # recompute metrics + report
uv run python experiments/rag_baseline_figures.py    # regenerate the 3 figures
```

Both read only `experiments/rag_baseline_results.json`.

## Repository layout

```
agent/                     # supported Python code
├── kg_pipeline/           #   KG extractors phase1-4 (build the graph)
├── rag_agent/             #   RAG baseline agent (retriever, LLM, evaluation)
├── rag_corpus/            #   corpus construction (chunking, embeddings, index)
├── rag_corpus_builder.py  #   CLI: build the ChromaDB corpus
├── rag_baseline_agent.py  #   CLI: smoke-test the agent
└── rag_eval_runner.py     #   CLI: full evaluation (+ --from-json offline report)

knowledge_graph/           # generated .cypher per phase
experiments/               # frozen results (JSON), report, figures, fault scenarios
                           #   (chroma_db/ and smoke/ are gitignored — regenerable)
infrastructure/
├── memgraph/              # docker-compose stack (DB + Lab UI)
└── k8s-cluster/           # submodule: Online Boutique fork @ research/thesis
docs/
├── phase{1,2,3}_*_explained.md   # technical docs per extractor (Spanish)
├── experiments/                  # experiment analyses (iteration reports)
├── planning/                     # roadmap, Jira import, profile
└── bitacora/                     # daily work logs
legacy/                    # pre-RAG experiments, kept for reference only
```

## Key results (baseline)

The vector-RAG baseline succeeds on chunk-local questions but fails on
graph-structural ones, hallucinates non-existent edges when forced to commit, and
is **non-deterministic even at T=0**. Full analysis and figures:

- [`docs/experiments/experiment_iteration_1_rag_baseline_analysis.md`](docs/experiments/experiment_iteration_1_rag_baseline_analysis.md)
- `experiments/figures/` — score vs hallucination, the S4 entity-blindness case, and blast-F1 fairness.

## Conventions

[Conventional Commits](https://www.conventionalcommits.org/). Agent guidance for
this repo lives in [`CLAUDE.md`](CLAUDE.md) / [`AGENTS.md`](AGENTS.md).
