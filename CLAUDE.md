# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working in this repository.

## Project overview

Research thesis: an **SRE AI agent that reasons over a Knowledge Graph** (Memgraph)
instead of raw `kubectl` output, to do Root-Cause Analysis on a heterogeneous
microservices cluster. The thesis compares a **vector-RAG baseline** (control)
against the proposed **Multi-Agent System (MAS-KG)** under strict fairness.

The cluster is a fork of Google's `microservices-demo`, mounted as a submodule at
`infrastructure/k8s-cluster/` @ branch `research/thesis`. That branch adds a
PostgreSQL deployment to `checkoutservice`, giving three persistence technologies:
**Redis** (CartService), **PostgreSQL** (CheckoutService), **JSON file**
(ProductCatalogService) — so cross-database traceability can be tested.

## Spec-Driven Development (SDD)

Engineering is specced before it is coded.

- **`specs/constitution.md`** — project-wide invariants (hypothesis, fairness rules,
  KG gotchas, scope discipline). **Read it before implementing anything.**
- **`specs/NNN-name/`** — one folder per feature: `spec.md` (WHAT/WHY + acceptance
  criteria), `plan.md` (HOW), `tasks.md` (ordered, verifiable tasks).
- **`tasks.md` is the source of truth** — mark `[x]` and reference the commit as
  tasks land; Jira mirrors it, not the reverse.
- **Features:** `001-mas-etapa1/` (MAS-KG), `002-evaluacion/` (the paired
  comparison), `003-system-profile/` (extractors turned into generic
  profile-driven parsers), `004-benchmark-v2/` (56 queries, perturbation test),
  `005-otel-demo-profile/` (port to a second system) and `006-aws-talk/` (AWS
  Student Community Day talk: Bedrock provider, 5-query multi-model replica,
  deterministic Layer 3 demo). All six are done.
- **The v1 system is frozen** at tag `v1.0-online-boutique` — Online Boutique,
  KG of 73 nodes / 85 edges, benchmarks v1 and v2; the cluster submodule is
  pinned at its own `v1.0-thesis`. Anything that would change that graph (node
  names, edge counts) breaks the reproducibility of the published evaluation:
  two such fixes are deliberately left undone, see `docs/kg/porte_otel_demo.md`.
- Scope and deviations from the approved profile live in `planning/` of the
  private docs repo (see Documentation).

## Environment & entry points

Dependencies are managed by `uv` (`pyproject.toml` / `uv.lock`); prefix commands
with `uv run`. The LLM is chosen in `config/llm.yaml` (`provider`) or per CLI with
`--provider/--model`; providers include `anthropic` (active), `bedrock` (Amazon
Bedrock Converse via `langchain-aws`, AWS credential chain) and `local` (vLLM).
Secrets in `.env` (`ANTHROPIC_API_KEY` for the system, `DEEPSEEK_API_KEY` for the
judge). The CLIs live at the `agent/` root:

| Script | Purpose |
|---|---|
| `kg_pipeline/phase{1,2,3}_*.py` | Build the KG (see below) |
| `rag_corpus_builder.py` | Build the ChromaDB corpus (baseline) |
| `rag_eval_runner.py` | RAG evaluation (`--from-json` regenerates the report offline) |
| `mas_eval_runner.py` | MAS evaluation; resumable; ablation flags (see MAS section) |
| `mas_vs_baseline.py` | Paired stats: Wilcoxon / bootstrap CI / Cliff's δ / McNemar |
| `experiments/mas_vs_baseline_figures.py` | The 5 result figures, from frozen JSON |
| `talk_subset_runner.py` | 5-query x 1 replica with `--provider/--model` (spec 006) |
| `talk_layer3_demo.py` | Layer 3 verdicts without an LLM (spec 006 demo) |

The stats and figure scripts are **pure post-processing** — they read frozen JSON
only, never call the API/KG. Pre-RAG experiments are archived in `legacy/`.

