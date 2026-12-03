# agent_v2

MAS v2 (spec `specs/007-redesign-v2/`), evaluated on RCAEval (spec `specs/008-rcaeval-evaluation/`).
v1 lives in `agent/` and is frozen at tag `v1.0-online-boutique`; nothing here imports from it.

| Module | Content |
|---|---|
| `data/rcaeval.py` | Discovers RCAEval cases on disk (`<dataset>-<system>/<service>_<fault>/<rep>/`) |
| `data/registry.py` | Anonymized case registry -> `experiments/v2/cases.csv` (opaque ids, dev/test split, quality flag) |
| `data/quality.py` | Data-quality flag per case (`ok` / `truncated` / `reduced_workload`), rule in spec 008 plan 2.1 |
| `scoring/sensitivity.py` | Sensitivity analysis: metrics of a result JSON on all cases vs `quality_flag == ok` |
| `perturbation/leak_test.py` | Blocking leak test: no case label (and, for perturbed runs, no original name) in model inputs |
| `kg/` | Multi-source KG per system (S1 manifests, S2 code via tree-sitter, S3 protos, S4 dev-split traces, S5 curated) with provenance, Memgraph loader and validator (P/R/F1, constraints, inter-annotator kappa); see `kg/README.md` |

Rules: downloaded data is untrusted (scripts run with `python -I`, nothing from `data/` is imported
or executed); the case registry is read by scoring code only, never by prompt-building code.

Tests: `uv run python -m unittest discover -s tests/v2 -t .` (offline, synthetic fixtures).
