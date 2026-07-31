# `agent/` — code map & how to run

All Python code lives here: the two systems under comparison (MAS-KG and the
RAG baseline), the KG construction pipeline, and every runnable entry point
(eval runners, stats, the defense demo, smoke tests).

> **Read the import rule below before moving any file.** The current layout
> depends on scripts sitting directly in `agent/`.

---

## The import rule (why the layout is flat)

Every script is run as `uv run python agent/<script>.py`. Python puts the
script's own directory (`agent/`) on `sys.path[0]`, so sibling packages resolve
as top-level imports:

```python
from mas.agent import MasAgent          # -> agent/mas/agent.py
from rag_agent.kg_client import KGClient # -> agent/rag_agent/kg_client.py
```

**This only works because the scripts live directly in `agent/`.** Moving a
script into a subfolder (e.g. `agent/eval/mas_eval_runner.py`) makes
`sys.path[0]` become `agent/eval/`, and `from mas.agent import ...` breaks.
Subdividing this folder requires first making the code an installable package —
see `docs/planning/refactor_estructura.md` (Tier 1).

The one exception: `kg_pipeline/phaseN_*.py` scripts live in `agent/kg_pipeline/`
and are run from there, so they use a `try/except ImportError` fallback to
import their own package siblings both ways.

---

## Packages (the library code)

| Package | What it is |
|---|---|
| `kg_pipeline/` | KG construction. `phase{1,2,3}_*.py` extractors + `phase4_benchmark_runner.py` (curated query set) + `system_profile.py` (loads `config/system_profile.yaml`). Run phases IN ORDER — phase 1 clears the graph. |
| `mas/` | The **MAS-KG** system (the proposal). L0 deterministic tools (`kg_tools`, `log_tools`), L1 ReAct navigator (`navigator`, `agent`), L2 MoE (`specialists`, `orchestrator`, `memory`), L3 `counterfactual`. |
| `rag_agent/` | The **RAG baseline** (`agent`, `retriever`, `prompts`, `types`) **plus shared infrastructure** used by both systems: `kg_client`, `llm`, `config`, `evaluation`. (The shared/baseline mixing is a known smell — see Tier 1 `common/` extraction.) |
| `rag_corpus/` | Builds the ChromaDB corpus for the baseline: per-source chunkers (`proto_chunks`, `k8s_chunks`, `docs_chunks`, `static_chunks`), `embeddings` (Ollama), `indexer`, `scenarios`. |

---

## Entry points (the runnable scripts)

Grouped by purpose. All run as `uv run python agent/<script>.py`.

### Evaluation & stats
| Script | Purpose |
|---|---|
| `rag_corpus_builder.py` | Build the ChromaDB corpus (baseline artifact) |
| `rag_eval_runner.py` | RAG evaluation; `--from-json` regenerates the report offline |
| `mas_eval_runner.py` | MAS evaluation; resumable; ablations `--single-agent` / `--no-counterfactual` / `--no-memory`; `--fresh` ignores the checkpoint |
| `mas_vs_baseline.py` | Paired stats: Wilcoxon / bootstrap CI / Cliff's delta / McNemar |
| `benchmark_v2_builder.py` | Builds the v2 evaluation set |
| `rag_baseline_agent.py` | One-off CLI to run the baseline agent on a scenario |

Post-processing (figures/analysis) lives in `experiments/analysis/` — see
`experiments/README.md`.

### Perturbation
| Script | Purpose |
|---|---|
| `perturb_world.py` | Generates the perturbed KG / corpus (benchmark v2 contamination test) from a renamed system profile |

### Demo (defense UI)
| Script | Purpose |
|---|---|
| `demo_ui.py` | Streamlit UI comparing RAG vs MAS-KG. `demo_common.py` (shared scoring), `demo_scenarios.py` (A-D config) |
| `record_demo_traces.py` | Pre-computes the recorded scenario traces |
| `mas_demo_cli.py` | Terminal demo of a single MAS diagnosis |

See **Running the demo** below for the launch checklist.

### Smoke / e2e tests (dev verification, tied to spec task IDs)
| Script | Validates |
|---|---|
| `mas_smoke.py` | MAS-012 — Capa 0 (L0) KG/log tools |
| `mas_s4_e2e.py` | M2 / CA1 — MAS-single resolves scenario S4 (entity-blindness) |
| `mas_moe_e2e.py` | M3 — full MoE resolves S4, consults >= 2 modality specialists |
| `mas_12q_smoke.py` | MAS-035 / CA2 — MoE yields a non-empty RCA for all 12 queries E2E |
| `mas_counterfactual_test.py` | MAS-040 — counterfactual validator (deterministic, no LLM) |
| `mas_ablation_smoke.py` | MAS-041 / CA3 — every ablation flag runs to completion on S4 |
| `mas_model_smoke.py` | Per-model tool-calling check (benchmark v2 multi-model grid) |

---

## Running the demo (checklist)

The demo's live mode runs both systems for real, so it needs their backends up.
Recorded mode (scenarios A-D) is pre-computed and needs less.

1. **Memgraph** (both modes consult it):
   ```bash
   cd infrastructure/memgraph && docker compose up -d
   ```
2. **Ollama** (live mode & free-text queries only — the RAG baseline embeds each
   query via Ollama, separate from the generation LLM):
   ```bash
   ollama serve            # or open the Ollama app (stays in the tray)
   ```
   `demo_ui.py` checks this at run time and shows an actionable error if it is
   down (see `demo_common.check_ollama_ready`).
3. **Launch** from the repo root, binding to IPv4 explicitly:
   ```bash
   uv run streamlit run agent/demo_ui.py --server.address 127.0.0.1
   ```
   Open **`http://127.0.0.1:8501`** — not `localhost` (IPv6 `::1` resolution
   hangs the page against an IPv4-only server).

**Gotchas:**
- Ensure only **one** Streamlit process holds `:8501` before each run
  (`netstat -ano | findstr :8501`) — two processes fighting for the port cause
  intermittent load failures.
- Scenario **D (perturbed graph) is always recorded** — running it live would
  require rebuilding Memgraph mid-session (phase 1 does `DETACH DELETE`).
- Free-text queries always run **live** and yield partial metrics (no ground
  truth to score against).

---

## See also
- `docs/planning/refactor_estructura.md` — the planned reorg of this folder (Tier 1).
- `../CLAUDE.md` — project overview, KG conventions, MAS architecture rationale.
- `../README.md` — getting started & the offline reproduction path.