## Memgraph (Docker)

**Five stacks, one per profiled system** (plus the renamed-KG stacks 7692/7693 of
`experiments/v2/perturbation/`). Use only these compose files; never run
ad-hoc `docker run` (a stray Memgraph collides on `:7687`).

| Stack | Compose | Bolt | Lab UI |
|---|---|---|---|
| Online Boutique — **frozen** | `infrastructure/memgraph/` | 7687 | http://localhost:3000 |
| OpenTelemetry Demo | `infrastructure/memgraph-otel/` | **7688** | http://localhost:3001 |
| RCAEval RE2-OB (v2 KG, `agent_v2/kg/`) | `infrastructure/memgraph-rcaeval-ob/` | **7689** | http://localhost:3002 |
| RCAEval RE2-SS (v2 KG, `agent_v2/kg/`) | `infrastructure/memgraph-rcaeval-ss/` | **7690** | http://localhost:3003 |
| RCAEval RE2-TT (v2 KG, `agent_v2/kg/`) | `infrastructure/memgraph-rcaeval-tt/` | **7691** | http://localhost:3004 |

- **Engine:** `memgraph/memgraph-mage` (Memgraph 3.10.1 + MAGE algorithms).
- **Topology:** one DB container + one Lab UI container each, separate volumes.

```bash
cd infrastructure/memgraph        # or memgraph-otel, memgraph-rcaeval-{ob,ss,tt}
docker compose up -d     # DB + Lab UI
docker compose down      # stop; graph snapshot persists in the named volume
docker compose down -v   # stop AND wipe THAT stack's volume only
```

The Lab UIs look identical — the port in the address bar is the only way to
tell them apart. 73 nodes means v1; 67 means the OTel demo; 27 means the v2 RE2-OB KG; 61 the v2 RE2-SS KG;
305 the v2 RE2-TT KG.

Snapshots are enabled (`--storage-snapshot-on-exit`, `--data-recovery-on-startup`),
so the graph **survives `docker compose down` and Docker restarts** — recovered
automatically on startup. Only `down -v` wipes it. To rebuild from scratch, re-run
the three phase scripts with `--execute` in order.

## Knowledge Graph pipeline

Built incrementally; extractors in `agent/kg_pipeline/`:

| Phase | Script | Adds |
|---|---|---|
| 1 | `phase1_proto_parser.py` | Service, RpcMethod nodes; CALLS/EXPOSES/OWNS_DB edges |
| 2 | `phase2_manifest_parser.py` | Enriches CALLS with k8s metadata; USES_DB edges |
| 3 | `phase3_db_schema_extractor.py` | SchemaTable/Column, RedisKeyPattern, SchemaField |

**Run order matters.** Phase 1 clears the graph (`MATCH (n) DETACH DELETE n`);
phases 2-3 use `MERGE` to enrich, so they must run after Phase 1. Each script:
prints a table by default, `--output json` for structured output (progress to
stderr), `--execute` to write to Memgraph. Phase 3 accepts `--pg-host/--redis-host`
etc. for live DB introspection.

**System profile (spec 003).** The extractors are generic parsers: ALL
system-specific knowledge (paths, client regexes, service registry, curated
ground-truth calls, inferred DB schemas) lives in a declarative profile, loaded
by `agent/kg_pipeline/system_profile.py` (fail-fast validation; `--selftest`).
Each phase accepts `--profile <yaml>`. `rename_map` in a profile copy generates
perturbed KGs (benchmark v2 contamination test). Contract & porting guide:
`docs/kg/system_profile_contract.md` — its §7 lists the keys spec 005 added
(`client_globs`, `parse: dsn`, per-call `protocol`, `postgres.schemas`, optional
persistence blocks, optional `port`), all backward-compatible defaults.

**Two systems are profiled** (spec 005). They live in separate Memgraph
instances so the frozen v1 graph can never be clobbered — phase 1 starts with
`MATCH (n) DETACH DELETE n`, so pointing a profile at the wrong port destroys it:

