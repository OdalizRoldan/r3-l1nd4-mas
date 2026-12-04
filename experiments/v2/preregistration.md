# Preregistration — v2 evaluation on RCAEval (spec 008, RCE-013)

Status: DRAFT, not frozen. Written 2026-12-02. It becomes binding only when
the author approves it, commits it and tags the commit `v2.0-redesign-prereg`
(spec 008 §7, CE4). No E2 run (any LLM arm on a test case) may start before
that tag exists.

Sources of every value in this document: `specs/007-redesign-v2/spec.md`
(hypotheses, output schema, budgets), `specs/007-redesign-v2/plan.md`,
`specs/008-rcaeval-evaluation/spec.md` (arms, metrics, statistics, stages),
`specs/008-rcaeval-evaluation/plan.md` (registry, runner, statistics,
healthy controls, cost), and the author decision of 2026-12-01 on
`quality_flag`. Where the specs are silent or disagree, nothing is decided
here: the item is listed in section 12, "Open points for the author", and
every `[OPEN-n]` marker in the text points there.

Review objections addressed: C4 (pseudo-replication, statistics), C5
(healthy controls), C6 (no LLM in scoring), C8 (absolute claims), C10 (one
system, one LLM), C11 (equivalence, perturbation), R1 (cost). See section 11.

---

## 1. What is already known at preregistration time

Stated so that a reader can judge which choices could have been influenced by
data.

1. **Classical baselines B1 and the chance floor B0 have been run** on RE2-OB,
   RE2-SS and RE2-TT (all 90 cases of each system, dev and test alike), by
   RCE-006 and RCE-007. Results: `experiments/v2/baselines/<dataset>/*.json`,
   summarised in `experiments/v2/baselines/README.md`. These are **not**
   LLM-arm results. Known facts that may shape expectations:
   - On RE2-OB the best classical AC@1 so far is RCD (single unseeded run),
     followed by CIRCA; BARO is low at AC@1 but high at AC@3. MicroRank never
     ranks the culprit first on RE2-OB (upstream truncation, kept as shipped).
   - On RE2-TT, BARO, multi-source BARO and TraceRCA are close to the RCAEval
     paper's Table 6; TraceRCA and MicroRank fail on 17 cases and multi-source
     BARO on 1 case (upstream errors).
   - On RE2-SS, CIRCA has the highest AC@1 among the methods run.
   - B0 is computed exactly; N candidate services per case is about 12 (OB),
     11 (SS) and 68 (TT).
   - RCD is not deterministic upstream (`seed=None`); its run-to-run variance
     is unmeasured.
2. **E1 development runs on the dev split** (RE2-OB rep 1, 30 cases) will have
   been made by the time this document is tagged (RCE-010 to RCE-012: admission
   gate, prompt/budget/window/`tol` tuning, token measurement). Their results
   are not test results and are not analysed confirmatorily.
3. **KG validation reports** (007 FR9) per system may exist; they use the
   normal-period traces of the same cases, but no injected labels.
4. **No LLM arm has been run on any test case** (OB reps 2-3, SS, TT, RE3).
   This must still be true at tag time; the author confirms it when tagging.
5. Data inspection (`experiments/v2/rcaeval_data_notes.md`): SS has no traces
   in RE2; OB cartservice, shippingservice and adservice emit no spans; Redis
   is invisible in OB traces; each case has about 12 min of data before and
   12 min after `inject_time`.

## 2. Hypotheses (from 007 spec, verbatim in substance)

Stated before any test-split run.

