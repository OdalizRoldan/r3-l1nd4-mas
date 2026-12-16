# agent_v2

MAS v2 (spec `specs/007-redesign-v2/`), evaluated on RCAEval (spec `specs/008-rcaeval-evaluation/`).
v1 lives in `agent/` and is frozen at tag `v1.0-online-boutique`; nothing here imports from it.

| Module | Content |
|---|---|
| `data/rcaeval.py` | Discovers RCAEval cases on disk (`<dataset>-<system>/<service>_<fault>/<rep>/`) |
| `data/registry.py` | Anonymized case registry -> `experiments/v2/cases.csv` (opaque ids, dev/test split, quality flag) |
| `data/quality.py` | Data-quality flag per case (`ok` / `truncated` / `reduced_workload`), rule in spec 008 plan 2.1 |
| `scoring/sensitivity.py` | Sensitivity analysis: metrics of a result JSON on all cases vs `quality_flag == ok` |
| `reporting/macros.py` | Run directories -> LaTeX macros and booktabs table with provenance (RDS-070) |
| `perturbation/leak_test.py` | Blocking leak test: no case label (and, for perturbed runs, no original name) in model inputs |
| `kg/` | Multi-source KG per system (S1 manifests, S2 code via tree-sitter, S3 protos, S4 dev-split traces, S5 curated) with provenance, Memgraph loader and validator (P/R/F1, constraints, inter-annotator kappa); see `kg/README.md` |

## Reporting (RDS-070)

`reporting/macros.py` turns run directories into LaTeX macros and a booktabs table, with no
LLM, API or KG access:

```bash
uv run python -m agent_v2.reporting.macros experiments/v2/runs/<run_a> experiments/v2/runs/<run_b> \
    --out ../docs-r3l1nd4/generated/results_macros.tex \
    --table-out ../docs-r3l1nd4/generated/results_table.tex
```

- Names: `res-<split>-<arm>-<model>[-p<level>]-<metric>-<dataset>-<system>`, e.g.
  `\NUM{res-test-a2-gptoss120b-ac1-re2-ob}`. Metrics: `n`, `nreps`, `ac1`, `ac3`, `avg5`
  (non-scored outcomes count as misses), `ans-n`, `ans-ac1`, `ans-ac3`, `ans-avg5`
  (answered view), `nscored`, `nff`, `nerr`, `nabst`, `nnoinc`, `tokin`, `tokout`, `tok`,
  `wall` (per case). The `res-` prefix keeps them apart from the baseline macros of the docs
  repo (`generated/macros.tex`); both files load in either order after `shared/todo.tex`.
- Every value is preceded by `% <path> | <key> | <commit> | sha256:<hash>` lines (hash of
  the LF-normalized file, equal to the committed blob).
- Unit of analysis is the case: repetitions of a case are averaged first; each model is a
  separate group (factor), never a replicate.
- Refused: test split without `--allow-test`; runs of one arm with different config hashes;
  cases outside the declared split; unbalanced repetitions; sources not committed without
  `--allow-dirty`; overwriting a file this tool did not write.

Rules: downloaded data is untrusted (scripts run with `python -I`, nothing from `data/` is imported
or executed); the case registry is read by scoring code only, never by prompt-building code.

Tests: `uv run python -m unittest discover -s tests/v2 -t .` (offline, synthetic fixtures).