| | Online Boutique (v1, frozen) | OpenTelemetry Demo |
|---|---|---|
| Profile | `config/system_profile.yaml` (default) | `config/system_profile_otel.yaml` |
| Bolt / Lab | 7687 / 3000 | **7688** / 3001 |
| Compose | `infrastructure/memgraph/` | `infrastructure/memgraph-otel/` |
| Cypher out | `knowledge_graph/` | `knowledge_graph_otel/` |
| Graph | 73 nodes, 85 edges | 67 nodes, 77 edges |

The OTel demo enters as submodule `infrastructure/otel-demo/` pinned to tag
`3.0.0`; its k8s manifests are not published upstream anymore and are rendered
with `helm template` into `infrastructure/otel-demo-manifests/` (see its README).
Live PostgreSQL introspection needs a running DB — see spec 005 `tasks.md`
OTEL-009 for the standalone container recipe. **Findings from the port, including
ten generalizations the pipeline needed and two known debts, are in
`docs/kg/porte_otel_demo.md`.**

### Taxonomy & gotchas

```
Service         -[:CALLS {method, k8s_env_var, k8s_port}]->  Service
Service         -[:EXPOSES]-> RpcMethod
Service         -[:OWNS_DB | :USES_DB]-> Database
Database        -[:HAS_TABLE]-> SchemaTable -[:HAS_COLUMN]-> SchemaColumn
Database        -[:HAS_SCHEMA]-> RedisKeyPattern -[:HAS_FIELD]-> SchemaField
Database        -[:HAS_FIELD]-> SchemaField -[:HAS_FIELD]-> SchemaField  (JSON, nested)
```

- **No generic `:Service` label.** Each service node's label *is* its PascalCase
  name (`:CheckoutService`, `:Frontend`, …) and it carries a matching `name`
  property. Match by `name`, not by a `:Service` label:
  ```cypher
  MATCH (a {name: "CheckoutService"})-[:CALLS]->(b) RETURN b.name   // correct
  MATCH (a:Service)-[:CALLS]->(b)                    RETURN b.name   // returns nothing
  ```
- **`CALLS` is one edge per RPC method** — parallel CALLS edges can exist between
  the same pair (e.g. CheckoutService→ShippingService via `GetQuote` and
  `ShipOrder`). Agent/RAG answers use lowercase k8s names (`checkoutservice`);
  normalize case when matching mentions against KG nodes.
