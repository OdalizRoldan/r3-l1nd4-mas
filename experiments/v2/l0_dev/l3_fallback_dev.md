# RCE-041: L3 fallback (no traces) on dev, no LLM

Split: RE2-OB rep 1 (dev, 30 cases), the same L0 caches as RCE-008 (parameters version 2,
params sha256 `3a7e246078be...`, variant `main`). Each cache is replaced by its no-traces
view (`agent_v2/evidence/no_traces.py`) and L3 runs in fallback mode on the declared
topology of the OB KG (`declared_edges_for("OB")`: 15 edges, every one with a non-trace
source). This is what arm A9t sees on OB. Script:
`uv run python -m agent_v2.validation.dev_report --cache-root <cache> --split dev --system OB --drop-traces`.
Full per-case output: `l3_fallback_dev.json` in this folder.

`tol` is frozen at 15 s (RCE-008); the other rows are shown for context only, not for tuning.

## Grid

```
G_obs     tol  CONF  INC  REJ  wrongRej  |A8b|  A8 AC@1/3/5      A8b AC@1/3/5
declared    0    15    5   10      0.76    2.1  0.33/0.83/0.97   0.53/0.67/0.67
declared   15    22    6    2      0.58    3.4  0.33/0.83/0.97   0.47/0.80/0.90
declared   30    24    6    0      0.51    3.9  0.33/0.83/0.97   0.47/0.87/0.97
declared   60    24    6    0      0.39    4.6  0.33/0.83/0.97   0.47/0.87/0.97
```

Columns as in `l3_a8b.md`. A8 here is the pre-ranking without traces. Reference, trace mode
on the same cases (`l3_a8b.md`, strict, tol 15): 24 / 6 / 0, wrongRej 0.59, A8 0.37/0.93/1.00,
A8b 0.50/0.93/1.00 (re-run on this branch: identical).

## Findings

1. **Two false rejections at the frozen tol (2/30).** Both are rejections by `adservice`,
   anomalous at onset 0 in the two cases (currencyservice socket; checkoutservice loss).
   In trace mode `adservice` has no spans in strict `G_obs`, so it cannot reject; in the
   declared topology it is a callee of `frontend`, a node of the graph, and it can. In the
   checkoutservice case the true service's onset also moves from 0 (a trace edge) to 21 s
   (its first metric) once traces are dropped. tol 30 s removes both; tol is not retuned.
2. **The filter keeps its power.** 58 % of the wrong anomalous candidates are rejected
   (59 % in trace mode); A8b AC@1 0.47 against A8 0.33 without traces.
3. **The 6 INCONCLUSIVE verdicts are the same kind as in trace mode**: "no symptomatic
   entry service" (frontend quiet). None comes from topology.
4. RE2-SS has no dev split (all 90 cases are test, `experiments/v2/cases.csv`) and no KG
   yet (RCE-040): it was not run. Without a KG, L3 on SS is fallback/none (REJECTED only
   for a service with no anomaly, INCONCLUSIVE otherwise).

## Open for the author

- Accept the 2/30 false-rejection rate of the fallback at tol 15 s, or approve a separate
  fallback tol (30 s is the smallest value without false rejections on this dev set).
- Whether the declared topology may come from the KG in the RAG arm of A9t (A9t-A4): L3 is
  shared by both arms, as `G_obs` is in trace mode, but in A9t its graph is KG-derived.

**Decision (2026-12-16, author):** separate fallback tol of 30 s (`l3.tol_fallback_s` in
`config/v2/arms.yaml`); trace mode keeps 15 s. A9t-A4 using the KG-derived declared topology is
accepted; no fallback sentence in the system prompt.
