# Spec — 008 · Evaluation on RCAEval

> **WHAT** and **WHY**. Governed by `specs/constitution.md` (amended by 007
> RDS-001). Consumes the system of `specs/007-redesign-v2/`. Activated from the
> parked draft `specs/_borrador-rcaeval/spec.md` (20-11-26), which is kept as
> history; its section 4 (arms) is replaced here by the v2 design.
> Status: proposed (25-11-26).

Source: Pham et al., *RCAEval: A Benchmark for Root Cause Analysis of
Microservice Systems with Telemetry Data*, WWW Companion '25 (arXiv
2412.17015v5), local copy `docs/benchmarks/RCAEval_paper.pdf`. Repo:
`github.com/phamquiluan/RCAEval`.

## Purpose (WHY)

v1 was evaluated on 12 hand-written queries over one system, with ground truth
written by the author and an LLM judge (C2, C4, C6, C10). RCAEval provides
injected faults whose labels are known by construction and independent of our
KG, on three systems with metrics, logs and traces. This spec defines a
pre-registered, judge-free, multi-model evaluation on it.

## 1. Benchmark

| Dataset | Cases | Telemetry | Faults |
|---|---|---|---|
| RE1 | 375 | metrics only | CPU, MEM, DISK, DELAY, LOSS |
| RE2 | 270 (90/system = 6 faults x 5 services x 3 reps) | metrics + logs + traces | CPU, MEM, DISK, SOCKET, DELAY, LOSS |
| RE3 | 90 | metrics + logs + traces | F1-F5 code-level (stack traces) |

- Systems: Online Boutique (OB), Sock Shop (SS), Train Ticket (TT).
- Modalities per system (verified in E0 on 2026-11-25, see
  `experiments/v2/rcaeval_data_notes.md`): OB and TT ship traces; **Sock Shop
  ships no traces in RE2** (README marks them N/A; sampled cases contain only
  metrics and logs). Decision (2026-11-25): **OB and TT are the core systems**
  with all three modalities; **SS is a dedicated "no-traces" experiment**, where
  topology is absent from the telemetry and only the knowledge source can supply
  it (direct test of H2/H3). In SS the trace evidence agent is disabled for all
  arms, and L3 falls back to validating against the declared topology of each
  arm's knowledge source (KG or RAG-retrieved), reported as a stated limitation.
- Metrics: AC@k and Avg@5 at service level; the `Evaluator` also exposes
  `chance_accuracy` and `lift`.
- Size: RE2 4.21 GB, RE3 534 MB, RE1 390 MB.
- Per case: `metrics.json`, `inject_time.txt`, `logs.csv`, `traces.csv`
  (RE2/RE3). Exact schemas verified in E0.
- Ground truth = injected service (and fault type / code location in RE3),
  independent of the KG.
- Leak: directory names `{benchmark}_{service}_{fault}_{n}` contain the answer.
  Case ids are anonymized and no path reaches any model.

## 2. Arms

All arms consume the same L0 evidence cache and the same window.

**Core 2x2 factorial** (substrate x architecture), all with L3:

| | single agent | hierarchical |
|---|---|---|
| KG | A1 | A2 (proposed system) |
| RAG | A3 | A4 (main baseline) |

**Extra arms:**

| Arm | Purpose |
|---|---|
| A5 KG-as-text (hierarchical) | structure vs query access |
| A6 no knowledge source (hierarchical) | value of any topology source |
| A7 A2 without L3 | value of L3 |
| A8 L0-only (no LLM) | value of the LLM over deterministic evidence |
| A9 modality leave-one-out (A2 minus metrics / logs / traces agent) | per-modality contribution |
| A10 A2 with interventional L3 (optional, CIRCA-style) | genuinely interventional validation |
| B1 RCAEval classical: BARO, BARO multi-source, RCD, CIRCA, PDiagnose, MicroRank, TraceRCA | non-LLM state of the art |
| B2 simple-harness LLM agent | strong simple agent ("free to look") |
| B3 contemporary LLM RCA agent (OpenRCA or Flow-of-Action, if runnable) | LLM state of the art |
| B0 random / chance | floor |

Persistence agent and the "no memory" ablation are removed (007).

**Model grid.** Models admitted by the 007 gate: Sonnet 4.6, gpt-oss-120b,
Qwen3.8-27B, Mistral-Small-4-119B; Gemini optional, deferred.

- Full factorial + extra arms: 2 models = Sonnet 4.6 and one open model chosen
  at the E1 gate (default gpt-oss-120b).
- Main arms (A2, A4, B2) on all admitted models.
- Extra arms A5-A10 on OB only.

## 3. Metrics (no LLM in the scoring chain, C6)

