# SRE AI Agent with a Knowledge Graph for Distributed Systems

> **Version 2 milestone:** the KG pipeline has been ported to OpenTelemetry Demo as a second system. See [the version 2 research and reproduction notes](docs/mas-v2.md) for the changes, evidence and limitations. The MAS-vs-RAG evaluation on OpenTelemetry is not yet performed; a revised comparison protocol is planned.

> **Provider portability:** [Bedrock configuration and validation status](docs/provider-portability.md) describes the additional provider. Live Bedrock inference remains unverified because the recorded account had zero inference quota.

An SRE diagnosis agent that reasons about a heterogeneous microservices cluster
(Google's **Online Boutique**) through a typed **Knowledge Graph in Memgraph** —
not raw `kubectl` output or a flat vector index. It performs Root-Cause Analysis by
**deterministic graph traversal**, which anchors the LLM and eliminates *structural
hallucination* (inventing dependency edges that don't exist).

The thesis compares two systems under strict fairness: a **vector-RAG baseline**
(control) and the proposed **Multi-Agent System (MAS-KG)**.

---

## Getting started

**Prerequisites:** [`uv`](https://docs.astral.sh/uv/), Docker, and a Git client.
API keys are only needed to run live evaluations (step 5) — steps 1–4 and the
offline reproduction below work without them.

```bash
# 1. Clone with the submodule (Online Boutique fork @ research/thesis)
git submodule update --init --recursive

# 2. Install dependencies (uv manages the venv from pyproject.toml / uv.lock)
uv sync

# 3. Secrets — copy the template and fill in your keys
cp .env.example .env        # ANTHROPIC_API_KEY (system) + DEEPSEEK_API_KEY (judge)

# 4. Start Memgraph (DB on bolt :7687 + Lab UI on http://localhost:3000)
cd infrastructure/memgraph && docker compose up -d && cd ../..

# 5. Build the Knowledge Graph — run phases IN ORDER (phase 1 clears the graph)
uv run python agent/kg_pipeline/phase1_proto_parser.py        --execute
uv run python agent/kg_pipeline/phase2_manifest_parser.py     --execute
uv run python agent/kg_pipeline/phase3_db_schema_extractor.py --execute
```

**Verify it works** — open the [Lab UI](http://localhost:3000) and run
`MATCH (n) RETURN count(n)` (expect 73 nodes), or regenerate the frozen reports
**offline, with no API calls**:

```bash
uv run python agent/mas_vs_baseline.py               # master comparison table
uv run python experiments/mas_vs_baseline_figures.py # the 5 result figures
```

To exercise the live agents (needs API keys): build the RAG corpus and run either
evaluation — see [Evaluation](#evaluation).

---

## Architecture

The KG is built once, then both systems answer the **same 56 queries** over it and
are compared head-to-head.

```
   cluster artifacts (submodule)             ┌───────────────────────────────┐
   protos · k8s manifests · scenarios        │  MAS-KG  (agent/mas/)          │
              │                               │  L0 deterministic KG tools     │
   agent/kg_pipeline/ phase1-3   ──►  Memgraph│  L1 KG-navigator (ReAct)       │
              │                      KG (7687) │  L2 MoE: topology·logs·persist │
              │                          │  ├─►│  L3 counterfactual validation  │
              ▼                          │     └───────────────┬───────────────┘
   agent/rag_corpus/  ChromaDB           │                     │
              │                          │     ┌───────────────▼───────────────┐
              └─►  agent/rag_agent/  ◄────┘     │  agent/mas_eval_runner.py      │
                   (RAG baseline)               │  agent/rag_eval_runner.py      │
                          │                     │  56 queries × 3 reps, T=0      │
                          └────────────────────►│  ├ detect_hallucination vs KG  │
                                                │  ├ judge_rca (DeepSeek judge)  │
                                                │  └ blast_radius_metrics        │
                                                └───────────────┬───────────────┘
                                       agent/mas_vs_baseline.py  ▼
                                       experiments/ (frozen JSON + figures + report)
```

---

## Project status

| Obj. | Goal | Status |
|---|---|---|
| **O1** | KG base (topology, dependencies, DB schema) in Memgraph | done — built & benchmarked (73 nodes / 85 rels / 20 CALLS) |
| **O2** | Diagnose the vector-RAG baseline (control group) | done — frozen ([analysis](docs/rag-evaluation/experiment_iteration_1_rag_baseline_analysis.md)) |
| **O3** | Design the Multi-Agent System over the KG | done — frozen `mas-v1.0` ([design](docs/tfg/diseno_mas_moe.md)) |
| **O4** | Fair comparison MAS-KG vs RAG (stats + ablations) | done — pilot n=12 ([results](docs/tfg/resultados.md)) + robustness n=56 ([extension](docs/tfg/resultados_v2.md)) |

---

## Results

Evaluated in two rounds over the same hypothesis: a **pilot** (12 queries) that
established the direction of the effect, and a **robustness extension** (56 queries)
that gave it statistical power and added healthy-system controls and a contamination
test. The citable result is the extension.

| Metric (56 queries × 3 reps, T=0) | RAG baseline | MAS-KG | Note |
|---|---|---|---|
| Judge score | 0.451 | **0.825** | p<0.0001, Cliff's δ=+0.50 |
| Root-cause hit | 23/56 | **47/56** | McNemar p<0.0001 (25 discordant pairs vs 1) |
| Blast-radius F1 (n=37) | 0.497 | **0.679** | p=0.015, δ=+0.30 |
| Ungrounded rate (macro) | 0.060 | **0.032** | better but **not** significant (p=0.145) |
| Ungrounded rate (micro) | 8.80 % | **3.65 %** | 2.4× lower, pooled over every claim |
| `Majority@3` / `Pass@3` | 41.1 % / 46.4 % | **83.9 % / 87.5 %** | same ~5 pp gap → not luck |
| Latency / tokens per query | 17 s / 1.8k | 43 s / 16.6k | 2.5× / 9.0× — still the largest effect |

The two aggregations tell different stories and both are reported. Pooled over every
claim, the MAS-KG is **2.4× lower** on ungrounded rate. But on the *narrow*
hallucination rate — which counts only false edges between services that **do** exist —
the two systems are **tied** (0.83 % vs 0.84 %): the baseline barely invents edges (4 in
total), it invents whole services (42 non-existent service mentions vs 21). That is
exactly why the ungrounded rate, which counts both, is the primary metric here. In the
pilot, whose claim mix was different, the narrow metric did separate them — **~8×**
(4.57 % → 0.57 %) — and the MAS-KG solved all 5 failure scenarios.

Ablations localize the merit: the **counterfactual layer is the hallucination
guardrail** — removing it multiplies hallucination ~6× — while the MoE layer does not
pay for itself on this set.

Two limits are reported with the same weight: **neither system recognizes a healthy
system** when the question sounds like a known incident (100 % false positives on the
no-op controls, both), and the perturbed condition shows observable memory recitation
in both architectures, by different mechanisms.

Full write-up: pilot in [`docs/tfg/resultados.md`](docs/tfg/resultados.md), extension
in [`docs/tfg/resultados_v2.md`](docs/tfg/resultados_v2.md), forensic detail in
[`docs/tfg/robustez_v2.md`](docs/tfg/robustez_v2.md) · figures in
`experiments/figures/` · stats in `experiments/comparison*.{json,md}`.
Every table and figure regenerates offline from the frozen JSON (no API).

---

## Demo

A Streamlit UI that runs the same query through **both systems side by side** — the
RAG baseline and MAS-KG — and scores every answer with the *same* pipeline the
evaluation uses (`detect_hallucination` against the KG, blast-radius F1 and the
DeepSeek judge). Built for the thesis defence.

```bash
uv run streamlit run agent/demo_ui.py      # http://127.0.0.1:8501
```

It has two modes, and only one of them needs a backend running:

| Mode | What it does | Needs |
|---|---|---|
| **Recorded** | Replays four curated scenarios (A–D) from `experiments/demo_traces/` | nothing — instant, no API cost |
| **Live** | Runs 3 real repetitions per system, RAG and MAS in parallel (~3–5 min per query) | Memgraph, Ollama (RAG embeddings) and the keys in `.env` |

Scenario **D** (perturbed graph) is always replayed from a recording. The sidebar
keeps a history of queries and links the full benchmark results (n=56) and figures.

For live mode, start the backends first:

```bash
cd infrastructure/memgraph && docker compose up -d && cd ../..
ollama serve                               # embeddings for the RAG baseline
```

Recordings are regenerated with `uv run python agent/record_demo_traces.py`.

### Sharing it over a tunnel

`.streamlit/config.toml` is already configured to work behind a tunnel
(`enableCORS = false`, `enableXsrfProtection = false`, bound to `127.0.0.1`), so a
second terminal is all it takes:

```bash
cloudflared tunnel --url http://localhost:8501   # prints a https://….trycloudflare.com URL
# or, with an ngrok account already configured:
ngrok http 8501
```

> **The tunnel has no authentication.** Anyone holding the URL can use it, including
> **Live** mode, which spends real Anthropic and DeepSeek credits. Share it privately,
> prefer Recorded mode, and close the tunnel (`Ctrl+C`) when the session ends. It only
> works while your machine and both terminals stay up.

If the browser hangs, check that only one Streamlit process is bound to the port
(`netstat -ano | findstr :8501` on Windows).

---

## Evaluation

```bash
# RAG baseline — build the corpus once, then evaluate
uv run python agent/rag_corpus_builder.py
uv run python agent/rag_eval_runner.py                 # 12×3 with judge

# MAS-KG — full system + the 3 ablations (resumable; checkpoints per question)
uv run python agent/mas_eval_runner.py                 # full
uv run python agent/mas_eval_runner.py --single-agent      # ablation: no MoE
uv run python agent/mas_eval_runner.py --no-counterfactual # ablation: no L3
uv run python agent/mas_eval_runner.py --no-memory         # ablation: no Finding store

# Compare + regenerate figures (offline, no API — reads frozen JSON only)
uv run python agent/mas_vs_baseline.py                 # MAS vs baseline
uv run python agent/mas_vs_baseline.py --ablations     # full vs each ablation
uv run python experiments/mas_vs_baseline_figures.py   # 5 figures
uv run python agent/rag_eval_runner.py --from-json     # baseline report, offline
```

Live runs need API keys (`.env`) and a running Memgraph; the comparison and figure
scripts do not.

---

## Repository layout

```
agent/
├── kg_pipeline/           # KG extractors phase1-3 (build the graph)
├── mas/                   # MAS-KG: L0 tools, navigator, MoE specialists,
│                          #   orchestrator, counterfactual, memory
├── rag_agent/ rag_corpus/ # RAG baseline agent + corpus construction
├── mas_eval_runner.py     # CLI: MAS evaluation (+ ablation flags, resumable)
├── mas_vs_baseline.py     # CLI: paired stats — Wilcoxon/bootstrap/Cliff's δ/McNemar
├── rag_eval_runner.py     # CLI: RAG evaluation (+ --from-json offline)
├── rag_corpus_builder.py  # CLI: build the ChromaDB corpus
├── demo_ui.py             # CLI: Streamlit demo — RAG vs MAS-KG side by side
├── demo_common.py         #   shared scoring/aggregation for the demo
├── demo_scenarios.py      #   the four curated scenarios (A–D)
└── record_demo_traces.py  # CLI: pre-compute the demo recordings

.streamlit/                # demo theme + tunnel-friendly server settings

knowledge_graph/           # generated .cypher per phase
experiments/               # frozen results (JSON), reports, figures, scenarios
specs/                     # Spec-Driven Development: constitution + 001 (MAS) + 002 (eval)
infrastructure/
├── memgraph/              # docker-compose stack (DB + Lab UI)
└── k8s-cluster/           # submodule: Online Boutique fork @ research/thesis
docs/
├── tfg/                   # thesis chapters: diseno_mas_moe.md, resultados.md
├── kg/                    # KG technical docs per extractor (Spanish)
├── rag-evaluation/        # baseline iteration analyses
├── architecture/ planning/ # diagrams, roadmap, scope
└── bitacora/              # daily work logs (N_weekday_DD-MM-YY.md)
legacy/                    # pre-RAG experiments, kept for reference only
```

---

## Conventions

[Conventional Commits](https://www.conventionalcommits.org/). Agent guidance for
this repo lives in [`CLAUDE.md`](CLAUDE.md); engineering is specced before it is
coded — start at [`specs/constitution.md`](specs/constitution.md).
