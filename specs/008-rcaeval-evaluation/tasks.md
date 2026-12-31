# Tasks — 008 · Evaluation on RCAEval

> **Source of truth** for this feature's tasks. ID = `RCE-NNN`. Governed by
> `spec.md` / `plan.md`. Depends on `specs/007-redesign-v2/tasks.md`.

**Legend:** `[ ]` pending · `[~]` in progress · `[x]` done · `[!]` blocked.

---

## E0 — Data and non-LLM baselines → CE1, CE2, CE3

- [x] **RCE-001** Download RE2-OB first, then RE2-SS, RE2-TT, RE3, RE1 into
  `data/rcaeval/`; `data_manifest.json` with URLs, sizes, sha256.
  **Progress (2026-11-27):** RE2-OB downloaded and recorded in
  `experiments/v2/data_manifest.json` (md5 matches Zenodo); the rest pending.
  **Progress (2026-11-30):** RE2-SS and RE2-TT are downloaded, extracted to
  `data/rcaeval/full/` and recorded in `data_manifest.json`; size, md5 and
  sha256 re-computed from the local zips and md5 re-checked against the Zenodo
  API (record 14590730): all match. RE3 and RE1 still pending.
  **Status (2026-12-11):** RE2-OB/SS/TT recorded in `experiments/v2/data_manifest.json`;
  RE3 and RE1 not downloaded.
  **Progress (2026-12-04):** RE3 (OB/SS/TT, 30 cases each, code-level faults f1-f5)
  and RE1 (OB/SS/TT, 125 cases each) downloaded and extracted to `data/rcaeval/full/`;
  md5 of all six zips matches the Zenodo API, sha256 recorded in `data_manifest.json`.
  RE3-TT has two `ts-route-service` fault-3 folders (`_f3` and `_f3_1`) with different
  data. Case registration (`cases.csv`) for RE1/RE3 is pending; whether RE3 enters the
  confirmatory sets is open point 1 of the preregistration draft.
  **Status (2026-12-17):** RE1, RE2 and RE3 (all three systems each) are on disk; the six
  RE1/RE3 zips were re-hashed on 2026-12-17 and size, md5 and sha256 match
  `data_manifest.json` (and the Zenodo md5). The 2026-12-11 status line above
  predates the merge of this branch, and preregistration OPEN-1 was resolved on
  2026-12-09 (RE3 secondary, RE3-TT engineering pilot). Done; registration of RE1/RE3
  cases is RCE-003.
- [x] **RCE-002** Schema inspection report `data_schema.md` (columns, units,
  datastore spans present or not, naming per system).
  **Done:** answers which dependencies are untraced per system.
  **Progress (2026-11-30):** `experiments/v2/data_schema.md` covers RE2-OB,
  RE2-SS and RE2-TT (headers of all 270 cases, full reads of 19 sampled
  cases); section 6 answers the untraced-dependency question per system.
  Flags three truncated RE2-OB cases and 12 RE2-TT cases with a reduced
  workload. RE3 and RE1 to be appended when downloaded.
