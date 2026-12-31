# Preregistration — v2 evaluation on RCAEval (spec 008, RCE-013)

Status: DRAFT, not frozen. Written 2026-12-02; aligned on 2026-12-09 with the
revised spec 008 (second E0 review, author decisions of 2026-12-08/09). It becomes binding only when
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
     11 (SS) and 68 (TT) for the classical methods (RCAEval's candidate rule).
     For the LLM arms chance is recomputed over the closed candidate set of
     the L0 contract (OB 10, TT 42 services).
   - RCD is not deterministic upstream (`seed=None`); repetitions 2 and 3 on
     RE2-TT are being run (CE3: at least 3 runs, mean and range reported).
   - CIRCA was not reproduced on RE2-TT (about one hour per case); the
     published figures are used.
2. **E1 development runs on the dev split** (RE2-OB rep 1, 30 cases) will have
   been made by the time this document is tagged (RCE-010 to RCE-012: admission
   gate, prompt/budget/window/`tol` tuning, token measurement). Their results
   are not test results and are not analysed confirmatorily.
3. **KG validation reports** (007 FR9) per system may exist; they use the
   normal-period traces of the same cases, but no injected labels.
4. **No LLM arm has been run on any test case** (OB reps 2-3, SS, TT, RE3).
   This must still be true at tag time; the author confirms it when tagging.
5. **L0 and A8 on dev** (2026-12-09, RE2-OB rep 1 only, no LLM): with the
   first thresholds every candidate is anomalous (|S| = 10 of 10) and the A8
   pre-ranking gives AC@1 0.33 / AC@3 0.83. L0 thresholds, L3 and A8b are tuned
   on dev only (stage E0b) before the tag.
6. RE1 and RE3 are downloaded and checksummed (RCE-001); no method has been run
   on RE3 yet.
7. Data inspection (`experiments/v2/rcaeval_data_notes.md`): SS has no traces
   in RE2; OB cartservice, shippingservice and adservice emit no spans; Redis
   is invisible in OB traces; each case has about 12 min of data before and
   12 min after `inject_time`.

## 2. Hypotheses (from 007 spec, verbatim in substance)

Stated before any test-split run. **H1 is the only confirmatory hypothesis**
(section 5.1); H2-H7 are secondary (section 6.5).

| ID | Hypothesis (007) | Direction | Comparison it implies (008 arms) |
|---|---|---|---|
| H1 | MAS-KG >= MAS-RAG on AC@1 (hierarchical, per model). Expected effect on OB: small, because traces already reveal most of the topology. | one-sided [OPEN-3] | A2 vs A4, per factorial model, RE2 test OB+TT pooled (150 cases) |
| H2 | The KG advantage is larger on cases whose root cause or propagation path involves a dependency without spans (e.g. `cartservice -> redis-cart`). | one-sided | (A2 - A4) on `h2_untraced_dep = yes` vs `no` cases |
| H3 | The KG advantage is larger on faults that make expected calls disappear (absence only detectable against a declared topology). | one-sided | (A2 - A4) on `h3_missing_call = yes` vs `no` cases |
| H4 | The KG advantage grows with system size (TT > OB), and is larger when traces are missing. Revised 2026-12-09: the no-traces part is tested by the trace ablation A9t on OB and TT, not on SS (which differs in size and traces at once, the confound of former OPEN-27). | one-sided | (A2 - A4) TT vs OB; (A2 - A4) without traces (A9t) vs with traces |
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
| SS test | RE2-SS reps 1-3 | 90 | secondary: classical baselines; LLM arms only if time allows, exploratory |
| RE3 | RE3-OB, RE3-TT | 30 each | secondary analysis (E4), main arms only; RE3-TT is also the E1 engineering pilot (budget and format, no prompt tuning), so its results are descriptive |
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
- Healthy controls (decided 2026-12-09): pseudo-injection at
  `inject_time - 360 s` with 360/360 s windows (L0 variant `control360`). Each
  test case is also evaluated at 360/360 s (`case360`) so the false-positive
  rate is compared with detection at the same window length; the primary
  analysis stays at 600/600 s.

## 4. Arms, models and comparisons

### 4.1 Arms (008 spec §2, plan §7)

All arms consume the same L0 evidence cache, the same window and the same
closed candidate set of canonical service names; an answer outside it is a
`format_failure` (L0 contract §2).

**Case input of the LLM arms (option C, author's decision 2026-12-16).** Every
LLM arm (A1-A7, A9t, A9, A10, B2) receives the same reduced case input: case
id, a note that time 0 is the injection time, the windows, the candidate list,
the entry (SLI) service, every entity with its kind and candidate flag, and
the availability of each signal. It carries no evidence items, no list of
anomalous entities, no onsets and no evidence-only pre-ranking. The evidence
is reached only through each architecture's tools: the single agent through
its evidence tools (`get_evidence_summary` and the per-entity tools), the
hierarchical orchestrator only through the metrics, logs and traces evidence
agents (each sees its own modality), B2 through `get_l0_summary` and the raw
tables. The pre-ranking is given to no LLM arm; it is evaluated only as A8 and
A8b. Origin: RCE-011 iteration 4 (`experiments/v2/tuning/rce011_log.md`).

| Arm | Definition | Systems |
|---|---|---|
| A1 | single, KG, L3 consistency | OB, TT |
| A2 | hierarchical, KG, L3 consistency (proposed system) | OB, TT |
| A3 | single, RAG, L3 consistency | OB, TT |
| A4 | hierarchical, RAG, L3 consistency (main baseline) | OB, TT |
| A5 | hierarchical, the whole KG serialised as text in the context (counted in the input budget) | OB |
| A6 | hierarchical, no knowledge source | OB, TT |
| A7 | A2 without L3 | OB |
| A8 | L0-only pre-ranking, no LLM | all cases |
| A8b | A8 filtered by L3, no LLM | all cases |
| A9t | A2 and A4 without the trace evidence agent | OB, TT |
| A9 | A2 minus the metrics or logs agent | optional |
| A10 | A2 with interventional L3 (CIRCA-style) | optional, descriptive only |
| B0 | chance (exact), over each arm's candidate set | all |
| B1 | RCAEval classical: BARO, multi-source BARO, RCD, CIRCA, mmBARO, mmCIRCA, PDiagnose, MicroRank, TraceRCA (as applicable to the modality) | all |
| B2 | simple-harness LLM agent | OB, TT |
| B3 | contemporary LLM RCA agent (OpenRCA or Flow-of-Action), only if runnable; otherwise published figures (GALA+) as context | descriptive only |

**Fallback rule.** If the hierarchical architecture is not ready when E2 must
start, H1 is tested on the single-agent pair (A1 vs A3) and the factorial
becomes secondary. The switch is decided and recorded before the tag.

### 4.2 Models (007 FR11, 008 spec §2)

- Admitted (subject to the admission gate, RCE-010): Sonnet 4.6
  (`claude-sonnet-4-6`), gpt-oss-120b, Qwen3.8-27B, Mistral-Small-4-119B.
  Gemini optional, deferred. All at T=0.
- Full factorial A1-A4 and extra arms: 2 models = Sonnet 4.6 + one open model
  chosen at the E1 gate (default gpt-oss-120b) [OPEN-9].
- **Scope by budget (author, 2026-12-31; replaces the line above for Sonnet 4.6).**
  gpt-oss-120b runs the whole design: A1-A7, A9t, B2, perturbation, healthy controls,
  RE3 main arms, 3 repetitions of the main arms. Sonnet 4.6 runs A2, A4 and B2 only, on
  the RE2 test cases of OB (60) and TT (90), one run per case, plus 2 extra repetitions
  of the same three arms on the non-determinism subset of section 6.6 (20 cases). Not
  run with Sonnet 4.6: A1, A3, A5-A7, A9t, perturbation, healthy controls, RE3. What
  each hypothesis keeps is listed in section 12 (resolved on 2026-12-31).
- Main arms A2, A4, B2: one further open model if the budget allows.
- Model is a factor, never a replicate.
- Admission gate results (2026-12-28, `experiments/v2/model_admission.md`):
  gpt-oss-120b, Qwen3.8-27B, Mistral-Small-4 and Sonnet 4.6 admitted; Sonnet 4.6
  under the envelope rule of section 6.7 (strict schema 60%, with the rule 100%).
  The gate and the runner use the same rule for every model.
- Anthropic prompt caching (decided 2026-12-28): on for Sonnet 4.6
  (`prompt_caching: 5m` in `config/v2/models.yaml`, automatic top-level
  `cache_control`). It changes billing only: request content is identical and
  `input_tokens` keeps counting every prompt token; cache reads and writes are
  recorded per case and cost is computed from `config/v2/pricing.yaml`.

### 4.3 Frozen configuration to attach at tag time

The following are calibrated on dev and must be copied here (values and file
sha256) before tagging; this draft does not contain them [OPEN-8]:

- `config/v2/budgets.yaml`: tool calls, LLM calls, input/output tokens,
  wall-clock per case (identical for all arms); windows `W_n`, `W_a` (007
  default 10 min / 10 min); L3 `tol`.
- `config/v2/arms.yaml` including the embedding winner (007 FR12) and the RAG
  retrieval variant and character cap (007 FR12b, RDS-044; see the note below).

**Note added 2026-12-22, before the retrieval check is rerun (RDS-044).** The author
approved two code-retrieval changes to the RAG backend used by every arm with
`knowledge: rag` (A3, A4, A9t-A4): R1, hybrid retrieval (BM25 over the same chunks with
an identifier-aware tokenizer, k1 = 1.2, b = 0.75, fused with the dense ranking by
reciprocal rank fusion with constant 60), and R4, deterministic expansion of each entity
name in the lexical query into its identifier variants (rule in
`agent_v2/knowledge/rag/lexical.py`). Declared variants: V0 `dense_v0` (the RDS-042
backend), V1 `hybrid_v1` (R1), V4 `hybrid_qexp_v4` (R1+R4). Decision rule: R1+R4 is
adopted as approved by the author; the retrieval check (`retrieval_eval.py --variants`,
the same 37 RDS-042 queries, embedder `qwen3-embedding-8b`, k = 5) reports recall@5 and
recall@10 per tool and overall for V0, V1 and V4, plus the returned characters per call,
as descriptive evidence only; no constant is tuned on it and no other variant is tried.
k = 5 and a cap of 12 000 returned characters per knowledge-tool call apply to every
variant. Not adopted: chunk headers (R2), syntax-aware chunking (R3), rerankers, LLM
query rewriting, embedder changes. `arms.yaml` sha256 after the change (file bytes):
`a875ecdfabfd2888e2beee701b817f020e34b3f4684c156615c585f96c15b32b` (runner
`config_sha256.arms_yaml` `8abcab392d215e5db5f27dd289f7ffede3c0697cb89459f3a7c8fdf7e49338fc`).
A3/A4 dev runs and token measurements made with the dense-only backend (RCE-011/012) are
not comparable with the adopted variant.

**Result of the retrieval check (2026-12-29) and decision (author, 2026-12-30).** Overall
recall@5 / recall@10 / hit@5 on the 37 queries: V0 0.421 / 0.647 / 0.730, V1 0.379 /
0.521 / 0.649, V4 0.344 / 0.477 / 0.676; V4 is higher than V0 on OB (recall@5 0.352 vs
0.302, hit@5 0.706 vs 0.588) and lower on TT (0.337 vs 0.523)
(`experiments/v2/rag/retrieval_eval_rds044.md`). As the decision rule above states, the
check is descriptive: the author kept V4 `hybrid_qexp_v4` after seeing it. The lower TT
retrieval of the baseline's knowledge source is reported as a limitation of the RAG arms.
- `config/v2/models.yaml` (model ids; vLLM version, quantization and parser as
  recorded by the admission gate).
- Prompt files and commit of `agent_v2/`.
- Runner order-randomization seed (008 plan §3) [OPEN-11].

## 5. Metrics

No LLM anywhere in the scoring chain (C6, 007 CA9). Free-text explanations are
not scored.

### 5.1 Primary

- **Primary endpoint (single, confirmatory):** AC@1 of A2 vs A4 on the RE2
  test cases of OB and TT pooled (150 cases), tested once per factorial model
  (H1). AC@3 and Avg@5 of the same comparison are secondary.
- **AC@1, AC@3, Avg@5 at service level**, computed from the `ranking` field,
  identical to RCAEval's `Evaluator` (008 plan §4; scorer
  `agent_v2/scoring/rcaeval_metrics.py`, already cross-checked against
  RCAEval's printout on the classical methods). Avg@5 = mean of AC@1..AC@5.
- Unit of analysis = **injection case**. Repetitions (T=0, pre-declared
  subset) are averaged per case before any test (008 spec §4) [OPEN-10].
- The secondary hypotheses (H2-H7) use AC@1 differences as "KG advantage" and
  1 - AC@1 as "wrong top-1" unless section 12 says otherwise [OPEN-5].
- Per-system and per-service breakdowns are always reported; only 5 services
  are injected per system, so generalisation is to that set.

### 5.2 Secondary (008 spec §3)

- RE3 fine-grained indicator where available.
- Structural hallucination: `claimed_edges` not in the 007 reference topology
  (never checked against the KG).
- Citation validity: share of `evidence_ids` that resolve in the L0 cache.
- Healthy-control false-positive rate: `status != no_incident` on the
  pseudo-injection windows (CE6) [OPEN-18].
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

- **Power simulation before the tag:** with the dev and B1 hit rates, it gives
  the minimum detectable AC@1 difference for the primary endpoint and is
  reported with the result.
- Any "no difference", "comparable" or "robust" claim requires TOST with a
  margin fixed before the tag. The former default (+-5 pp AC@1) is kept only if
  the power simulation shows it is reachable with the available n; otherwise
  the wording is "not shown to be equivalent" (C8, C11).
- Perturbation (008 spec §5): original vs perturbed (neutral rename map only;
  the "plausible" level was dropped on 2026-12-09), A2 and A4, the two
  factorial models, OB test cases; the difference is reported, with TOST if the
  margin is reachable [OPEN-15].

### 6.4 Across models

- Per-model analyses as above.
- Logistic regression `hit ~ arm * model + system + fault` with
  cluster-robust SE, or GEE, to test the H5 interaction [OPEN-16].

### 6.5 Multiplicity

- **Confirmatory family:** H1 only, one test per factorial model; Holm across
  those two tests (008 spec §4, revised 2026-12-09).
- **Secondary family:** H2-H7, reported with CIs and Holm within the family;
  never stated as confirmatory. Composition (which contrasts per hypothesis)
  [OPEN-4].
- Significance level alpha: not stated in the specs [OPEN-7].

### 6.6 Non-determinism

- 20 cases x 3 runs per main arm and model; per-case agreement reported
  (008 spec §4). Case selection rule and seed [OPEN-10].
- **Repetitions (author's decision 2026-12-16).** The main arms run 3
  repetitions per case (T=0); repetitions are averaged per case before the
  paired analysis. On dev, two identical single runs agreed on rank 1 in only
  18-22 of 30 cases (RCE-011), so any single-run AC@1 difference below about
  0.1 on 30 cases is declared within run-to-run noise and is not interpreted.
- **Sonnet 4.6 (author's decision 2026-12-31, budget).** One run per case on the full
  test sets; repetitions 2 and 3 only on the non-determinism subset, for A2, A4 and B2.
  Basis measured on dev: two runs of Sonnet 4.6 A1 agreed on rank 1 in 27 of 30 cases
  (`dev-A1-sonnet/` vs `dev-final-A1-sonnet-rep2/`), against 18-23 of 30 for
  gpt-oss-120b on A1-A4 (three runs each, RCE-011). The Sonnet 4.6 H1 test therefore uses
  single runs; the subset gives its per-case agreement and the spread of the A2 - A4
  difference across the three runs, reported next to the result. This is weaker than
  averaging three runs on every case and is reported as a limitation.
- **Non-determinism subset (selection rule, 2026-12-31).** 20 RE2 test cases: for each
  system (OB, TT) and each of its 5 injected services, 2 cases with different fault
  types, drawn with the order seed (20261218) from the test cases; the list is written to
  `experiments/v2/nondeterminism_subset.csv` by `experiments/v2/
  select_nondeterminism_subset.py` (drawn 2026-12-31, sha256 `53ca8354...`), before any
  test run. The same subset serves both models.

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
  logged and reported as a rate. Envelope rule (decided 2026-12-28, extended
  2026-12-29): before parsing, `closed_set.extract_reply_json` removes one
  Markdown code fence that wraps the reply and/or text written before a JSON
  object that ends the reply, identically for every model and arm (one shared
  code path). The JSON is never edited and the removed text stays in the
  transcript; text after the JSON, a reply without a final JSON object or
  invalid JSON remain `format_failure`. The share of final replies that needed
  it is reported per model and arm, by kind (`counters.envelope`: fence, prose,
  prose+fence). Offline audit on 2026-12-29: in the 698 final replies of the
  existing gpt-oss-120b dev runs (tuning and smoke) the rule changes no outcome.
- **Primary view (decided 2026-12-09): errors-as-miss.** `format_failure`,
  `abstain` (empty ranking) and errors count as misses in the primary
  analysis; the view that excludes them is a sensitivity analysis. Retry policy
  for provider/endpoint errors [OPEN-19].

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
- **Fallback rule** (section 4.1): single-agent substrate comparison if the
  hierarchical architecture is late.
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

Nothing below has been decided by this draft unless marked **Resolved**. Each
must be resolved (or explicitly declared out of scope) before tagging.

**Resolved on 2026-12-09** (spec 008 revision after the second E0 review):
OPEN-1 (RE3 secondary; RE3-TT engineering pilot), OPEN-4 in part (confirmatory
family = H1 only), OPEN-17 (pseudo-injection 360/360 s), OPEN-19 in part
(errors-as-miss primary), OPEN-24 (RCD repeated at least 3 times), OPEN-26 (A10
and B3 descriptive only), OPEN-27 (no-traces contrast moved to A9t on OB/TT).
OPEN-23: the constitution amendment is in PR #14, still to be merged into the
v2 line before the tag.

**Resolved on 2026-12-16** (author's decisions on the RCE-011 open points,
`experiments/v2/tuning/rce011_log.md`):

- *Repetitions* (part of OPEN-10): the main arms run 3 repetitions per case;
  single-run AC@1 differences below about 0.1 on 30 cases are declared within
  run-to-run noise (section 6.6). Which subset of the non-determinism analysis
  (20 cases x 3) is still open.
- *Finalize rule*: the finalize node skips the L3 round when no candidate of
  the case is confirmable by L3 (answer emitted as `unconfirmed`); accepted as
  part of RDS-054 and of the frozen design.
- *RAG license-header filter*: chunk text is shown without the standard license
  header lines (retrieval unchanged); accepted as part of the A3/A4 definition.
- *L3 upstream-caller bias*: L3 confirms callers of the true service; declared
  a limitation, L3 (frozen by RCE-008) is not reopened.
- *Option C*: reduced case input for every LLM arm, pre-ranking only in A8/A8b
  (section 4.1).

**Resolved on 2026-12-28** (author's decisions before the Sonnet 4.6 dev runs):

- *Envelope rule* (part of RDS-050 / 007 FR5): one code fence wrapping the
  reply is removed before parsing, for every model and arm; the admission gate
  uses the same rule (section 6.7, section 4.2). Motivated by the Sonnet 4.6
  gate: 4 of 10 schema replies were valid JSON inside a fence.
- *Envelope rule, extended (2026-12-29)*: text written before a JSON object
  that ends the reply is also removed (same code path for every model). In a
  2-case Sonnet 4.6 smoke run both final replies were a paragraph of reasoning
  followed by a valid JSON answer, despite the prompt asking for JSON only. The
  open models' existing dev replies are unaffected (offline audit, section 6.7).
- *Prompt caching*: on for Sonnet 4.6, 5-minute TTL (section 4.2).
- *Tool-call budget* (2026-12-29): `max_tool_calls` raised from 40 to 80 for
  every model and arm. On RE2-OB dev, Sonnet 4.6 issues about 2.5 tool calls per
  LLM turn (gpt-oss-120b 0.9) because it requests several evidence tools in
  parallel; its first A2 case reached 40 (shared by the orchestrator and the
  evidence agents) and ended without an answer. gpt-oss-120b never exceeded 22,
  so its dev runs are unaffected. The binding effort limit remains
  `max_llm_calls = 30` and the token budgets.
- *Tool-call budget after the RE3-TT pilot* (2026-12-29): `max_tool_calls`
  raised from 80 to 120 for every model and arm. The RE3-TT engineering pilot
  (section 3: budget and format only, results descriptive; Sonnet 4.6, A2, 10
  cases stratified by service and fault, run
  `experiments/v2/runs/pilot-RE3TT-A2-sonnet/`) reached 80 tool calls in 8 of 10
  cases and ended 3 of them without a final JSON object (forced reply after the
  budget). Cost 0.64 USD per case with caching, about 2.3 times RE2-OB dev. No
  prompt was changed after the pilot.
- *CIRCA on RE3-TT*: not run locally (two `ts-auth-service_f2` cases exceeded
  120 min each); the published figure is used, as for RE2-TT and RE1-TT.

**Resolved on 2026-12-31** (author's decision on the Sonnet 4.6 scope, re-scoping
before the tag under section 8, not a deviation):

- *Sonnet 4.6 scope*: A2, A4, B2 on RE2 OB test (60) and TT test (90), one run per
  case, with repetitions 2-3 on the 20-case non-determinism subset (sections 4.2 and
  6.6). Projected cost about 255 USD with prompt caching (dev and RE3-TT pilot cost per
  case). gpt-oss-120b keeps the whole design, 3 repetitions of the main arms.
- *What each hypothesis keeps with Sonnet 4.6*: H1 (A2 vs A4), H2, H3, H4 (TT vs OB
  part) and H5 (arm x model interaction on A2/A4) are tested with both models. H4
  (no-traces part, A9t), H6 (A2 vs A7) and H7 (A1 vs A2, A3 vs A4) are tested with
  gpt-oss-120b only. Perturbation (section 6.3) and the healthy-control false-positive
  rate are gpt-oss-120b only; whether Sonnet 4.6 profits from knowing the Online
  Boutique names is not tested and is reported as a limitation.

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