| ID | Hypothesis (007) | Direction | Comparison it implies (008 arms) |
|---|---|---|---|
| H1 | MAS-KG >= MAS-RAG on AC@1 (hierarchical, per model). Expected effect on OB: small, because traces already reveal most of the topology. | one-sided [OPEN-3] | A2 vs A4, per model |
| H2 | The KG advantage is larger on cases whose root cause or propagation path involves a dependency without spans (e.g. `cartservice -> redis-cart`). | one-sided | (A2 - A4) on `h2_untraced_dep = yes` vs `no` cases |
| H3 | The KG advantage is larger on faults that make expected calls disappear (absence only detectable against a declared topology). | one-sided | (A2 - A4) on `h3_missing_call = yes` vs `no` cases |
| H4 | The KG advantage grows with system size (TT > OB), and is largest when traces are absent (SS no-traces experiment, 008 E4). | one-sided | (A2 - A4) across systems |
| H5 | The KG advantage is larger for smaller models (Qwen3.8-27B, Mistral-Small-4) than for Sonnet 4.6. | one-sided | arm x model interaction, logistic model of section 6.4 |
| H6 | L3 lowers wrong top-1 answers at a measured false-rejection rate. | one-sided | A2 vs A7 (wrong top-1), plus L3 false-rejection rate |
| H7 | Hierarchical vs single agent: no direction pre-specified. | two-sided | A1 vs A2 and A3 vs A4 |

Operational details that the specs do not fix (which arm pairs, which metric,
how many tests each hypothesis contributes to the Holm family) are listed in
[OPEN-4] and [OPEN-5]. The "Comparison it implies" column is a reading of the
arm definitions, to be confirmed by the author, not a decision.

H2/H3 case tags are computed deterministically from the reference topology and
trace coverage before any LLM run (007). In the current registry they are
`pending` (RCE-003, waiting for RCE-005); they must be filled and committed
before the tag [OPEN-6].

## 3. Case sets

Registry: `experiments/v2/cases.csv` (opaque seeded ids; columns include
dataset, system, service, fault, rep, split, inject_time, `h2_untraced_dep`,
`h3_missing_call`, `quality_flag`). The mapping to RCAEval directory names
lives only in this file and never reaches a model (CE2).

| Set | Content | n | Use |
|---|---|---|---|
| OB dev | RE2-OB rep 1 | 30 | E1 development only; excluded from every confirmatory test |
| OB test | RE2-OB reps 2-3 | 60 | E2 |
| TT test | RE2-TT reps 1-3 | 90 | E3 |
| SS test | RE2-SS reps 1-3 | 90 | E4 (no-traces experiment) |
| RE3 | RE3-OB, RE3-TT, RE3-SS | 30 each per spec 008 §6 | see [OPEN-1] |
| RE1 | all systems | 375 | classical baselines only (out of scope for LLM arms) |

- Dev and test share (service, fault) combinations in OB; reported as a
  limitation (008 plan §2). SS and TT are untouched by development.
- **Classical baselines and B0 enter paired comparisons only on the test
  cases** of each system, matched by case id (B1/B0 JSON are per case).
- **Data quality (`quality_flag`).** Author decision 2026-12-01: flagged cases
  stay in the main analysis; every primary analysis is repeated as a
  sensitivity analysis on `quality_flag = ok` cases only. The flag rule is
  008 plan §2.1 (`agent_v2/data/quality.py`): `truncated` if some modality
  starts after `inject_time - 600 s` or ends before `inject_time + 600 s`,
  `reduced_workload` if the services emitting spans cover less than 90 % of
  the system's reference set; precedence truncated > reduced_workload > ok. On
  RE2: 5 truncated (3 OB, 2 TT), 12 reduced_workload (TT), 253 ok. The 600 s
  margin is the rule's single parameter; rule and margin are frozen at tag
  time and not changed after any test run. Tool:
  `agent_v2/scoring/sensitivity.py` [OPEN-2 for scope].
- Healthy controls: one normal-only window per test case, cut entirely before
  `inject_time` (008 spec §6); window placement per 008 plan §5 [OPEN-17].

## 4. Arms, models and comparisons

### 4.1 Arms (008 spec §2, plan §7)

All arms consume the same L0 evidence cache and the same window.

