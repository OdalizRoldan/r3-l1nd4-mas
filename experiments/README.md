# `experiments/` — evaluation artifacts & post-processing

Holds the **frozen evaluation outputs** (the numbers the thesis reports) and the
**pure post-processing scripts** that turn them into stats and figures.

> **Reproducibility rule.** The analysis scripts here read frozen JSON **only** —
> they never call the API or the KG (constitution RNF2/RNF4). So they can be
> re-run any time without perturbing the frozen systems, and the figures/stats
> are fully regenerable from the committed JSON.

---

## Frozen vs regenerable

**Frozen (committed to git — do not edit by hand):**
- `*_results*.json` — raw per-question eval outputs (MAS and RAG baseline).
- `comparison*.json` / `comparison*.md` — paired-stats outputs.
- `eval_set_v2*.json`, `fault_scenarios/` — the evaluation inputs (queries + ground truth + injected-fault captures).
- `rag_baseline_report*.md` — offline reports.

**Regenerable (git-ignored — safe to delete, rebuilt on demand):**
- `chroma_db/` — the vector store (rebuild with `agent/rag_corpus_builder.py`).
- `smoke/` — smoke-run outputs.
- `*.partial.jsonl` — resumable-runner checkpoints.
- `mas_findings.jsonl` — the MAS working-memory trace.
- `*.log` — run logs.

### Naming suffixes on result files
| Suffix | Meaning |
|---|---|
| *(none)* | v1 — the original 12-question set |
| `__v2` | frozen benchmark v2 (~56 questions, multi-model grid) |
| `__perturbed` | perturbed-graph condition (contamination test) |
| `_single-agent` / `_no-counterfactual` / `_no-memory` | MAS ablations |
| `_s4` | scenario-4-specific run |

---

## Post-processing scripts

All run as `uv run python experiments/<script>.py`. Pure offline, seed-fixed,
reproducible. They derive the repo root from their own location — if you move
them into a subfolder, fix the `Path(__file__).parent.parent` line accordingly.

| Script | Reads | Produces |
|---|---|---|
| `mas_vs_baseline_figures.py` | `*results*.json` (v1) | `figures/fig1_headline_quality.png`, `fig2_cost_latency_tokens.png`, `fig3_hallucination_per_question.png`, `fig4_rootcause_matrix.png`, `fig5_ablations.png` |
| `benchmark_v2_analysis.py` | `*_v2.json`, `*_perturbed.json` | `comparison_v2.json` + `comparison_v2.md` (BEN-012 paired stats); `--selftest` self-checks |
| `benchmark_v2_figures.py` | `comparison_v2.json` | `figures/fig6_v2_cliffs_delta.png`, `fig7_v2_fp_controls.png`, `fig8_v2_perturbation.png`, `fig9_v2_majority_pass.png` |
| `rag_baseline_figures.py` | `rag_baseline_results.json` | `figures/fig1_score_vs_hallucination.png`, `fig2_s4_rep_instability.png`, `fig3_blast_f1_valid_subset.png` |

The paired-stats table itself (Wilcoxon / bootstrap CI / Cliff's delta /
McNemar) is produced by `agent/mas_vs_baseline.py`, not by scripts here.

---

## Notes
- A future reorg may split this folder into `analysis/` (code) + `results/` +
  `eval_sets/` — deferred to avoid touching frozen-artifact paths mid-thesis.
  See `docs/planning/refactor_estructura.md` (Tier 1).
- `figures/` also holds the KG diagrams exported for the thesis
  (`fig1_diagrama_contexto` etc. live under `docs/tfg/latex/figures/`, not here —
  don't confuse the two figure sets).
