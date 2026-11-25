# Plan — 008 · Evaluation on RCAEval (HOW)

> Implements `spec.md`. System under test: `specs/007-redesign-v2/`.

## 1. Data handling

- Download RE1, RE2, RE3 with the official RCAEval tooling or the published
  archives into `data/rcaeval/<dataset>/` (gitignored); record archive URLs,
  sizes and sha256 in `experiments/v2/data_manifest.json`.
- Downloaded content is untrusted: no code from it is executed; parsing scripts
  live in `agent_v2/` and run with `python -I`; each archive extracted into its
  own empty directory.
- E0 inspection report (`experiments/v2/data_schema.md`): columns of
  `metrics.json`/CSV, `logs.csv`, `traces.csv` per system; whether spans exist
  for datastores (Redis, MongoDB, MySQL) and for the load generator; time
  units; service naming per system. This answers which dependencies are
  untraced (input to H2 tags and to the KG reference).

## 2. Case registry and anonymization

`experiments/v2/cases.csv`: opaque id (random, seeded), dataset, system,
GT service, fault, rep, split (dev/test), H2/H3 tags. The mapping to directory
names is stored only in this file and never passed to the runner's model
context. The runner receives the opaque id and the L0 cache.

Split: dev = RE2-OB rep 1 (30 cases); test = everything else. Dev and test
share (service, fault) combinations in OB; reported as a limitation, and SS/TT
are untouched by development.

## 3. Runner

`agent_v2/run.py --system --arm --model --split [--perturbation]`:

- Resumable JSONL checkpoint per (case, arm, model, rep).
- Per record: output JSON, `format_failure`, budget usage, tokens, cost,
  latency, provider metadata, commit, config hashes, L0 cache sha256, leak-test
  result.
- Budgets from `config/v2/budgets.yaml`, identical for every arm.
- Order randomized per (arm, model) with a fixed seed to avoid time-of-day
  effects on the vLLM endpoint.

## 4. Scoring and statistics

`agent_v2/scoring/` (no LLM imports; enforced by 007 RDS-055):

- AC@k, Avg@5 identical to RCAEval's `Evaluator` (verified on classical
  outputs).
- Secondary metrics per spec §3.
- `agent_v2/stats/`: case-level aggregation, cluster bootstrap by
  (system, service, fault), McNemar, logistic regression / GEE, Holm, TOST.
- Output `experiments/v2/results/*.json`, then 007 `macros.py`.

## 5. Healthy controls

From each test case take a window of the same length entirely before
`inject_time - W_n` (no overlap with the anomalous or normal window used for
that case). If the pre-injection segment is too short, the case has no healthy
control (count reported).

## 6. Cost estimate (to refine after E1)

Approximate run counts on the test split (330 cases):

- Factorial A1-A4, 2 models, all systems: 330 x 4 x 2 = 2 640.
- Extra arms A5-A9 (+A10), OB test only, 2 models: 90 x 6 x 2 = 1 080.
- Main arms on 2 further models: 330 x 3 x 2 = 1 980.
- Non-determinism and perturbation subsets: about 600.

Total about 6 300 LLM runs. Tokens per case measured in E1; the plan is
re-scoped (drop TT or extra models) before E2 if the projected cost exceeds
the budget the user sets.

## 7. Arms mapping to 007 configuration

`config/v2/arms.yaml`:

```yaml
A1: {architecture: single,       knowledge: kg,      l3: consistency}
A2: {architecture: hierarchical, knowledge: kg,      l3: consistency}
A3: {architecture: single,       knowledge: rag,     l3: consistency}
A4: {architecture: hierarchical, knowledge: rag,     l3: consistency}
A5: {architecture: hierarchical, knowledge: kg_text, l3: consistency}
A6: {architecture: hierarchical, knowledge: none,    l3: consistency}
A7: {architecture: hierarchical, knowledge: kg,      l3: off}
A8: {deterministic: l0_prerank}
A9: {architecture: hierarchical, knowledge: kg,      l3: consistency, drop_modality: [metrics|logs|traces]}
A10: {architecture: hierarchical, knowledge: kg,     l3: interventional}
B1: {classical: [baro, baro_ms, rcd, circa, pdiagnose, microrank, tracerca]}
B2: {simple_harness: true}
B3: {contemporary: openrca|flow_of_action}
```