| Arm | Definition | Systems |
|---|---|---|
| A1 | single, KG, L3 consistency | all |
| A2 | hierarchical, KG, L3 consistency (proposed system) | all |
| A3 | single, RAG, L3 consistency | all |
| A4 | hierarchical, RAG, L3 consistency (main baseline) | all |
| A5 | hierarchical, KG-as-text | OB only |
| A6 | hierarchical, no knowledge source | OB only |
| A7 | A2 without L3 | OB only |
| A8 | L0-only pre-ranking, no LLM | all cases (RCE-007) |
| A9 | A2 minus one modality agent (metrics / logs / traces) | OB only |
| A10 | A2 with interventional L3 (optional, CIRCA-style) | OB only, if built |
| B0 | chance (exact) | all |
| B1 | RCAEval classical: BARO, multi-source BARO, RCD, CIRCA, PDiagnose, MicroRank, TraceRCA (as applicable to the modality) | all |
| B2 | simple-harness LLM agent | main arm, all admitted models |
| B3 | contemporary LLM RCA agent (OpenRCA or Flow-of-Action), if runnable | OB test (RCE-023) |

In SS the trace evidence agent is disabled for all arms and L3 falls back to
the declared topology of each arm's knowledge source (stated limitation,
008 spec §1).

### 4.2 Models (007 FR11, 008 spec §2)

- Admitted (subject to the admission gate, RCE-010): Sonnet 4.6
  (`claude-sonnet-4-6`), gpt-oss-120b, Qwen3.8-27B, Mistral-Small-4-119B.
  Gemini optional, deferred. All at T=0.
- Full factorial A1-A4 and extra arms: 2 models = Sonnet 4.6 + one open model
  chosen at the E1 gate (default gpt-oss-120b) [OPEN-9].
- Main arms A2, A4, B2: all admitted models.
- Extra arms A5-A10: OB only.
- Model is a factor, never a replicate.

### 4.3 Frozen configuration to attach at tag time

The following are calibrated on dev and must be copied here (values and file
sha256) before tagging; this draft does not contain them [OPEN-8]:

- `config/v2/budgets.yaml`: tool calls, LLM calls, input/output tokens,
  wall-clock per case (identical for all arms); windows `W_n`, `W_a` (007
  default 10 min / 10 min); L3 `tol`.
- `config/v2/arms.yaml` including the embedding winner (007 FR12).
- `config/v2/models.yaml` (model ids; vLLM version, quantization and parser as
  recorded by the admission gate).
- Prompt files and commit of `agent_v2/`.
- Runner order-randomization seed (008 plan §3) [OPEN-11].

## 5. Metrics

No LLM anywhere in the scoring chain (C6, 007 CA9). Free-text explanations are
not scored.

### 5.1 Primary

- **AC@1, AC@3, Avg@5 at service level**, computed from the `ranking` field,
  identical to RCAEval's `Evaluator` (008 plan §4; scorer
  `agent_v2/scoring/rcaeval_metrics.py`, already cross-checked against
  RCAEval's printout on the classical methods). Avg@5 = mean of AC@1..AC@5.
- Unit of analysis = **injection case**. Repetitions (T=0, pre-declared
  subset) are averaged per case before any test (008 spec §4) [OPEN-10].
- The hypothesis tests (H1-H7) use AC@1 where the 007 text names it (H1) and
  "KG advantage" / "wrong top-1" elsewhere [OPEN-5].

### 5.2 Secondary (008 spec §3)

- RE3 fine-grained indicator where available.
- Structural hallucination: `claimed_edges` not in the 007 reference topology.
- Citation validity: share of `evidence_ids` that resolve in the L0 cache.
- Healthy-control false-positive rate: `status != no_incident` on
  normal-only windows (CE6) [OPEN-18].
