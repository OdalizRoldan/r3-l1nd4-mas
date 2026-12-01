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

**Decision (author, 2026-12-01, RCE-003).** The split stays as specified:
RE2-OB 30 dev (rep 1) / 60 test; RE2-SS and RE2-TT are entirely test (90 + 90),
so the two systems remain untouched by development. A proposal to apply the
rep-1 rule to SS/TT was considered and rejected. Rep 1 of OB has exactly one
case per (service, fault) cell, so the dev split is stratified by construction;
the rule is deterministic and needs no split seed (the only seeded element is
the opaque-id salt `r3l1nd4-v2`, `agent_v2/data/registry.py`). Opaque ids are
the salted hash of the case key; they did not change when SS/TT were added and
the quality flag was introduced, and `tests/v2/test_quality_sensitivity.py`
pins every id, the split counts and the flags of the committed `cases.csv`.

### 2.1 Data-quality flag and sensitivity analysis

Decision (author, 2026-12-01): cases with degraded telemetry are **kept in the
main analysis** and **also analysed separately** as a pre-declared sensitivity
analysis (all cases vs `quality_flag == ok`). `cases.csv` carries
`quality_flag` in {`ok`, `truncated`, `reduced_workload`}, computed from the
data by `agent_v2/data/quality.py` (never hand-listed), precedence
truncated > reduced_workload > ok:

- `truncated`: some modality (metrics = `metrics.csv` rows with a time,
  logs = `logts.csv`, traces = `tracets_lat.csv`) starts after
  `inject_time - 600 s` or ends before `inject_time + 600 s`, i.e. more than
  120 s of a 720 s half-window missing.
- `reduced_workload`: the services that emit spans (prefixes of the
  `tracets_lat.csv` columns) cover less than 90 % of the system's reference set
  (services present in more than half of that system's cases).

Result on RE2 (270 cases): 5 `truncated`, 12 `reduced_workload`, 253 `ok`.
The 12 reduced cases are exactly the RE2-TT cases of `data_schema.md` section 5.
The truncated set is the 3 RE2-OB cases named there plus 2 RE2-TT cases:
ts-order-service_delay/1 (logs and traces end at +425 s; `data_schema.md` had
flagged it from a last-line check only) and ts-train-service_socket/1 (no log
line before +113 s, traces end at +563 s). The next-worst case,
ts-order-service_cpu/3 (traces end at +624 s), stays `ok`.
Decision (author, 2026-12-01): the two extra RE2-TT truncated cases are
confirmed and enter the sensitivity analysis under the rule as is (5 truncated
+ 12 reduced_workload). The 600 s coverage margin is the rule's single
parameter; it was chosen so that the three RE2-OB cases named by the schema
inspection are caught, and the nearest case left `ok` is RE2-TT
ts-order-service_cpu/3 (+624 s). It was fixed before any LLM run and is not
tuned further. (The 90 % span-service share of the reduced-workload rule is
not binding: flagged cases have 20-21 of 27 services, all others 27.)

`agent_v2/scoring/sensitivity.py` recomputes AC@1..5 / Avg@5 of any result
JSON with `per_case[].hits` on all cases and on `ok` cases only (completed
cases and failures-as-misses), optionally per split. It is post-processing
only and is part of the analysis in section 4.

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
- Data-quality sensitivity (section 2.1): every primary result is reported on
  all cases (main analysis) and on `quality_flag == ok` cases
  (`agent_v2/scoring/sensitivity.py`); both versions are in the results JSON.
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
