# Spec — 008 · Evaluation on RCAEval

> **WHAT** and **WHY**. Governed by `specs/constitution.md` (amended by 007
> RDS-001). Consumes the system of `specs/007-redesign-v2/`. Activated from the
> parked draft `specs/_borrador-rcaeval/spec.md` (20-11-26), which is kept as
> history; its section 4 (arms) is replaced here by the v2 design.
> Status: proposed (25-11-26); revised 2026-12-09 after the second E0 review
> (`experiments/v2/reviews/e0_full_review.md`), see "Revision log" at the end.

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
| RE1 | 375 (125/system) | metrics only | CPU, MEM, DISK, DELAY, LOSS |
| RE2 | 270 (90/system = 6 faults x 5 services x 3 reps) | metrics + logs + traces | CPU, MEM, DISK, SOCKET, DELAY, LOSS |
| RE3 | 90 (30/system) | metrics + logs + traces | F1-F5 code-level (stack traces) |

- Systems: Online Boutique (OB), Sock Shop (SS), Train Ticket (TT).
- Modalities per system (verified in E0, `experiments/v2/rcaeval_data_notes.md`):
  OB and TT ship traces; **Sock Shop ships no traces in RE2**.
- **Primary systems: OB and TT** (all three modalities). **SS is secondary:**
  classical baselines only. LLM arms on SS run only if time allows, as an
  exploratory analysis. The question SS was meant to answer ("does the knowledge
  source matter more when traces are missing?") is answered instead by a trace
  ablation on OB and TT (arm A9t, section 2), which keeps the system fixed.
- TT also has signals that OB has and TT lacks (empty log `level`, trace
  `statusCode` and `methodName`; no per-service network series). L0 records
  availability per system and the pre-ranking uses only signals present in both
  (contract `specs/007-redesign-v2/contracts/l0_and_interface.md` §8).
- Metrics: AC@k and Avg@5 at service level.
- Per case: `metrics.csv`, `inject_time.txt`, `logs.csv`, `traces.csv`
  (RE2/RE3). Schemas: `experiments/v2/data_schema.md`.
- Ground truth = injected service (and fault type / code location in RE3),
  independent of the KG.
- Leak: directory names `{benchmark}_{service}_{fault}_{n}` contain the answer.
  Case ids are anonymized and no path reaches any model (leak test, CE2).

## 2. Arms

All arms consume the same L0 evidence cache, the same window and the same closed
candidate set of canonical service names; an answer outside it is a
`format_failure` (contract §2).

**Core 2x2 factorial** (substrate x architecture), all with L3:

| | single agent | hierarchical |
|---|---|---|
| KG | A1 | A2 (proposed system) |
| RAG | A3 | A4 (main baseline) |

**Extra arms:**

| Arm | Purpose | Systems |
|---|---|---|
| A5 KG-as-text (hierarchical): the whole KG serialised in the context, counted in the input budget | structure vs query access | OB |
| A6 no knowledge source (hierarchical) | value of any topology source | OB, TT |
| A7 A2 without L3 | value of L3 | OB |
| A8 L0 pre-ranking only (no LLM) | value of the LLM over deterministic evidence | OB, TT |
| A8b L0 pre-ranking filtered by L3 (no LLM) | ceiling of the deterministic layers | OB, TT |
| A9t A2 and A4 without the trace evidence agent | knowledge source when traces are missing (replaces the SS LLM experiment) | OB, TT |
| A9 other modality leave-one-out (metrics, logs) | per-modality contribution | optional |
| A10 A2 with interventional L3 (CIRCA-style) | interventional validation | optional, first to cut |
| B1 RCAEval classical: BARO, BARO multi-source, RCD, CIRCA, mmBARO, mmCIRCA, PDiagnose, MicroRank, TraceRCA | non-LLM state of the art | all |
| B2 simple-harness LLM agent | strong simple agent ("free to look") | OB, TT |
| B3 contemporary LLM RCA agent (OpenRCA or Flow-of-Action) | LLM state of the art | only if code is runnable; otherwise published figures (GALA+) as context, not compared |
| B0 random / chance, over the arm's candidate set | floor | all |

Persistence agent and the "no memory" ablation are removed (007).

**Model grid.** Models admitted by the 007 gate. Two models in the factorial and
the extra arms: Sonnet 4.6 and one open model chosen at the E1 gate (default
gpt-oss-120b). Main arms (A2, A4, B2) on one further open model if budget
allows. Gemini is deferred.

**Fallback rule (pre-registered).** If the hierarchical architecture is not ready
in time, the substrate comparison is run with the single agent (A1 vs A3) as the
primary comparison; the factorial becomes secondary.

## 3. Metrics (no LLM in the scoring chain, C6)

- **Primary endpoint (single):** AC@1, A2 vs A4, on the RE2 test cases of OB and
  TT pooled (150 cases), per factorial model.
- **Secondary:** AC@3 and Avg@5 for the same comparison; AC@k of every other
  arm; per-system and per-service breakdowns (only 5 services are injected per
  system, so generalisation is to that set).
  - RE3 fine-grained indicator where available (secondary analysis).
  - Structural hallucination: `claimed_edges` not in the 007 reference topology
    (never checked against the KG).
  - Citation validity: share of `evidence_ids` that resolve in the L0 cache.
  - Healthy-control false-positive rate (C5): `status != no_incident` on
    pseudo-injection windows (section 6).
  - L3 false-rejection rate: L3 rejected the GT service.
  - Abstention rate, `format_failure` rate.
  - Tokens, cost, latency per case; successes per 1k tokens.
- **Failures** (error, `format_failure`, abstention) count as misses in the
  primary analysis; a sensitivity analysis excludes them.
- Free-text explanations are not scored.

## 4. Statistics (C4, C11)

- **Unit of analysis = injection case.** Repetitions (T=0, pre-declared subset)
  are averaged per case before any test.
- **Clustering.** RE2 repetitions of the same (system, service, fault) are
  correlated; resampling and standard errors are clustered on that group.
- **Confirmatory family:** the primary endpoint only (one test per factorial
  model, Holm across the two). Hypotheses H2-H7 are secondary: reported with CIs
  and Holm within the secondary family, never as confirmatory.
- **Power.** A simulation with the dev and B1 hit rates is run before the freeze
  and recorded in the preregistration; it sets the minimum detectable
  difference that is reported with the primary result.
- **Paired, within model:** exact McNemar on AC@1; cluster bootstrap (10 000
  resamples, fixed seed) CI95% for differences in AC@1, AC@3, Avg@5,
  stratified by (system, fault).
- **Across models:** model is a factor, never a replicate. Per-model analyses,
  plus a logistic regression `hit ~ arm * model + system + fault` with cluster
  robust SE (or GEE).
- **Equivalence:** "no difference" or "robust" claims need TOST with a margin
  fixed before the freeze and justified by the power simulation; if the margin
  is not reachable with the available n, the wording is "not shown to be
  equivalent".
- **Non-determinism:** 20 cases x 3 runs per main arm and model; report
  per-case agreement.
- **Unseeded classical methods** (RCD) are run at least 3 times; mean and range
  are reported.

## 5. Perturbation (C11)

Single rename map across KG, RAG corpus, telemetry and prompts (007 FR15);
leak test is a hard gate (0 original names; service names, RPC methods and
package prefixes). One level: neutral renaming (the "plausible" level is
dropped). Run on OB test cases for A2 and A4 with the two factorial models.
Report the original-vs-perturbed difference (TOST if the margin is reachable).
Residual semantic leakage through log text is a stated limitation.

## 6. Stages

| Stage | Content | LLM | Cases |
|---|---|---|---|
| E0 | Download, schema, adapter, anonymization, KG per system + validation, classical baselines on RE2 (+RE3, RE1) | no | 270 (+90, 375) |
| E0b | L0 cache (RCE-004); L3 and A8/A8b measured on dev without LLM: P(true service in S), \|S\|, L3 verdict on the true service, strict vs extended `G_obs` | no | 30 dev, then all |
| E1 | Development only on RE2-OB rep 1: prompts, budgets, windows, admission gate, open-model choice; engineering pilot on RE3-TT (budget and format only, no prompt tuning); then freeze (tag) and pre-register | yes | 30 (+ RE3-TT) |
| E2 | Test OB: RE2-OB reps 2-3; gate vs chance and BARO | yes | 60 |
| E3 | Test TT: RE2-TT (all reps) | yes | 90 |
| E4 | Secondary: RE3-OB/TT with the main arms; SS classical baselines; SS LLM arms only if time allows | yes | up to 60 (+ SS) |

**Healthy controls:** pseudo-injection 360 s before `inject_time`, windows
360/360 s (the 720 s pre-injection segment does not fit 600/600). The test cases
are also evaluated at 360/360 so the false-positive rate is compared with
detection at the same window length (sensitivity analysis; the primary analysis
stays at 600/600). Approved by the author on 2026-12-09.

## 7. Pre-registration

Before E2: the preregistration (`experiments/v2/preregistration.md`) is the
single source of the hypotheses; the TFG and the paper copy it. It freezes the
primary endpoint, the confirmatory and secondary families, the power simulation,
TOST margins, budgets, windows, model list, arms and the fallback rule, and is
committed and tagged `v2.0-redesign-prereg` by the user. Deviations are logged,
never silent.

## Acceptance criteria

| ID | Criterion | Objection |
|---|---|---|
| CE1 | GT comes only from RCAEval labels; no KG or LLM in scoring. | C2, C6 |
| CE2 | No directory name or path reaches any model (test over logged inputs and the L0 cache). | C11 (leak) |
| CE3 | Classical baselines reproduce published AC@k within a stated tolerance (RE2-TT: RCAEval paper Table 6; RE2-OB: GALA+ Table 1), or the discrepancy is documented; unseeded methods are repeated at least 3 times. | C9 |
| CE4 | Pre-registration tagged before any E2 run. | C4, C8 |
| CE5 | All tests use case as unit, clustered resampling, model as factor; one confirmatory endpoint; Holm applied. | C4 |
| CE6 | Healthy-control FP rate reported per arm. | C5 |
| CE7 | Perturbation runs pass the leak gate; difference reported. | C11 |
| CE8 | Results for OB and TT on the main arms with two or more models. | C10 |
| CE9 | Every reported number is a generated macro with provenance. | R3.1 |
| CE10 | Cost and successes per 1k tokens reported per arm and model. | R1 (cost) |
| CE11 | Anonymized artifact (code, configs, L0 cache, results) prepared for a DOI deposit at submission time. | R1 (verifiability) |
| CE12 | KG validation is reported per level (pair, method, datastore). The TT reference is LLM-assisted, so: the annotation guide is frozen (hash) before the human audit; recall is bounded by normal-window traces and a text sweep; a person audits every KG pair not observed in traces and at least 100 hard negatives (exact binomial CI); a second person checks a 30-40 item subsample. | C2, C6 |

## Out of scope

- RE1 with LLM arms (metrics-only; classical baselines only).
- LLM-based judging of explanations.
- Live fault injection on our own cluster (RCAEval data only).

## Dependencies

- 007 M0-M5 for LLM stages; 007 M2-M3 for E0.
- Disk: about 5.2 GB for RE1-RE3.
- vLLM endpoint availability (ephemeral URL in `.env`); Anthropic budget.

## Revision log

**2026-12-09, after the second E0 review** (accepted by the author on 2026-12-08/09):

- SS moved to secondary (classical baselines; LLM arms optional). A9t (trace
  ablation on OB and TT) replaces the SS no-traces LLM experiment. CE8 now
  reads OB and TT.
- One primary endpoint (AC@1, A2 vs A4, OB+TT pooled); H2-H7 secondary; power
  simulation before the freeze; TOST only with a reachable margin.
- Failures count as misses in the primary analysis.
- New arm A8b (L0 + L3, no LLM) and stage E0b, before any agent is built; A6 on
  TT as well; A5 defined as the whole KG as text; A10 and A9 (except traces)
  optional; B3 only if runnable.
- Closed candidate set of canonical names for every arm; chance recomputed over
  it.
- Healthy controls by pseudo-injection at 360/360 s.
- Perturbation: neutral level only; the leak test covers methods and package
  prefixes as well as service names.
- RE3-TT as engineering pilot in E1 (budget and format only).
- Fallback rule: single-agent substrate comparison if the hierarchical
  architecture is late.
- RCD and other unseeded methods repeated at least 3 times (CE3).
- CE12: KG validation protocol with human audit.