- [~] **RCE-003** Case registry with opaque ids, split and H2/H3 tags.
  **Progress (2026-11-27):** `agent_v2/data/registry.py` builds
  `experiments/v2/cases.csv` (RE2-OB: 90 cases, 30 dev / 60 test); leak test in
  `agent_v2/perturbation/leak_test.py`. H2/H3 tags stay `pending` until the KG
  reference exists (RCE-005).
  **Progress (2026-12-01):** registry rebuilt from `data/rcaeval/full/` for
  RE2-OB/SS/TT (270 cases). Split as specified (author's decision 2026-12-01):
  RE2-OB 30 dev (rep 1) / 60 test, RE2-SS and RE2-TT 90 test each;
  deterministic, no split seed (plan section 2). Opaque ids unchanged (verified against the previous file,
  pinned by a test). New column `quality_flag` from `agent_v2/data/quality.py`
  (rule in plan section 2.1): 5 `truncated` (3 RE2-OB of `data_schema.md` plus
  RE2-TT ts-order-service_delay/1 and ts-train-service_socket/1, confirmed by
  the author on 2026-12-01; 600 s margin kept), 12
  `reduced_workload` (the 12 RE2-TT cases of `data_schema.md`), 253 `ok`.
  Author's decision: flagged cases stay in the main analysis and are also
  analysed separately (sensitivity); `agent_v2/scoring/sensitivity.py` reports
  all vs ok-only metrics for any result JSON. Tests in
  `tests/v2/test_quality_sensitivity.py`. H2/H3 tags still `pending`.
  **Status (2026-12-11):** `experiments/v2/cases.csv` has 270 RE2 rows and no RE3/RE1
  rows; `h2_untraced_dep` and `h3_missing_call` are `pending` in every row.
  **Progress (2026-12-17):** RE3 and RE1 registered (branch v2/rce-003-re3-registry):
  `cases.csv` now has 735 rows, RE2 270 (ids, labels, splits and flags byte-identical),
  RE3 90 (OB 30, SS 30, TT 30, including the `ts-route-service_f3_1` batch as reps 4-6),
  RE1 375 (125 per system); all RE3/RE1 cases are `test` under the unchanged split rule.
  RE3 role per the preregistration (section 3): secondary, main arms only; RE3-TT is also
  the E1 engineering pilot, which the `split` column does not encode (the runner refuses
  `test` cases without `--allow-test`, so the pilot needs an author decision: a `pilot`
  split value or a logged `--allow-test` exception). Quality flags: RE3 87 `ok`, 3
  `reduced_workload` (RE3-TT ts-auth-service f1-f3 rep 4), 0 `truncated`; RE1 375
  `unchecked`. `quality.py` was extended for RE3 (raw `logs.csv`/`traces.csv` when the
  derived files are absent; header-only raw file = absent) and returns `unchecked` when no
  file the rule reads exists (RE1); recorded in plan section 2.1 for the author to accept,
  together with a rule for RE1's 360-2100 s windows if RE1 needs a sensitivity analysis.
  Schema differences in `experiments/v2/data_schema.md` section 8. Tests updated
  (`tests/v2/test_quality_sensitivity.py`: counts per dataset, RE3 flags, RE2 unchanged,
  raw fallback). H2/H3 still `pending` in all 735 rows: no spec gives a computable rule
  (preregistration OPEN-6: "root cause or propagation path involves a dependency without
  spans" needs a definition of the propagation path and of the untraced-dependency set per
  system, including SS where nothing is traced; H3 needs a per-fault definition of
  "expected calls disappear" fixed before seeing outcomes). Not done here: `root_cause.txt`
  (8 RE3-SS cases) contains the answer; the L0 cache does not read it today, but the leak
  test should list it as a forbidden input before any RE3 run.
- [~] **RCE-004** L0 cache for all RE2+RE3 cases (007 M2). Contract fixed first in
  `specs/007-redesign-v2/contracts/l0_and_interface.md`; RE2 now, RE3 after its cases are registered.
  **Status (2026-12-11):** contract `specs/007-redesign-v2/contracts/l0_and_interface.md`
  and cache builder `agent_v2/evidence/cache.py` exist (007 RDS-020..024, PR #29); dev
  tuning in `experiments/v2/l0_dev/tuning.md`; no full RE2 cache recorded yet (RCE-004b),
  RE3 not registered.
  **RE2 cache built (2026-12-17, RCE-004b):** all 270 RE2 cases, variant `main`, one parameter
  hash; manifest `experiments/v2/l0_cache/re2_main_manifest.json`. RE3 still to register.
  **Progress (2026-12-17), RE3 cache:** all 90 RE3 cases (30 per system), variant `main`, same
  parameter hash as RE2; manifest `experiments/v2/l0_cache/re3_main_manifest.json`, written by
  the new `agent_v2/evidence/manifest.py` (reproduces the three RE2 manifests). Builder change:
  a header-only modality file counts as absent (13 RE3-SS `traces.csv`); RE2 output unchanged
  (one case per system rebuilt, sha256 equal to the manifest). Leak test: `root_cause.txt`
  (8 RE3-SS cases) is a forbidden input (`leak_test.FORBIDDEN_CASE_FILES`); the builder opens
  only `inject_time.txt` and the three modality CSVs, checked by an audit-hook test
  (`tests/v2/test_l0_forbidden_inputs.py`). Availability as RE2 (OB logs+traces+error rate, SS
  logs only, TT logs+traces). Evidence per case median OB 22.5, SS 59, TT 152.5; the true
  service is an anomalous candidate in 90/90. `case360`/`control360` not built for RE3: the
  preregistration gives RE3 the main arms only (section 3); about 20 min if the author extends
  the healthy controls to RE3. Details in `experiments/v2/l0_cache/README.md`.
- [~] **RCE-005** KG per system + validation report (007 M3), OB first.
  - 2026-12-01, OB done (branch of this commit): profile
    `config/v2/profiles/ob_upstream.yaml` (upstream OB v0.9.0 `d138db5`,
    pin inferred from data, RCAEval does not state it); builder and validator
    in `agent_v2/kg/` (S1 manifests/chart values, S2 tree-sitter, S3 proto,
    S4 normal-window traces of the dev split, S5 curated, empty for OB);
    rules table `agent_v2/kg/RULES.md` (6 refinements pending author review);
    stack `infrastructure/memgraph-rcaeval-ob/` (Bolt 7689, Lab 3002).
    KG 27 nodes / 38 edges (CALLS 20, DEPENDS_ON 1, USES_DB 1, OWNS_DB 1,
    EXPOSES 15), loaded on 7689, Cypher assertions pass.
    Report `experiments/v2/kg_validation/ob.{json,md}`: fused and fused
    without S4, P = R = F1 = 1.000 at service pair (n = 15), method (n = 20)
    and datastore (n = 2); K1-K11 pass; drift: 4 declared-not-observed
    (LoadGenerator -> Frontend, Frontend -> CartService.EmptyCart, both
    Redis edges), 0 observed-not-declared; 90 cases share one trace edge set.
  - Open: second (human) annotator for the reference and Cohen's kappa
    (FR9.1); author decision on the RULES.md refinements (esp. S1 owner
    evidence via `cartDatabase`); TT (RCE-030) and SS (RCE-040) profiles;
    `tree-sitter-language-pack` is used via `uv run --with`, not added to
    `pyproject.toml`; CLAUDE.md stack table not updated (outside area).
- [~] **RCE-006** Classical baselines B1 on RE2+RE3 (+RE1); compare with
  published numbers.
  **Progress (2026-11-30):** the RCAEval paper reports only RE2-TT (Table 6), so
  the published reference for RE2-OB is GALA+ (Tian et al., ASE'26, Table 1).
  Done: RE2-OB BARO (exact match with GALA+), CIRCA, multi-source BARO and CIRCA,
  TraceRCA; RE2-TT BARO (exact match with Table 6). Trace methods do not run
  through RCAEval 1.12.3 `main.py` on RE2 (it passes the metrics frame, not
  `traces.csv`), so they go through `agent_v2/baselines/rcaeval_trace_adapter.py`.
  Pending: RCD and MicroRank on RE2-OB; CIRCA, TraceRCA and the rest on RE2-TT;
  RE2-SS. See `experiments/v2/baselines/README.md`.
  **Progress (2026-11-30, later):** done on RE2-OB: RCD (AC@1 0.678, one unseeded run)
  and MicroRank (AC@1 0.000, upstream top-11 truncation); on RE2-TT: TraceRCA (0.685 on
  the 73 completed cases, 0.556 with the 17 upstream KeyError failures as misses). All
  within a few points of GALA+ Table 1 / RCAEval Table 6. CIRCA on RE2-TT takes ~36 min
  per case (~54 h for 90, as GALA+ also reports); it was stopped and is to be run on a
  machine that stays on. Next, in order: BARO (+ metric methods) on RE2-SS, MicroRank on
  RE2-TT, then mmBARO/mmCIRCA/RCD on RE2-TT; CIRCA on RE2-TT last.
  **Progress (2026-12-03):** done on RE2-SS: BARO, mmBARO, CIRCA, mmCIRCA, RCD; on
  RE2-TT: MicroRank (same 17 upstream failures as TraceRCA) and mmBARO (one failed case,
  recorded instead of aborting the run). Runs are resumable and serialized by a queue
  (`run_queue.py`) with a lock; `rcaeval_main_resume.py` records per-case failures and,
  since dd44f64, enforces a 60-minute per-case limit (timeouts recorded as errors).
  Running: mmCIRCA on RE2-TT (58/90 on 2026-12-03, 3 timeouts, all `ts-train-service`);
  queued: RCD and CIRCA on RE2-TT. Then: README rows, TFG Cap. 9 macros, RE3/RE1.
  **Progress (2026-12-04):** done on RE2-TT: mmCIRCA (n=83, 7 timeouts; 39 of the 83
  rankings are the silent fallback of a failed PC run, documented in the README) and RCD
  (n=90, single unseeded run, AC@3 0.21 vs 0.64 published). CIRCA on RE2-TT deferred by
  the author: ~55 min/case here, stopped twice by memory pressure; the published figures
  are reported instead and the run stays optional (cloud, ~10 h on 16 vCPU). Next: TFG
  Cap. 9 macros, RCD re-runs for variance, RE3/RE1.
  **Status (2026-12-11):** RE2 results in `experiments/v2/baselines/re2-{ob,ss,tt}/`
  and `experiments/v2/baselines/README.md`; CIRCA on RE2-TT deferred (published figures
  used), RCD variance re-runs in progress, RE3/RE1 not started.
  **Progress (2026-12-14):** RCD variance on RE2-TT closed: 3 runs (rep 1 + `rcd_variance/rep{2,3}`),
  summary `experiments/v2/baselines/rcd_variance/summary/re2-tt_rcd.json` by
  `agent_v2/baselines/rcd_variance.py`; failed = miss AC@1 mean 0.115 (0.100 to 0.133), AC@3
  0.182 (0.156 to 0.211). The AC@3 gap to RCAEval Table 6 (0.64) is larger than the run spread:
  recorded as a reproduction discrepancy (README, RCD variance). 5 timeouts in reps 2-3 (machine
  load). Pending: 3 RCD runs on RE2-OB and RE2-SS; CIRCA on RE2-TT deferred; RE3/RE1.
  **RCD variance done (2026-12-16):** three runs on RE2-OB, RE2-SS and RE2-TT, 0 failures on
  OB/SS; failed = miss AC@1 mean (range) OB 0.667 (0.644-0.678), SS 0.496 (0.467-0.522), TT
  0.115 (0.100-0.133). Summaries in `experiments/v2/baselines/rcd_variance/summary/`.
  **Progress (2026-12-17/18), RE3 and RE1:** runner generalised to the nine datasets
  (`rcaeval_classical.py`, `run_queue.py`), RE2 outputs unchanged (BARO and mmBARO on RE2-SS
  re-run into a temp folder: identical except date and wall time). RE3 inputs are a mirror
  (`rcaeval_re3_mirror.py`): hard links to metrics/traces/inject time, no `root_cause.txt`,
  plus `logts`/`tracets` derived with RCAEval's own converter (the RE3 archives ship none;
  inputs hashed in `experiments/v2/baselines/re3_inputs_manifest.json`). RE3 cross-check via
  RCAEval's Evaluator (main.py prints nothing for f1-f5); all match. Failed = miss, AC@1 /
  AC@3 / Avg@5: RE3-OB BARO 0.000/0.967/0.767, mmBARO 0.000/0.967/0.760, CIRCA
  0.833/1.000/0.960, mmCIRCA 0.700/1.000/0.913, TraceRCA 0.033/0.033/0.047 (2 failed);
  RE3-SS BARO 0.000/0.967/0.740, mmBARO 0.000/0.933/0.740, CIRCA 0.667/0.967/0.893, mmCIRCA
  0.500/0.967/0.880; RE3-TT BARO 0.767/1.000/0.953, mmBARO 0.767/1.000/0.947, TraceRCA fails
  on all 30 (upstream KeyError on post-injection operations, as on RE2-TT); RE1-OB BARO
  0.736/0.928/0.896, CIRCA 0.616/0.888/0.845; RE1-SS BARO 0.848/0.992/0.960, CIRCA
  0.704/0.952/0.902; RE1-TT BARO 0.560/0.808/0.779. No published RE3/RE1 figures in the
  RCAEval paper or GALA+; RE1 figures of the BARO/ASE'24 papers still to be checked.
  Deferred: CIRCA and mmCIRCA on RE3-TT, CIRCA on RE1-TT (TT, ~55 min/case). Running
  (detached queue, log `b1_re3_re1.log`): RCD on RE3 and RE1, MicroRank on RE3-OB/TT.
  Erratum: the RE2-TT RCD reference was the multi-source RCD row of RCAEval Table 6
  (0.10/0.64/0.54); the metric RCD row is 0.09/0.13/0.13 (GALA+ 0.10/0.19), so the "AC@3
  discrepancy" of 2026-12-04 and 2026-12-14 is withdrawn (README, RE2-TT erratum).
  **Progress (2026-12-22), RE3/RE1 queue finished (2026-12-18):** the last eight jobs are in
  `experiments/v2/baselines/` (provenance repo-relative, every registry case covered,
  cross-check OK where a case completed). Failed = miss, AC@1 / AC@3 / Avg@5 (one unseeded
  run for RCD): RE3-OB RCD 0.700/0.733/0.720, MicroRank 0.000/0.033/0.020 (2 failed);
  RE3-SS RCD 0.100/0.467/0.460; RE3-TT RCD 0.000/0.000/0.007, MicroRank fails on all 30
  (same post-injection KeyError and same cases as TraceRCA); RE1-OB RCD 0.560/0.680/0.675;
  RE1-SS RCD 0.384/0.488/0.498 (1 failed, Windows file lock in the resume wrapper);
  RE1-TT RCD 0.096/0.176/0.158. RE1 reference fixed: Pham et al., ASE'24 (DOI
  10.1145/3691620.3695065) Table 5, Avg@5 per fault only, mean of 10 runs, t_Delta = 0 rows;
  BARO FSE'24 used a 100-case set without DISK, not RE1. Avg@5 ours vs published: BARO within
  0.01 on OB/SS; RCD gaps within the measured run-to-run spread; unexplained gaps CIRCA RE1-SS
  (mem 0.89 vs 0.98, delay, loss), CIRCA RE1-OB disk (0.93 vs 0.70), BARO RE1-TT delay (0.58
  vs 0.77); causes unchecked (README, "RE1 against ASE'24 Table 5"). Stays [~]: CIRCA and
  mmCIRCA on RE3-TT and CIRCA on RE1-TT are still deferred.
- [~] **RCE-007** B0 chance, A8 L0-only on all cases.
  **Progress (2026-11-30):** B0 done on RE2-OB, RE2-SS and RE2-TT (90 cases each) by
  `agent_v2/baselines/chance.py` -> `experiments/v2/baselines/<dataset>/b0_chance.json`.
  Same rule as RCAEval 1.12.3 `Evaluator.chance_accuracy` (expected AC@k = min(k, N)/N),
  at service level over the services in each case's `simple_metrics.csv` header; the
  injected service is a candidate in all 270 cases. RCAEval's own `--report-chance`
  count (after windowing and dropping constant columns) and, for OB/TT, the trace-service
  set are stored as secondary figures. See `experiments/v2/baselines/README.md`. A8 is
  pending (needs the L0 cache, RCE-004).
  **Status (2026-12-11):** B0 files in `experiments/v2/baselines/re2-{ob,ss,tt}/b0_chance.json`;
  A8 measured on the 30 dev cases only (`experiments/v2/l0_dev/tuning.md`,
  `experiments/v2/l0_dev/l3_a8b_dev.json`), not yet on all cases.
  **Progress (2026-12-17):** A8 and A8b on all 270 RE2 cases, variant `main` (cache of
  RCE-004b, checked against its manifest), by `agent_v2/baselines/a8_all.py` ->
  `experiments/v2/baselines/<dataset>/{a8,a8b}.json` and `a8_summary.json`; table and notes
  in `experiments/v2/baselines/README.md`. No errors. L3 mode: trace (strict, tol 15 s) on
  OB and TT; fallback with no topology on SS (no traces, no KG until RCE-040), where A8b
  only drops quiet services and equals A8. Test split, AC@1 / AC@3 / Avg@5: OB A8
  0.450/0.850/0.777, A8b 0.550/0.883/0.820; SS A8 = A8b 0.311/0.900/0.762; TT A8
  0.322/0.556/0.533, A8b 0.344/0.600/0.580 (BARO 0.667/0.822/0.800). False rejections of
  the true service on test: 1/60 OB, 5/90 TT (0 on dev). Dev rows reproduce RCE-008.
  A8/A8b on the case360/control360 caches: done 2026-12-18, see the RCE-024 note.
  **Progress (2026-12-17), B0 on RE3 and RE1:** `chance.py` takes the nine datasets (RE1
  metrics file as RCAEval picks it, RE3-TT batch folder, header-only traces = no traces);
  RE2 B0 re-run identical except date and wall time. AC@1 / AC@3 = Avg@5: RE3-OB
  0.081/0.242 (N 12.8), RE3-SS 0.089/0.268 (N 11.4), RE3-TT 0.015/0.044 (N 68.2), RE1-OB
  0.075/0.224 (N 13.4), RE1-SS 0.091/0.273 (N 11.0), RE1-TT 0.016/0.047 (N 64.0). The
  injected service is a header candidate in all 465 cases; it is absent from the RE3-OB
  trace services in 12 of 30 (adservice, cartservice emit no spans).
  **Progress (2026-12-17), RE3:** `a8_all.py --dataset RE3` on the RE3 `main` cache ->
  `experiments/v2/baselines/re3-{ob,ss,tt}/{a8,a8b}.json`, `a8_summary_re3.json` (RE2 outputs
  of the script unchanged). AC@1 / AC@3 / Avg@5: OB A8 0.033/0.867/0.653, A8b 0.200/0.967/0.767;
  SS A8 = A8b 0.600/0.900/0.840; TT A8 0.533/0.933/0.867, A8b 0.233/0.467/0.413. L3 falsely
  rejects the true service in 15/30 RE3-TT cases (11 by an earlier anomaly at
  ts-admin-basic-info-service): the declared upstream-caller limitation, much stronger on
  code-level faults; reported, not tuned (RE3-TT is the pilot). Notes in
  `experiments/v2/baselines/README.md`.

## E0b — L0 and the deterministic layers, no LLM (spec revision 2026-12-09)

- [~] **RCE-004b** L0 first cut merged (PR #29); dev measurement 2026-12-09:
  P(true in S) 1.0 but |S| = 10/10 on RE2-OB dev, A8 AC@1 0.33 / AC@3 0.83.
  Tune thresholds on dev only, then build the full RE2 cache (variants main,
  case360, control360). The quality flag on the normal window only is computed
  from the cache.
  **Progress (2026-12-17):** the three RE2 variants are built, 270 cases each, one
  parameter hash; manifests `experiments/v2/l0_cache/re2_{main,case360,control360}_manifest.json`.
  Finding: L0 flags anomalous entities in every `control360` window (median 6 OB, 7 SS,
  28.5 TT; no case with zero), so the healthy controls measure whether an arm answers "no
  incident" despite L0 anomalies (`experiments/v2/l0_cache/README.md`). Still open: the
  quality flag on the normal window computed from the cache (today `cases.csv` takes it
  from the raw files, `agent_v2/data/quality.py`); RE3 caches after RCE-003 (PR #60).
- [x] **RCE-008** L3 (007 RDS-051) and A8b on dev: L3 verdict on the true
  service, strict vs extended `G_obs`, entry services and entities without
  spans. Decides how much margin the LLM arms have.
  **Progress (2026-12-09):** measured on dev, `experiments/v2/l0_dev/l3_a8b.md`:
  strict `G_obs`, tol 15 s gives 0 false rejections, rejects 59 % of wrong
  candidates, A8b AC@1 0.50 vs A8 0.37. Strict and tol 15 s approved by the author on 2026-12-10 (frozen as
  defaults in `agent_v2/validation/consistency.py`).
- [~] **RCE-009** KG validation protocol (CE12): freeze the TT annotation guide
  (hash), trace cross-check and text sweep as recall bounds, human audit of the
  unobserved KG pairs and >= 100 hard negatives, second person on 30-40 items;
  OB fully human-annotated. `OWNS_DB`: dropped (author, 2026-12-10;
  `agent_v2/kg/RULES.md`).
  **Progress (2026-12-10):** guide frozen (`reference/FROZEN.json`); recall
  bounds done (traces: 55/55 observed pairs in the KG; text sweep: 154/154);
  blind sheet of 79 unobserved positives + 120 hard negatives and a 36-item
  second-person subsample ready (`experiments/v2/kg_validation/tt_audit_prep.md`).
  Pending: the human answers, OB human annotation.

## E1 — Development and freeze → CE4

- [~] **RCE-010** Admission gate results (007 RDS-011); choose second
  factorial model (default gpt-oss-120b).
  **Decision (author, 2026-12-15):** gpt-oss-120b is the second factorial model (admitted,
  `experiments/v2/model_admission.md`). Sonnet 4.6 gate still pending (billed).
  **Progress (2026-12-28):** Sonnet 4.6 gate run: tool calls 100%, strict schema 60% (code
  fences), 100% under the envelope rule of `preregistration.md` §6.7 (author's decision
  2026-12-28, extended to prose before the final JSON on 2026-12-29; same code path for every
  model; offline audit of 698 gpt-oss final replies: 0 outcome changes). Admitted
  (`experiments/v2/model_admission.{json,md}`).
- [~] **RCE-011** Tune prompts, budgets, windows, `tol` on dev (30 cases) only.
  **Progress (2026-12-15):** four iterations with gpt-oss-120b (the second factorial model,
  author's decision 2026-12-15) on the 30 RE2-OB dev cases, log
  `experiments/v2/tuning/rce011_log.md`, runs `experiments/v2/runs/tune-{0..3}-*-gptoss/`.
  Kept: prompt states what CONFIRMED / REJECTED / INCONCLUSIVE mean; verdict-specific
  not-confirmed note; finalize skips the L3 round when no candidate is confirmable (fixes the
  abstain / drift loop; refinement of RDS-054 for the author to accept); RAG chunks shown
  without license-header lines (retrieval unchanged); runner `--workers`. Reverted: listing
  anomalous callees in the L3 output (iteration 2, worse). Final configuration, AC@1 on dev:
  A1 0.567 / 0.467 (two runs), A3 0.567 / 0.600, A2 0.600, A4 0.600 (A8b 0.50). Run-to-run
  rank-1 agreement at T=0 is 18-22 / 30, so single-run differences below about 0.1 are
  noise. Budgets, `tol` 15 s, strict `G_obs` and 600/600 s windows proposed unchanged
  (not binding on OB dev; to be checked on the RE3-TT pilot). Pending: author's acceptance
  and the freeze; Sonnet runs.
  **Decisions (author, 2026-12-16)** on the five open points of the log: (1) the main arms
  run 3 repetitions per case and single-run AC@1 differences below about 0.1 on 30 cases are
  within run-to-run noise; (2) the finalize rule (no L3 round when no candidate is
  confirmable) is accepted as part of RDS-054; (3) the RAG license-header filter is
  accepted as part of the A3/A4 definition; (4) the L3 upstream-caller bias is a declared
  limitation, L3 is not reopened; (5) option C: reduced case input for every LLM arm, the
  evidence-only pre-ranking only in A8/A8b. Also in `preregistration.md` (RCE-013).
  **Progress (2026-12-16), iteration 4 (option C):** case input reduced to case id, time 0,
  windows, candidates, entry service, entities (kind, candidate flag) and availability; the
  evidence is read through tools (single agent: new `get_evidence_summary` plus the
  per-entity tools, which now return their own modality's onset; hierarchical: only through
  the evidence agents; B2: `get_l0_summary` without an entity). Runs
  `experiments/v2/runs/tune-4{,b}-*-gptoss/`, report `experiments/v2/tuning/rce011_tune4_runs.json`.
  AC@1 on dev: A1 0.467 / 0.400 (two runs), A3 0.467, A2 0.600 / 0.467, A4 0.533, B2 0.567,
  all within run-to-run noise of tune-3 (rank-1 agreement between identical runs 21 / 30
  for A1, 17 / 30 for A2); AC@3 lower in every run (0.733-0.800, the pre-ranking no longer
  anchors the lower ranks). Delegation 3.2-3.3 per case in every case (was 0.6-1.0). New
  open point: the hierarchical arms now hit `max_llm_calls = 20` in 6-14 of 30 cases
  (3 empty forced replies -> `format_failure` in one A2 run); budget choice for the author
  before the freeze.
  **Note (2026-12-22, RDS-044):** the author approved code-aware hybrid RAG (R1 BM25 + RRF,
  R4 identifier query expansion) for every arm using RAG, with a per-call cap of 12 000
  returned characters. The A3/A4 dev runs and token figures above used the dense-only
  backend (`dense_v0`); they are not comparable with the new default and the A3/A4 token
  measurements (RCE-012) must be repeated with `hybrid_qexp_v4`. `config_sha256.arms_yaml`
  changes, so earlier run directories cannot be resumed under the new config.
  **Note (2026-12-23):** the leak in the neutral corpora found by the extended gate is fixed
  in the `Rewriter` (third pass, see RCE-025); the neutral indexes must be re-embedded
  before a perturbed run of any RAG variant.
  **Note (2026-12-30):** neutral indexes re-embedded and the retrieval check run
  (2026-12-29, commit 821588b); the author kept `hybrid_qexp_v4` (preregistration note).
  **Progress (2026-12-29), Sonnet 4.6 on dev (prompt caching 5m, one run each):** runs
  `experiments/v2/runs/dev-{A1,A2,B2}-sonnet/`. AC@1 / AC@3 / Avg@5: A1 0.800 / 1.000 /
  0.953; B2 0.867 / 1.000 / 0.973; A2 0.700 / 0.833 / 0.827 (29 scored, 1 format_failure).
  Final replies with prose before the JSON in all 89 scored cases (envelope rule).
  Sonnet issues about 2.5 tool calls per LLM turn (gpt-oss about 0.9): A2 hit
  `max_tool_calls = 40` on its first case (`dev-A2-sonnet-cap40/`, forced prose reply ->
  format_failure), so the cap was raised to 80 for every model (author, 2026-12-29;
  gpt-oss never exceeded 22). With 80, A2 used 27-78 tool calls, and `max_llm_calls = 30`
  bound in 8 of 30 cases (the one format_failure is among them, an empty forced reply).
  Open point for the author: the shared LLM-call budget of the hierarchical arms with
  Sonnet.
  **Progress (2026-12-29), RE3-TT pilot and final dev configuration:** engineering pilot
  on 10 RE3-TT cases (preregistration section 3; Sonnet 4.6, A2): with 80 tool calls, 8/10
  cases hit the cap and 3 ended without a final JSON (`pilot-RE3TT-A2-sonnet/`); the cap was
  raised to 120 (author) and the rerun (`pilot-RE3TT-A2-sonnet-cap120/`) gave 9 scored,
  0 format failures, 1 wall-clock error (an evidence agent made 2 LLM calls in 900 s;
  probably API latency, to be checked), `max_llm_calls = 30` reached in 6/10; 0.70 USD per
  case. gpt-oss-120b on dev with the final budgets (tools 120, LLM calls 30) and the
  envelope rule (`dev-final-{A1,A2,B2}-gptoss/`), AC@1 / AC@3 / Avg@5: A1 0.500 / 0.767 /
  0.700, A2 0.633 / 0.800 / 0.773, B2 0.600 / 0.767 / 0.747, 90/90 scored, no envelope
  removed, max tool calls 25. Sonnet A3 on dev with the dense backend
  (`dev-A3-sonnet/`): 0.800 / 1.000 / 0.953, 3.21 USD; superseded by the hybrid backend of
  RDS-044 (PR #71), like the partial `dev-A4-sonnet` (stopped after 6 cases, not versioned).
  **Progress (2026-12-30), A3/A4 on dev with `hybrid_qexp_v4` (final budgets: tools 120,
  LLM calls 30):** runs `experiments/v2/runs/dev-final-{A3,A4}-{gptoss,sonnet}/`, 30/30
  scored in each, no format failures. AC@1 / AC@3 / Avg@5: gpt-oss A3 0.500 / 0.733 / 0.693,
  A4 0.667 / 0.800 / 0.800; Sonnet A3 0.800 / 1.000 / 0.960, A4 0.700 / 0.867 / 0.847.
  `max_llm_calls = 30` reached in 1 case (gpt-oss A4) and 2 cases (Sonnet A4); max tool
  calls 13 / 25 (gpt-oss A3 / A4) and 29 / 71 (Sonnet). Envelope rule applied in every
  Sonnet case (prose before the JSON), never with gpt-oss. Incident: the Sonnet A4 run hit
  the Anthropic workspace usage limit at case 14 (HTTP 400, recorded as non-infrastructure,
  so not retried); the 17 error records were removed from `cases.jsonl` (backup kept
  outside the repo) and the cases rerun on resume after the author raised the limit. The
  billing limit should be classed as infrastructure (open point, with the wall-clock error
  of the RE3-TT pilot). Sonnet A1, A2 and B2 on dev ran with the earlier tool caps (40 / 80),
  not with 120.
  **Progress (2026-12-30), extra arms with gpt-oss-120b on dev (final config):**
  `dev-final-{A5,A6,A7}-gptoss/`, AC@1 / AC@3 / Avg@5: A5 (KG as text) 0.600 / 0.800 /
  0.760, A6 (no knowledge) 0.667 / 0.833 / 0.807, A7 (A2 without L3) 0.500 / 0.767 / 0.713
  (29 scored, 1 format_failure). A6 matches A4 (0.667) and beats A2 (0.633) on AC@1: on OB
  dev the knowledge source adds nothing measurable with gpt-oss, within the run-to-run noise
  of section 6.6. Two A6 cases were first recorded as wall-clock errors (about 4 500 s each)
  while the machine was stalled by memory pressure and the queue was killed; their records
  were removed and the cases rerun on resume (both scored, about 96 s each).
  **Progress (2026-12-31), repetitions on dev (input for section 6.6 and the power
  simulation):** gpt-oss-120b reps 2 and 3 of A1-A4 and B2 (`dev-final-<arm>-gptoss-rep{2,3}/`,
  `--rep`), AC@1 rep1 / rep2 / rep3 (mean): A1 0.500 / 0.500 / 0.433 (0.478), A2 0.633 /
  0.533 / 0.667 (0.611), A3 0.500 / 0.533 / 0.400 (0.478), A4 0.667 / 0.533 / 0.667 (0.622),
  B2 0.600 / 0.633 / 0.600 (0.611); 3 format failures in 450 cases. Pairwise top-1
  agreement between runs (of 30): A1 18-22, A2 21-23, A3 18-22, A4 21-22, B2 25-27; the
  same top-1 in all three runs: A1 15, A2 19, A3 16, A4 18, B2 25. Sonnet 4.6 A1 rep 2
  (`dev-final-A1-sonnet-rep2/`, 2.93 USD): AC@1 0.767 (rep 1 0.800), top-1 agreement with
  rep 1 in 27 of 30 cases.
- [~] **RCE-012** Measure tokens/case; refine cost estimate (plan §6); user
  confirms scope.
  **Progress (2026-12-15):** gpt-oss-120b on RE2-OB dev, mean tokens per case (input +
  output): A1 about 40k, A3 about 52k, A2 about 37k, A4 about 47k, single kg_text about
  27k, single none about 25k (`experiments/v2/tuning/rce011_log.md`). TT and Sonnet pending.
  **Progress (2026-12-16):** with the reduced case input (option C): A1 about 46k, A3 about
  89k, A2 about 46k, A4 about 53k, B2 about 15k (`rce011_log.md`, iteration 4).
  **Note (2026-12-17):** optional Anthropic prompt caching is implemented and OFF by default
  (`prompt_caching: 5m|1h` per model in `config/v2/models.yaml`; automatic top-level
  `cache_control`; billing only, requests byte-identical when off). Records gain
  `cache_read_input_tokens` / `cache_creation_input_tokens`; `input_tokens` keeps meaning
  every prompt token (uncached + writes + reads); cost per case from
  `config/v2/pricing.yaml` via `agent_v2/reporting/cost.py` (`agent_v2/README.md`, "Prompt
  caching"). Turning it on for the Sonnet runs before the freeze is the author's decision;
  if turned on, it must be declared in the preregistration.
  **Decision (author, 2026-12-28):** caching `5m` on for Sonnet 4.6 only, declared in
  `preregistration.md` §4.2.
  **Progress (2026-12-29):** Sonnet 4.6 on RE2-OB dev, tokens per case (input + output)
  and cost with caching: A1 about 69k, $0.095 ($0.235 without cache); B2 about 103k, $0.160
  ($0.339); A2 about 99k, $0.280 ($0.395). Spent on the gate, smokes and dev runs: about
  $17 of the $30 loaded.
  **Progress (2026-12-30):** A3/A4 with `hybrid_qexp_v4` on RE2-OB dev, mean tokens per
  case (input + output): gpt-oss A3 about 68k, A4 about 61k; Sonnet A3 about 70k, $0.103 per
  case ($0.237 without cache, $3.09 the run); Sonnet A4 about 116k, $0.287 ($0.439, $8.61 the
  run; the partial spend of the case cut by the usage limit is not in the records). Anthropic
  spend to date about $47.
- [~] **RCE-013** Write `preregistration.md` (single primary endpoint per spec §3-4, power
  simulation, fallback rule; H1-H7, metrics, Holm family, TOST
  margins, budgets, models, arms); user commits and tags
  `v2.0-redesign-prereg`.
  **Progress (2026-12-02):** draft written in `experiments/v2/preregistration.md`
  (values taken from 007/008 only; section 12 lists 27 open points for the
  author). Pending: author approval, resolution of the open points, frozen
  config values from RCE-010..012, and the tag. Not frozen until tagged.
  **Note (2026-12-22):** `preregistration.md` §4.3 gains the RDS-044 retrieval variants and
  their decision rule (adopt R1+R4; V0/V1/V4 recall@5/10 per tool descriptive only), written
  before the retrieval check is rerun.
  **Note (2026-12-31):** Sonnet 4.6 scope decided by the author (budget): A2, A4, B2 on RE2
  OB + TT test, one run per case, repetitions 2-3 on a 20-case non-determinism subset
  (`experiments/v2/nondeterminism_subset.csv`, drawn by seed); about 255 USD projected.
  gpt-oss-120b keeps the whole design. Written in `preregistration.md` sections 4.2, 6.6
  and 12; still to be tagged.
  **Progress (2026-12-09):** aligned with the revised spec (H1 sole confirmatory
  endpoint, A8b/A9t, healthy controls 360/360 s, errors-as-miss primary);
  7 open points resolved, listed at the top of section 12.
  **Decisions (author, 2026-12-16), recorded in `preregistration.md` (§4.1, §6.6 and the
  "Resolved on 2026-12-16" block of §12):** (1) the main arms run 3 repetitions per case;
  single-run AC@1 differences below about 0.1 on 30 cases are declared within run-to-run
  noise; (2) finalize skips the L3 round when no candidate is confirmable, accepted as part
  of RDS-054; (3) the RAG license-header filter is accepted as part of the A3/A4
  definition; (4) the L3 upstream-caller bias is declared a limitation, L3 is not reopened;
  (5) option C: reduced case input for every LLM arm, the evidence-only pre-ranking only in
  A8/A8b.
  **Progress (2026-12-17), runner support for OPEN-11 and OPEN-19:** `agent_v2/runner.py`
  now (a) runs the cases of each run in a seeded shuffle per (arm, model, repetition):
  `--order-seed` (default 20261218, proposed in OPEN-7/OPEN-11) and `--rep`; seed, derived
  seed, the order and its sha256 are written to `run.json` (`run_order`), a resumed run
  continues the same order and a different seed/rep on resume is refused; and (b) re-runs a
  case whose attempt raised an infrastructure error (connection, timeout, HTTP 408/429/5xx
  after the provider client's own retries, ngrok endpoint gone), never a model outcome, up
  to `--max-attempts` (default 3 = 1 + 2 retries); every attempt is in the case record
  (`attempts`, `n_attempts`, per-attempt `error_kind`/`error_class`/`status_code`) and a case
  whose attempts all fail stays `error`. Classification in `agent_v2/run_policy.py`. Neither
  option enters `config_sha256`, so existing dev runs resume unchanged. Pending: the seed
  value and the retry policy (classification, max attempts, wait) are to be declared in
  `preregistration.md` (§4.3/§6.7/§10) by the author.
  **Note (2026-12-17):** decision sheet for every point still open, with options,
  recommendation, consequence and code change per point (nothing decided):
  `experiments/v2/prereg_open_points.md`. Its power / type I / TOST figures come from a
  seed-fixed simulation calibrated on dev runs and B1
  (`experiments/v2/results/prereg_sim/power_sim.{py,json}`). To decide first: OPEN-12/13
  (the bootstrap as implemented is anti-conservative, type I 0.065-0.10), OPEN-10 (which
  arms get 3 reps; `compare.py` refuses unequal reps) and OPEN-23 (PR #14 targets `main`
  and its §7 contradicts the 3-rep decision).
  **Note (2026-12-17), OPEN-23:** the RDS-001 constitution amendment (PR #14, which targets
  `main`) is carried onto `dev-v2` (branch v2/rds-001-constitution-devv2) with one dated
  addendum (2026-12-17) aligned with the author's decisions of 2026-12-16: §7 now says the
  main arms run 3 repetitions per case (A2, A4, B2 per `preregistration.md` §4.2), averaged
  per case, unit = injection case, cluster resampling; whether A1/A3 and the extra arms also
  get 3 repetitions, and whether the 20-case non-determinism subset stays, is left to
  OPEN-10. It also states option C (reduced case input for every LLM arm, pre-ranking only
  in A8/A8b) and reads "same window" per cache variant (600/600 s main, 360/360 s for
  `control360`/`case360`). Still saying "pre-declared subset": 007 spec "Constitution
  amendment" §7 bullet, 008 spec §4 and `preregistration.md` §5.1; to align once OPEN-10 is
  decided. OPEN-23 closes when that PR is merged (PR #14 to be closed in its favour).

## E2 — Online Boutique test → CE5, CE6, CE7

- [ ] **RCE-020** Factorial A1-A4 x 2 models on OB test (RE2 reps 2-3, 60).
- [ ] **RCE-021** Extra arms A5, A6, A7, A9t x 2 models on OB test (A9 metrics/logs and
  A10 optional).
- [ ] **RCE-022** Main arms A2, A4, B2 on the other admitted models.
- [ ] **RCE-023** B2 simple harness and B3 contemporary agent on OB test.
- [ ] **RCE-024** Healthy controls for all arms run on OB.
  **Progress (2026-12-18), no-LLM arms only (task stays open for the LLM arms):**
  `a8_all.py --variant {case360,control360}` on the RE2 caches of those variants (270 cases
  each, checked against their manifests) -> `experiments/v2/baselines/re2-{ob,ss,tt}/
  {a8,a8b}_{case360,control360}.json`, `a8_summary_{case360,control360}.json`; `main`
  outputs unchanged. Window effect, test AC@1 / AC@3 / Avg@5, main -> case360: OB A8b
  0.550/0.883/0.820 -> 0.517/0.850/0.807, TT A8b 0.344/0.600/0.580 -> 0.267/0.567/0.536,
  SS 0.311/0.900/0.762 -> 0.322/0.833/0.738. Controls: L0 flags entities in every window
  (median OB 6, SS 7, TT 28.5; min 2/2/14) and L3 confirms the A8b top-1 in 41/90 OB and
  82/90 TT healthy windows (SS: no topology, INCONCLUSIVE 90/90; with the declared KG of
  RCE-040, 2026-12-23: 57/90); A8b is never empty. So
  L0 + L3 cannot answer "no incident"; the false-positive rate must come from the LLM arms.
  Notes in `experiments/v2/baselines/README.md`.
- [ ] **RCE-025** Perturbation (neutral level only since 2026-12-09) for A2/A4 x 2 models;
  leak gate; TOST.
  **Progress (2026-12-16):** infrastructure ready (branch v2/rce-025-perturb-infra). Renamed
  KG stacks `infrastructure/memgraph-rcaeval-{ob,tt}-neutral/` (Bolt 7692/7693, Lab
  3005/3006), loaded by `agent_v2/kg/cli.py load --perturbation neutral --bolt-uri ...`
  (refuses 7687-7691, refuses to clear an unperturbed graph): OB 27/37, TT 305/454, equal
  to the exports; Cypher assertions pass and the Memgraph dump has 0 rename tokens
  (`experiments/v2/perturbation/kg_load_{ob,tt}.json`). Renamed RAG indexes with
  qwen3-embedding-8b in `experiments/v2/rag/cache/neutral/` (OB 146, TT 909 chunks; records
  in `experiments/v2/rag/neutral/`). Without an LLM, the runner's preflight passes for
  A1-A4 on three RE2-OB dev cases and the TT knowledge surface passes; a kg backend bound
  to 7689 and the unperturbed indexes are caught. How-to:
  `experiments/v2/perturbation/README.md`. Pending: the runs and TOST.
  **Note (2026-12-23, RDS-044/RCE-025):** the neutral rename left original names glued
  inside longer identifiers (`frontendServer`, `chargeCard`, `OrderServiceImpl`, `AuthDto`,
  `seat.service.SeatServiceImpl`): the extended gate (BM25 vocabulary + joined words) found
  6 hits in the OB and 28 in the TT neutral corpus, and the same fragments were visible to
  `dense_v0`, to the TT renamed KG (code paths, handler names) and to every renamed TT L0
  entry (Java logger names in log templates; no TT dev case was ever run perturbed). The
  `Rewriter` gained a third pass that renames word runs at camel/separator boundaries
  inside identifiers (`agent_v2/perturbation/rename_map.py`, `tests/v2/
  test_rename_identifiers.py`); words are never cut (`reorder`, `authority` stay) and
  single-word originals keep the whole-token policy. Rename maps and their sha256 are
  unchanged. Freshly renamed corpora: 0 hits OB and TT (30/146 OB and 246/909 TT chunks
  change). Renamed OB KG and OB L0 unchanged; renamed TT KG sha256 `3a6f5daa...` ->
  `52909afd...`; 269 of 270 TT L0 entries (main, case360, control360) change. Pending before any perturbed run: re-embed
  both neutral indexes (`VLLM_BASE_URL`) and rewrite `neutral/<sys>/bm25.json`; reload the
  TT neutral stack (7693) and rewrite `kg_load_tt.json`. Commands in
  `experiments/v2/perturbation/README.md`.
  **Progress (2026-12-30), first perturbed runs (dev, engineering check, gpt-oss-120b):**
  `dev-neutral-{A2,A4}-gptoss/` on RE2-OB dev with the neutral rename (renamed KG on Bolt
  7692, neutral RAG indexes re-embedded on 2026-12-29), 30/30 scored each, the leak gate
  passed. AC@1 / AC@3 / Avg@5: A2 0.433 / 0.833 / 0.767 (unperturbed 0.633 / 0.800 /
  0.773), A4 0.533 / 0.800 / 0.767 (unperturbed 0.667 / 0.800 / 0.800). AC@1 drops 0.20
  (A2) and 0.13 (A4), AC@3 does not; dev only, single runs, not a test of the perturbation
  hypothesis.
- [ ] **RCE-026** Non-determinism subset (20 cases x 3).
- [ ] **RCE-027** Gate: A2 above chance and compared with BARO; report.

## E3 — Train Ticket (core; needed for H4) → CE8

- [~] **RCE-030** Train Ticket profile/KG/validation (007), main and factorial
  arms, healthy controls.
  - 2026-12-02 static KG done (branch v2/rce-030-kg-tt): Train Ticket
    v0.1.0 (56b95d7) pinned from RE2-TT metadata; S1/S2/S3, S5 empty, no S4;
    305 nodes / 455 edges; vs A1: pair F1 1.000, method 1.000, datastore
    0.687. Pending: blind A2 + kappa, author's tt_human.yaml, decisions on
    S4 for a test-only system, OWNS_DB rule, unused datastores (RULES.md);
    Memgraph load (stack 7691/3004, spec 007 plan section 1); arms and healthy controls.
  - 2026-12-03 blind A2 done (tt_a2.yaml, commit 5974237): kappa A1 vs A2
    service_pair 0.988, method 0.990, datastore 1.000. The only 3
    disagreements are calls to TsNotificationService whose sole call sites are
    commented out (A2 excludes them as unreachable); left for the author to
    adjudicate. ANNOTATION_GUIDE_TT.md section 12 clarifies the 8 ambiguous
    cases A2 reported. Still pending: the author's tt_human.yaml and the
    decisions listed above.
  **Status (2026-12-11):** TT KG in `experiments/v2/kg/tt/`, profile
  `config/v2/profiles/tt_v010.yaml`, stack `infrastructure/memgraph-rcaeval-tt/` (7691),
  validation `experiments/v2/kg_validation/tt.{json,md}`; human audit pending (RCE-009);
  arms and healthy controls not started.

## E4 — Secondary: RE3 and Sock Shop (optional since 2026-12-09; A9t on OB/TT answers the no-traces question)

- [ ] **RCE-040** Sock Shop profile/KG/validation (007; reference from manual
  annotation only, since there are no traces). Main arms with the trace evidence
  agent disabled and L3 in declared-topology fallback mode; healthy controls.
  **Progress (2026-12-18), static KG and validation scaffolding (not done):** profile
  `config/v2/profiles/ss_upstream.yaml`, poly-repo pin inferred from RE2-SS metadata only
  (deployment repo microservices-demo `9dff06f` + eight service repos at the image tags
  of its manifests, each the last tag of its repository; pod set, container list and log
  templates checked; RCAEval's own `loadgenerator` is the only extra workload). KG
  `experiments/v2/kg/ss/` (S1 manifests + `application.properties`, S2 tree-sitter incl.
  Node.js `request` clients, S3 Spring MVC + Spring Data REST + gorilla/mux routes, no S4):
  61 nodes / 79 edges (CALLS 25, EXPOSES 47, USES_DB 7; RabbitMQ modelled as a datastore),
  of which 6 CALLS are S5 curated edges for `orders` calls S2 cannot resolve (helper-built
  URIs, hypermedia links), marked pending author approval; without them 73 edges. Every
  OB/TT artifact regenerates byte for byte. Structural checks without a reference
  (`validate` without `--reference`): K1-K10 pass; deployment conformance matches with the
  declared extra workload; text-sweep recall bound 14/15 KG pairs named in code
  (`experiments/v2/kg_validation/ss_structural.{json,md}`, `ss_text_sweep.json`). Stack
  `infrastructure/memgraph-rcaeval-ss/` (Bolt 7690, Lab 3003); loader dry run only (Docker
  was not running). KG export registered in `agent_v2/knowledge/interface.py`, so L3 on
  RE2-SS now runs fallback/declared instead of fallback/none (OB/TT unchanged). Blind
  annotation guide and template for the author: `agent_v2/kg/validator/reference/
  ANNOTATION_GUIDE_SS.md`, `ss_human_TEMPLATE.yaml` (draft, not frozen). Refinements
  12-20 in `agent_v2/kg/RULES.md`. Pending: author decisions (S5 edges, broker as
  datastore, guide freeze), `ss_human.yaml`, Memgraph load, A8/A8b SS rows re-run with
  the declared topology, main arms, healthy controls.
  **Decisions (author, 2026-12-23):** the six S5 curated edges are approved (author field
  updated, KG rebuilt: 61 nodes / 79 edges, only the author strings change); RabbitMQ stays
  a `:Database` with `USES_DB`, declared as a simplification (no RE2-SS fault targets the
  broker). **Progress (2026-12-23):** KG loaded into the RE2-SS stack (7690), Memgraph
  assertions K2-K9 pass (`experiments/v2/kg/ss/memgraph_assertions.json`), structural
  validation re-run with them (no constraint fails). A8/A8b re-run on every cache variant
  (RE2 main/case360/control360, RE3 main): OB/TT unchanged apart from provenance; SS A8b
  now on fallback/declared: RE2-SS 0.311/0.900/0.762 -> 0.411/0.911/0.802, case360 0.322/
  0.833/0.738 -> 0.367/0.867/0.771, RE3-SS 0.600/0.900/0.840 -> 0.600/0.933/0.847; L3 on
  the true service RE2-SS 83 C / 7 I / 0 R; healthy SS controls: A8b top-1 CONFIRMED 57/90.
  Pending: `ss_human.yaml` (blind annotation, author), guide freeze, main arms.
- [~] **RCE-041** Implement and test the L3 fallback mode (007) before RCE-040.
  **Status (2026-12-16):** implemented (007 plan §7 "Fallback mode"):
  `agent_v2/validation/consistency.py` (`select_mode`, `declared_edges[_for]`, fallback
  verdicts with `mode`/`topology`), `agent_v2/evidence/no_traces.py` (no-traces view of a
  cache, equal to a cache built without `traces.csv`), wiring in `EvidenceTools`, the agents
  and the runner (`drop_modality: traces`, run record `l3_mode`), arms `A9t-A2`/`A9t-A4` in
  `config/v2/arms.yaml`; `tests/v2/test_l3_fallback.py`. Trace mode unchanged (RCE-008
  table reproduced). Dev (RE2-OB, traces dropped, tol 15 s): true service 22 CONFIRMED / 6
  INCONCLUSIVE / 2 REJECTED, wrongRej 0.58, A8b AC@1 0.47
  (`experiments/v2/l0_dev/l3_fallback_dev.md`). RE2-SS not run: no dev cases and no KG yet
  (L3 there is fallback/none until RCE-040). Open for the author: accept 2/30 false
  rejections or a fallback-only tol; KG-derived topology in the RAG arm of A9t.
  **Decisions (2026-12-16, author):** (1) fallback-only `tol_fallback_s: 30` in
  `config/v2/arms.yaml` (trace mode keeps the frozen 15 s); on RE2-OB dev with traces dropped it
  gives 24/6/0 CONFIRMED/INCONCLUSIVE/REJECTED for the true cause (0 false rejections; wrong
  candidates rejected 51% vs 58% at 15 s). The tol used is recorded in `l3_mode.tol_s`.
  (2) A9t-A4 (RAG) uses the KG-derived declared topology in L3, like G_obs in trace mode:
  accepted and to be declared in the preregistration. (3) No fallback sentence in the system
  prompt; only the verify tool description changes.

## Analysis and artifact → CE9, CE10, CE11

- [~] **RCE-050** Statistics per plan §4; results JSON.
  **Status (2026-12-16):** tool built, not yet run on test data. `agent_v2/stats/compare.py`
  (CLI) and `agent_v2/stats/methods.py` (exact McNemar, Holm, stratified cluster bootstrap,
  TOST, rank-1 agreement); loading, split guard, configuration check and per-case averaging
  reused from RDS-070 `agent_v2/reporting/macros.py` (new shared `case_hit_table`). Output:
  results JSON schema `rce050-stats/1` (documented in `agent_v2/README.md`) plus a markdown
  summary under `experiments/v2/results/`, with run, registry and code sha256 and the
  commit; deterministic. Per arm AC@1/AC@3/Avg@5 with cluster bootstrap CI95 (clusters
  (dataset, system, service, fault), strata (dataset, system, fault), 10 000 resamples,
  seed 20261216); paired differences with the same bootstrap; exact McNemar on the rank-1
  hit; Holm on the confirmatory family (A2-A4 per model) and on the secondary family; TOST
  only with `--tost-margin`; every block on primary/answered views, all/`quality_ok`
  cases, pooled and per system; rank-1 agreement across repetitions (RCE-026). Tests
  `tests/v2/test_stats.py`. Development check only (dev split, labelled as such):
  `experiments/v2/results/dev/` (tune-5 A2 vs A4, tune-4 A2 vs A1, tune-4+4b with two
  repetitions). Open for the author (parameters until decided): alpha and seed (OPEN-7),
  H1 one-sided or two-sided (OPEN-3), how averaged repetitions enter McNemar (OPEN-12,
  strict majority used), bootstrap scheme (OPEN-13), TOST margin (OPEN-15), Holm on
  sensitivity blocks (OPEN-2/4); the cross-model logistic regression / GEE (OPEN-16) is not
  implemented.
  **Note (2026-12-17): analysis options of the decision sheet, code ready, defaults
  unchanged.** `experiments/v2/prereg_open_points.md` recommendations are implemented as
  selectable options of `agent_v2/stats/compare.py` / `methods.py`, recorded in
  `parameters.analysis_options` (schema `rce050-stats/2` when any is non-default):
  OPEN-12 `--signflip` (cluster sign-flip on per-case AC@1 differences, exact up to 20
  clusters, else seeded Monte Carlo; McNemar still reported) and `--family-test signflip`;
  OPEN-13 `--bootstrap-strata system`; OPEN-10 `--unequal-reps rep1`; OPEN-4 `--families`
  with a declared family (proposal `config/v2/analysis_families.yaml`, not adopted);
  OPEN-16/H5 `--model-interaction` (difference of differences, sign-flip). Defaults await
  the author's decision; when taken, only the defaults flip (plus preregistration text).
  With defaults the dev files differ from the earlier code only by the added
  `analysis_options` key. Tests in `tests/v2/test_stats.py` (type I sanity on null data,
  exact tiny cases, option recording, defaults unchanged). Not covered: between-subset
  contrasts (H4-size, H2/H3) and the GEE (descriptive, OPEN-16).
  **Note (2026-12-18): dev files regenerated after the RE3/RE1 registry change.** The three
  `experiments/v2/results/dev/` files recorded registry sha256 `f99da3b3d146` (commit
  `0c69523`); after RCE-003 (RE3 and RE1 cases) the registry is `6ffb812a18ce`. Rerun with
  the commands of `experiments/v2/results/README.md` (current defaults, no options) at
  `b172b4d`. Only provenance changed: `commit`, `inputs.registry.sha256`,
  `inputs.code_sha256` of `stats/compare.py` and `stats/methods.py`, plus the
  `parameters.analysis_options` key (all defaults) added by the 2026-12-17 code; schema
  still `rce050-stats/1`, every statistic identical (key-by-key comparison). No generated
  macro or table reads these files (RDS-070 macros read the run directories).
  `experiments/v2/results/prereg_sim/power_sim.json` still records the old registry hash
  and was not regenerated here.
- [ ] **RCE-051** Macros and tables via 007 RDS-070 into the docs repo.
- [ ] **RCE-052** Cost-effectiveness tables (successes per 1k tokens).
- [ ] **RCE-053** Anonymized artifact bundle ready for a DOI deposit.