- **`certainty` flag** on Phase 3 nodes: `live | inferred | static`. PostgreSQL and
  Redis schemas are `inferred` (the PG DB has no DDL applied yet — the Go code
  doesn't write to it by design; Redis values are protobuf blobs).

### Cypher generation conventions

- Each statement is **fully autonomous** (no variable sharing) — `execute_on_memgraph`
  splits on `;` and runs each independently.
- PostgreSQL `SchemaColumn` nodes carry `table` as a discriminator to avoid `MERGE`
  collisions between same-named columns in different tables (e.g. `order_id` in both
  `orders` and `order_items`).
- `execute_on_memgraph` strips `//` comment lines before executing (block comments
  prepended to a statement were being silently dropped).

## MAS-KG architecture (`agent/mas/`)

Four layers; L0 and L3 are **deterministic (no LLM)**, L1 and L2 are **agentic**.
Design rationale: **separate facts from reasoning** — structural facts come only
from deterministic KG tools, so the LLM cannot invent topology.

- **L0** (`kg_tools.py`, `log_tools.py`) — deterministic Cypher tools that cite the
  query they ran.
- **L1** (`navigator.py`, `agent.py`) — KG-navigator ReAct agent. Also the
  `--single-agent` ablation.
- **L2** (`specialists.py`, `orchestrator.py`, `memory.py`) — Mixture-of-Experts by
  signal modality (topology / logs / persistence, after TrioXpert) + orchestrator +
  working memory of `Finding`s.
- **L3** (`counterfactual.py`) — deterministic counterfactual validation (wired as
  the `verify_root_cause` tool); confirms real causes and rejects false hypotheses.

**Ablation flags** on `mas_eval_runner.py`: `--single-agent` (no MoE),
`--no-counterfactual` (no L3), `--no-memory` (no Finding store). The runner is
**resumable** (per-question JSONL checkpoint; `--fresh` ignores it).

## Evaluation (Objetivo 4)

Both systems answer the **same 12 queries × 3 reps at T=0** and are compared
paired-by-question. Fairness invariants (constitution §3): same LLM (Sonnet 4.6,
T=0), same frozen artifacts, same judge (DeepSeek), aggregated tokens.

- Raw results: `experiments/{rag_baseline_results,mas_results,mas_results_<ablation>}.json`.
- Stats: `mas_vs_baseline.py` → `comparison*.{json,md}`. Continuous metrics use
  Wilcoxon + bootstrap CI95% (seed-fixed, reproducible) + Cliff's δ; root-cause hit
  (binary) uses exact McNemar.
- Figures: `mas_vs_baseline_figures.py` → `experiments/figures/fig{1..5}_*.png`.

**Headline:** MAS cuts structural hallucination ~8× (micro 4.57%→0.57%), solves 5/5
scenarios (root-cause 7/12→10/12), at 2.7× latency / 9.9× tokens (the only
statistically significant Δ). Ablations: the counterfactual is the hallucination
guardrail; the MoE does not pay for itself on this set. See `docs/tfg/resultados.md`.

## Submodule

```bash
git submodule update --init --recursive   # after cloning
```

Path `infrastructure/k8s-cluster/` → `OdalizRoldan/microservices-demo-thesis` @
`research/thesis`. Phase scripts derive paths from
`Path(__file__).parent.parent.parent / "infrastructure" / "k8s-cluster"`.

## Documentation

Versioned in this repo:

- `docs/tfg/` — results chapters (`diseno_mas_moe.md`, `resultados.md`,
  `resultados_v2.md`, `robustez_v2.md`).
- `docs/kg/` — one technical doc per extractor (`phase{1,2,3}_*_explained.md`),
  the system profile contract, and `porte_otel_demo.md`: the findings register
  of the port to a second system (Spanish).
- `docs/rag-evaluation/` — baseline iteration analyses.

**Local only, deliberately unversioned** (enforced by `.git/info/exclude`, which
is per-clone and never pushed): the material used to write the official UPB
thesis — `docs/tfg/latex/` (LaTeX mirror of the UPB document), `docs/tfg/
punteo_cap_*.md` (per-chapter outlines), `docs/tfg/estado_del_arte_jul2026.md`
and the reference PDFs. These exist in the working copy and are read and edited
as usual — they are simply never committed or pushed. Two tracked files,
`docs/kg/memgraph-kg.md` and `docs/tfg/diseno_mas_moe.md`, carry local edits
hidden with `git update-index --skip-worktree`.

**Private docs repo** (`OdalizRoldan/docs-r3l1nd4`, cloned next to this repo at
`../docs-r3l1nd4/`): TFG v2 (Spanish) and paper v2 (English) LaTeX, the v1
archive, the single master `shared/references.bib`, the state-of-the-art matrix,
and — moved there on 2026-11-25 — `bitacora/`, `planning/` and
`reviews/informe_revision1.md`. Older specs still cite `docs/planning/...` and
`docs/informe_revision1.md`; read them as paths in that repo.

**Bitácora.** When a session ends, write an entry in `../docs-r3l1nd4/bitacora/`,
named `N_weekday_DD-MM-YY.md`, covering what was accomplished, bugs found and
fixed, and next steps.

## Conventional Commits

```
feat(mas): L3 counterfactual validation as verify_root_cause tool
fix: strip comment lines before executing Cypher statements
docs(eval): results chapter + comparison figures
```