- L3 false-rejection rate: L3 rejected the GT service.
- Abstention rate, `format_failure` rate.
- Tokens, cost, latency per case; successes per 1k tokens (CE10).
- Per-case agreement across the non-determinism runs (section 6.6).
- Also reported (exposed by RCAEval's `Evaluator`): `chance_accuracy`, `lift`.

Multiplicity handling for secondary metrics is not specified [OPEN-14].

## 6. Statistical analysis plan (008 spec §4, plan §4)

### 6.1 Clustering and stratification

- RE2 repetitions of the same (system, service, fault) are correlated;
  resampling and standard errors are clustered on that group.
- Bootstrap resampling is stratified by (system, fault).

### 6.2 Paired comparisons within a model

- **AC@1:** exact McNemar [OPEN-12].
- **AC@1, AC@3, Avg@5 differences:** cluster bootstrap, 10 000 resamples,
  fixed seed, CI95% [OPEN-7, OPEN-13].
- Pairing is by case id; every arm answers the same case set.

### 6.3 Equivalence

- Any "no difference", "comparable" or "robust" claim requires TOST with a
  pre-declared margin. Default margin: **+-5 percentage points on AC@1**
  (008 spec §4). Without a passing TOST the wording is "not shown to be
  equivalent" (C8, C11).
- Perturbation (008 spec §5): original vs perturbed (neutral and plausible
  rename maps), A2 and A4, the two factorial models, OB test cases; reported
  with TOST [OPEN-15].

### 6.4 Across models

- Per-model analyses as above.
- Logistic regression `hit ~ arm * model + system + fault` with
  cluster-robust SE, or GEE, to test the H5 interaction [OPEN-16].

### 6.5 Multiplicity

- **Holm** correction over the pre-registered family H1-H7 (008 spec §4).
  Composition of the family (one test per hypothesis or one per hypothesis
  x model / system) is not specified [OPEN-4].
- Significance level alpha: not stated in the specs [OPEN-7].

### 6.6 Non-determinism

- 20 cases x 3 runs per main arm and model; per-case agreement reported
  (008 spec §4). Case selection rule and seed [OPEN-10].

### 6.7 Failed, timed-out and malformed cases

Both views are reported for every arm and every primary metric:

1. **RCAEval view (errors dropped):** cases where the method produced no
   result (exception, crash) are excluded from n, as RCAEval's `main.py` does.
2. **Errors-as-miss view:** n = all cases of the set; a failed case scores 0
   at every k.

For classical methods both are already stored (`overall` and
`overall_errors_as_miss`). For LLM arms:

- Budget exhaustion is not a failure: the system emits its ranking with
  `validation: "unconfirmed"` and it is scored as is (007).
- `format_failure` (schema violation, never repaired by an LLM, 007 FR5) is
  logged and reported as a rate.
- Which view is primary for the paired tests, and how `format_failure`,
  `abstain` and provider/endpoint errors (e.g. the ephemeral vLLM URL going
  down) map onto the two views, is not fixed by the specs [OPEN-19].

### 6.8 Sensitivity analyses

- `quality_flag = ok` only (section 3; author decision 2026-12-01).
- The two failure views of section 6.7.
- Holm and TOST apply to the main analysis; whether they are repeated on the
  sensitivity subsets is not specified [OPEN-2].

### 6.9 Gate after E2

RCE-027: "A2 above chance and compared with BARO; report." The test and the
consequence of failing it are not specified [OPEN-20].

## 7. Leak and anonymization gates (hard)

- No directory name or path reaches any model (CE2); case ids are opaque.
- Perturbed runs: leak test over every model input (prompts and tool results),
  any original name aborts the run (007 FR15, CA13).

## 8. Stopping rules

From the specs:

- **Before E2:** if the projected cost from E1 token measurements exceeds the
  budget the author sets, the plan is re-scoped (drop TT or extra models)
  before E2 (008 plan §6). Any re-scoping happens before the tag and is
  recorded here, not as a deviation.
- **Leak gate:** a leak-test hit aborts that run (007 FR15).
- **Budgets:** per-case hard caps end a case, not the experiment.
- No interim efficacy analysis is planned: confirmatory tests are run once,
  after all runs of the relevant stage are complete. [OPEN-21] covers
  conditions not fixed by the specs (endpoint loss, provider deprecation,
  partial completion, gate failure).

## 9. Deviations

Spec 008 §7: deviations are logged, never silent.

- **What counts as a deviation:** any change after the tag to an item frozen
  by spec 008 §7 or by this document: hypotheses, metrics, case sets and
  flags, Holm family, TOST margins, alpha, seeds, budgets, windows, `tol`,
  model list, arms, prompts, scorer, failure handling, analysis order.
  Bug fixes that change any arm's output after a test run also count.
- **How it is reported:** entry in the log below (date, item, change, reason,
  whether test data had been seen, affected results), mirrored in the TFG
  annex `anexo_d_preregistro` and in the paper. Results affected by a
  deviation are reported both ways when both can be computed.
- Location of the log after the tag [OPEN-22].

| Date | Item | Change | Reason | Test data seen? | Affected results |
|---|---|---|---|---|---|
| | | | | | |

## 10. Reproducibility commitments

- T=0; fixed seeds for registry ids, bootstrap and run order.
- Every reported number is a generated macro with provenance (CE9, 007 FR16).
- Each run record carries output JSON, `format_failure`, budget usage, tokens,
  cost, latency, provider metadata, commit, config hashes, L0 cache sha256,
  leak-test result (008 plan §3).
- Anonymized artifact prepared for a DOI deposit at submission (CE11).

## 11. Traceability to review objections

| Objection | Where |
|---|---|
| C4 pseudo-replication | 5.1 unit = case, 6.1 clustering, 6.4 model as factor, 6.5 Holm |
| C5 healthy-control false positives | 3, 5.2 |
| C6 LLM in evaluation chain | 5 (no LLM in scoring) |
| C8 absolute claims | 6.3 TOST wording |
| C10 one system / one LLM | 3, 4.2 |
| C11 non-significance vs equivalence, perturbation | 6.3, 7 |
| R1 cost and verifiability | 5.2 cost metrics, 10 |

## 12. Open points for the author

Nothing below has been decided by this draft. Each must be resolved (or
explicitly declared out of scope) before tagging.

1. **RE3 in the test sets.** 008 spec §6 puts RE3-OB in E2 (90 = 60 + 30),
   RE3-TT in E3 (120) and RE3-SS in E4 (120); 008 plan §6 counts 330 test
   cases, which includes RE3. The case sets given for this preregistration
   (OB test 60, SS 90, TT 90) are RE2 only, and RE3 is not yet downloaded.
   Decide whether RE3 is in the confirmatory sets, a separate secondary
   analysis, or deferred; RCE-020 also says "OB test (90)".
2. **`quality_flag` scope.** The rule is now taken from 008 plan §2.1
   (section 3). Open: are Holm and TOST re-applied on the ok-only subset, or
   is the sensitivity analysis descriptive (estimates and CIs only)?
3. **H1 direction and test.** "MAS-KG >= MAS-RAG" can be read as a one-sided
   superiority test or a non-inferiority test (with a margin). The expected
   effect on OB is "small".
4. **Holm family composition.** "Holm over H1-H7": one p-value per hypothesis,
   or per hypothesis x model (H1 says "per model") and x system? How are H2,
   H3, H4 (interactions), H6 (a rate at a measured false-rejection rate) and
   H7 (two comparisons: A1 vs A2, A3 vs A4) each reduced to the p-values that
   enter the family?
5. **Metric per hypothesis.** Only H1 names AC@1. Which metric operationalises
   "KG advantage" in H2-H5 and "wrong top-1" in H6 (1 - AC@1 on all cases, or
   only on cases where the system answered)? Which models and systems each of
   H2/H3/H6/H7 is tested on (A7 runs on OB only).
6. **H2/H3 tags.** Still `pending` in `cases.csv`. They must be computed from
   the reference topology and committed before the tag; also define what H2
   means on SS, where no dependency has spans.
7. **Alpha and seeds.** Specs give CI95% and "fixed seed" but no alpha for
   tests and TOST (TOST at alpha usually uses a 90% CI), and no seed values
   (bootstrap, non-determinism subset, run order).
8. **Frozen configuration values.** Budgets, `W_n`, `W_a`, `tol`, embedding
   winner, prompts: to be pasted (with sha256) after RCE-011/RCE-012.
9. **Model list.** Admission gate results (RCE-010) and the second factorial
   model are pending; confirm whether Gemini stays out.
10. **Repetitions.** "Repetitions (T=0, pre-declared subset) are averaged per
    case": which subset, and is it the same as the non-determinism subset
    (20 cases x 3 runs)? How are those 20 cases chosen (per system? OB only?)?
11. **Run-order seed** (008 plan §3) value.
12. **McNemar vs averaged repetitions and clustering.** Exact McNemar needs a
    binary hit per case and ignores the (system, service, fault) clustering
    required by CE5. Decide how a case with averaged (possibly fractional)
    hits enters McNemar, and whether McNemar or the cluster bootstrap is the
    confirmatory test for AC@1.
13. **Bootstrap details.** Clustered by (system, service, fault) and
    stratified by (system, fault) at the same time: confirm the scheme
    (resample clusters within strata) and the CI method (percentile or BCa).
    On OB test each cluster has only 2 reps (reps 2-3).
14. **Secondary metrics multiplicity.** Exploratory and uncorrected, or
    corrected?
15. **TOST margins beyond AC@1.** Only the AC@1 default (+-5 pp) is given.
    Margins for AC@3, Avg@5, and the perturbation test ("margin pre-declared")
    are not stated; confirm whether +-5 pp AC@1 applies to the perturbation.
16. **Cross-model model.** Cluster-robust logistic regression or GEE (spec
    says "or"); working correlation for GEE; how fractional hits (averaged
    reps) enter a logistic model.
17. **Healthy-control window does not fit.** 008 plan §5 places a window of
    the same length entirely before `inject_time - W_n`. Cases have about
    720 s before injection (data notes §3) and the 007 default `W_n` is
    10 min, which leaves about 120 s, so with default windows most or all
    cases would have no healthy control. Resolve before tagging (shorter
    windows, different placement, or acknowledged limitation).
18. **Abstain in healthy controls.** As written, `status != no_incident`
    counts `abstain` as a false positive. Confirm.
19. **Failure handling for LLM arms.** Which view (errors dropped vs
    errors-as-miss) is primary for the paired tests. The baselines README
    states the paired comparison uses errors-as-miss, but no spec says so.
    Also: does `format_failure` count as a miss, is `abstain` (empty ranking)
    a miss, are provider/endpoint errors retried (how many times) before being
    a failure, and are classical-method failures (e.g. TraceRCA 17/90 on TT)
    paired as misses?
20. **E2 gate (RCE-027).** Statistical criterion for "A2 above chance" and
    "compared with BARO", and what happens if A2 fails it (stop, report, or
    continue to E3/E4).
21. **Stopping rules not in the specs.** What happens if the vLLM endpoint
    disappears mid-stage, a model is deprecated, or a stage cannot complete:
    drop the model from the grid, report partial results, or pause.
22. **Deviation log location.** In this file below the table, a separate
    `experiments/v2/deviations.md`, or the docs repo.
23. **Constitution amendment.** `specs/constitution.md` in this branch still
    states the v1 invariants (one LLM, DeepSeek judge, 12 queries, 3
    repetitions). The 007 amendment (RDS-001) that this preregistration relies
    on must be applied and dated before the tag.
24. **RCD in B1.** RCD is unseeded upstream and was run once. Decide whether
    to repeat or seed it before it is used as a comparator.
25. **B1 membership per system.** PDiagnose has not been run; trace methods
    cannot run on SS. Confirm the B1 list per system that enters reported
    comparisons.
26. **A10 and B3.** Both optional ("if built", "if runnable"); confirm whether
    they enter any confirmatory comparison or are descriptive only.
27. **H4 confound.** SS differs from OB/TT both in size and in having no
    traces (trace agent off, L3 fallback). Confirm H4 is tested as two
    separate contrasts (TT vs OB for size; SS for no-traces) and that the
    SS contrast is reported with this limitation.