- **Primary:** AC@1, AC@3, Avg@5 at service level, from the `ranking` field.
- **Secondary:**
  - RE3 fine-grained indicator where available.
  - Structural hallucination: `claimed_edges` not in the 007 reference
    topology.
  - Citation validity: share of `evidence_ids` that resolve in the L0 cache.
  - Healthy-control false-positive rate (C5): `status != no_incident` on
    normal-only windows.
  - L3 false-rejection rate: L3 rejected the GT service.
  - Abstention rate, `format_failure` rate.
  - Tokens, cost, latency per case; successes per 1k tokens (cost-effectiveness).
- Free-text explanations are not scored.

## 4. Statistics (C4, C11)

- **Unit of analysis = injection case.** Repetitions (T=0, pre-declared subset)
  are averaged per case before any test.
- **Clustering.** RE2 repetitions of the same (system, service, fault) are
  correlated; resampling and standard errors are clustered on that group.
- **Paired, within model:** exact McNemar on AC@1; cluster bootstrap (10 000
  resamples, fixed seed) CI95% for differences in AC@1, AC@3, Avg@5,
  stratified by (system, fault).
- **Across models:** model is a factor, never a replicate. Per-model analyses,
  plus a logistic regression `hit ~ arm * model + system + fault` with cluster
  robust SE (or GEE) to test the H5 interaction.
- **Multiplicity:** Holm over the pre-registered family (H1-H7).
- **Equivalence:** any "no difference" or "robust" claim needs TOST with a
  pre-declared margin (default ±5 pp AC@1); otherwise the wording is "not
  shown to be equivalent".
- **Non-determinism:** 20 cases x 3 runs per main arm and model; report
  per-case agreement.

## 5. Perturbation (C11)

Single rename map across KG, RAG corpus, telemetry and prompts (007 FR15);
leak test is a hard gate (0 original names). Two levels: neutral and plausible.
Run on OB test cases for A2 and A4 with the two factorial models. Report the
original-vs-perturbed difference with TOST (margin pre-declared). The
difference also estimates contamination from pretraining on OB.

## 6. Stages

| Stage | Content | LLM | Cases |
|---|---|---|---|
| E0 | Download, schema inspection, adapter, anonymization, L0 cache, KG per system + validation, classical baselines on RE2+RE3 (and RE1) | no | 360 (+375) |
| E1 | Development only on RE2-OB rep 1: prompts, budgets, windows, admission gate, open-model choice; then freeze (tag) and pre-register | yes | 30 |
| E2 | Test OB: RE2-OB reps 2-3 + RE3-OB; gate vs chance and BARO | yes | 90 |
| E3 | Train Ticket (core): RE2-TT + RE3-TT; needed for H4 | yes | 120 |
| E4 | Sock Shop no-traces experiment: RE2-SS + RE3-SS, trace agent off, L3 fallback | yes | 120 |

Healthy controls: one normal-only window per test case, cut entirely before
`inject_time` (C5).

## 7. Pre-registration

Before E2: hypotheses H1-H7 (007), metrics, family for Holm, TOST margins,
budgets, windows, model list and arms frozen in
`experiments/v2/preregistration.md`, committed and tagged
`v2.0-redesign-prereg` by the user. Deviations are logged, never silent.

## Acceptance criteria

| ID | Criterion | Objection |
|---|---|---|
| CE1 | GT comes only from RCAEval labels; no KG or LLM in scoring. | C2, C6 |
| CE2 | No directory name or path reaches any model (test over logged inputs). | C11 (leak) |
| CE3 | Classical baselines reproduce published AC@k within a stated tolerance (RE2-TT: RCAEval paper Table 6; RE2-OB: GALA+ Table 1, since RCAEval publishes no RE2-OB table), or the discrepancy is documented. | C9 |
| CE4 | Pre-registration tagged before any E2 run. | C4, C8 |
| CE5 | All tests use case as unit, clustered resampling, model as factor; Holm applied. | C4 |
| CE6 | Healthy-control FP rate reported per arm. | C5 |
| CE7 | Perturbation runs pass the leak gate; TOST reported. | C11 |
| CE8 | Results for at least OB and SS on the main arms with two or more models. | C10 |
| CE9 | Every reported number is a generated macro with provenance. | R3.1 |
| CE10 | Cost and successes per 1k tokens reported per arm and model. | R1 (cost) |
| CE11 | Anonymized artifact (code, configs, L0 cache, results) prepared for a DOI deposit at submission time. | R1 (verifiability) |

## Out of scope

- RE1 with LLM arms (metrics-only; classical baselines only).
- LLM-based judging of explanations.
- Live fault injection on our own cluster (RCAEval data only).

## Dependencies

- 007 M0-M5 for LLM stages; 007 M2-M3 for E0.
- Disk: about 5.2 GB for RE1-RE3.
- vLLM endpoint availability (ephemeral URL in `.env`); Anthropic budget.
