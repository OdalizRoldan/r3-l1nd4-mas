# Decision sheet: open points of the preregistration (RCE-013)

Written 2026-12-17 to prepare the freeze of `experiments/v2/preregistration.md`
(tag `v2.0-redesign-prereg`). Nothing here is decided: every "Recommendation" is a
proposal for the author. Points already resolved on 2026-12-09 and 2026-12-16
(section 12 of the preregistration) are not repeated, except where a resolved
decision left a sub-question open.

Base: `origin/dev-v2` at `2f30859`. Sources: preregistration §12, spec/plan/tasks 008
(RCE-050 entry), `agent_v2/stats/{compare,methods}.py`, `agent_v2/runner.py`,
`experiments/v2/results/dev/`, `experiments/v2/tuning/rce011_log.md`, PR #14 branch
`origin/v2/rds-001-constitution` (`c3d5db8`).

## 0. Simulation used below (development-derived, not test results)

Script `experiments/v2/results/prereg_sim/power_sim.py` (sha256 `6ca3d1d9e169...`),
output `experiments/v2/results/prereg_sim/power_sim.json` (sha256 `61a7aa83cc31...`),
run at commit `2f30859`, seed 20261217, 1 000 data sets per cell (Monte Carlo SE of a
rate <= 0.016), 2 000 bootstrap resamples and 2 000 sign flips per data set. Every input
file is listed with its sha256 in the JSON. No API, LLM or KG call.

- **Effect and variance source (dev, gpt-oss-120b, option C input, RE2-OB rep 1, 30
  cases):** runs `tune-4/4b/5-A2`, `tune-4/5-A4`. Mean AC@1 0.560; rank-1 hit
  disagreement between two runs of the same arm 0.192 (4 pairs); between an A2 run and an
  A4 run 0.217 (6 pairs). So the A2-A4 disagreement on dev is barely above run-to-run
  noise. Calibrated latent-probit model: s = 2.13, cross-arm correlation rho = 0.94.
- **Cluster correlation source (B1):** intra-class correlation of the rank-1 hit within
  (service, fault) on RE2-OB test and RE2-TT, 11 classical runs: 0.03 to 0.87, median
  0.41 (RCD on OB), used as base; 0 and 0.8 as sensitivity.
- **Design simulated:** primary endpoint, OB 30 clusters x 2 cases + TT 30 clusters x 3
  cases = 150 cases, 12 strata (system, fault), true A2-A4 difference delta imposed as a
  uniform latent shift. TT has no LLM dev data: its hit rate is set to OB's (0.56);
  0.35 as sensitivity.
- **Limits:** one model (gpt-oss), 30 dev cases, an effect model that spreads the gain
  over all cases. Sonnet's run-to-run noise is unknown. Read the numbers as orders of
  magnitude.

Key results (two-sided alpha 0.05 unless stated; base scenario).

Type I error at delta = 0 (nominal 0.05):

| Test | 3 reps | 1 rep | range over sensitivity cells (3 reps) |
|---|---|---|---|
| Cluster bootstrap, strata (system, fault) as implemented | 0.065 | 0.073 | 0.065-0.103 |
| Cluster bootstrap, strata system only | 0.050 | 0.049 | 0.049-0.074 |
| Cluster sign-flip test on per-case mean differences | 0.037 | 0.028 | 0.028-0.052 |
| Exact McNemar on strict-majority hit | 0.020 | 0.025 | 0.020-0.034 |

Power (rejection rate) by true difference delta, 3 reps per case (1 rep in brackets):

| delta | bootstrap (system, fault) | bootstrap (system) | sign-flip | McNemar majority |
|---|---|---|---|---|
| 0.05 | 0.64 (0.31) | 0.56 (0.25) | 0.49 (0.21) | 0.28 (0.21) |
| 0.075 | 0.89 (0.54) | 0.86 (0.48) | 0.82 (0.42) | 0.53 (0.42) |
| 0.10 | 0.99 (0.78) | 0.99 (0.72) | 0.98 (0.65) | 0.82 (0.66) |
| 0.125 | 1.00 (0.92) | 1.00 (0.89) | 1.00 (0.85) | 0.95 (0.85) |
| 0.10, rho 0.7 | 0.88 | 0.83 | 0.80 | 0.64 |

Minimum detectable difference at 80 % power (base scenario, two-sided 0.05): about
0.07 with 3 reps and a sign-flip or system-stratified bootstrap, about 0.10 with
McNemar on the majority, about 0.11-0.12 with 1 rep. With rho 0.7 (A2 and A4 less
alike than on dev) it rises to about 0.10. Under Holm with two models, the first test
is at alpha 0.025: power drops by a few points (JSON, `one_sided_0.025` /
`two_sided_0.025`).

TOST reachability (probability that the 90 % bootstrap interval lies inside +-margin
when the true difference is 0):

| Contrast | +-0.05 | +-0.10 | +-0.15 |
|---|---|---|---|
| Primary A2-A4, 150 cases, 3 reps | 0.43 (rho 0.7: 0.05) | 0.99 (rho 0.7: 0.83) | 1.00 |
| Primary, 1 rep | 0.02 | 0.71 | 0.99 |
| Perturbation, OB 60 cases, 3 reps | 0.03-0.10 | 0.71-0.86 | 0.98-1.00 |
| Perturbation, OB 60 cases, 1 rep | 0.00 | 0.13-0.19 | 0.62-0.71 |

## 1. Points that block other decisions

Decide these first; several others follow from them.

1. **OPEN-12 + OPEN-13 (confirmatory test for AC@1).** The bootstrap as implemented is
   anti-conservative, and McNemar on the majority wastes the 3 repetitions.
2. **OPEN-10 (which arms get 3 repetitions).** `compare.py` refuses pairs with unequal
   repetitions (`check_pairing`), so H7 (A2 vs A1), H6 (A2 vs A7) and A9t cannot be
   analysed if only A2/A4/B2 have 3 reps. This also fixes the run count and cost.
3. **OPEN-23 (constitution).** PR #14 targets `main`, not `dev-v2`, and its §7 text
   ("repetitions only on a pre-declared subset") contradicts the 2026-12-16 decision
   (3 repetitions per case for the main arms).

## 2. Statistics

### OPEN-12: how averaged repetitions enter McNemar; which test is confirmatory

- **Question:** with 3 reps per case and clustering, which test produces the H1 p-value?
- **Options:** (a) exact McNemar on strict-majority hit (current); (b) McNemar on rep 1
  only; (c) cluster bootstrap p / CI as the test, McNemar reported; (d) cluster sign-flip
  randomisation test on per-case mean differences (cluster = (system, service, fault)),
  McNemar and bootstrap CI reported.
- **Recommendation:** (d) as the confirmatory test, with the bootstrap CI as the
  estimate and McNemar on the majority as a reported secondary check. Reason: it uses the
  averaged repetitions as the spec requires, respects clustering (CE5), keeps its level
  (0.028-0.052 in every cell) and has nearly the bootstrap's power (0.82 vs 0.53 for
  McNemar at delta 0.075). McNemar ignores clustering and the fractional means.
- **Consequence:** minimum detectable difference about 0.07 instead of about 0.10;
  removes the "ties at 0.5" issue (with 3 reps there are none, but with 2 there are).
  Spec 008 §4 names "exact McNemar on AC@1": wording to adjust in the preregistration
  (McNemar stays, as secondary).
- **Change if accepted:** `agent_v2/stats/methods.py` new `cluster_signflip(diff,
  clusters, flips, seed)` (exact enumeration is impossible with 60 clusters: Monte Carlo
  with, e.g., 100 000 flips and a fixed seed); `compare.py` uses its p for the
  confirmatory and secondary Holm families; JSON schema bump `rce050-stats/2`;
  preregistration §6.2.

### OPEN-13: bootstrap scheme and CI method

- **Question:** strata and interval method of the cluster bootstrap.
- **Options:** (a) clusters within (system, fault) strata, percentile (current);
  (b) clusters within system strata, percentile; (c) (a) with BCa; (d) unstratified.
- **Recommendation:** (b). Reason: with (system, fault) strata each stratum has only 5
  clusters, and resampling 5 clusters with replacement shrinks the variance by about
  4/5; the simulation shows two-sided type I 0.065-0.103 for (a) and 0.049-0.074 for
  (b). Stratifying by system keeps the OB/TT mix fixed (60/90), which is the design
  fact that matters for the pooled endpoint. BCa with 5 clusters per stratum is not
  better behaved and costs a jackknife.
- **Consequence:** CIs about 10 % wider than now; power at delta 0.075 0.86 vs 0.89.
  Deviates from the literal spec text ("stratified by (system, fault)"): record in the
  preregistration as a refinement before the tag, with this simulation as the reason.
- **Change if accepted:** `compare.py` `_boot` strata = `(dataset, system)`; parameters
  block and README; tests in `tests/v2/test_stats.py` updated.

### OPEN-7: alpha and seeds

- **Question:** alpha for tests and TOST; seed values.
- **Options:** alpha 0.05 (two-sided tests, TOST with 90 % CI) or 0.025 one-sided; seeds
  any fixed integers.
- **Recommendation:** alpha 0.05 family-wise (Holm) for the confirmatory family; TOST at
  alpha 0.05 (90 % interval); CI95 for estimates. Seeds: bootstrap 20261216 (already the
  default in `compare.py`), sign-flip 20261216 as well, run order 20261218, non-
  determinism subset not needed if OPEN-10 option (a) is taken. Write them literally in
  the preregistration.
- **Consequence:** none on cost; seeds frozen = deviation if changed later.
- **Change if accepted:** preregistration §6.5/§10; `compare.py` defaults already match
  (alpha 0.05, seed 20261216); add `--signflip-seed` if OPEN-12 (d).

### OPEN-3: H1 one-sided, two-sided or non-inferiority

- **Question:** direction of the H1 test.
- **Options:** (a) one-sided superiority A2 > A4 at 0.05 (Holm over two models);
  (b) two-sided at 0.05, claim only if the estimate is positive; (c) non-inferiority
  with a margin.
- **Recommendation:** (b). Reason: dev shows A2-A4 within noise and, in tune-5, A4
  slightly ahead (-0.067); a one-sided test cannot report "A4 better", which is a
  plausible outcome and a result the thesis must be able to state. Two-sided at 0.05
  costs about the same power as one-sided at 0.025. (c) needs a margin the author can
  defend, and the hypothesis is superiority-flavoured ("advantage").
- **Consequence:** power as in the table above (two-sided); a negative significant
  result is reportable.
- **Change if accepted:** `compare.py --alternative two-sided` (current default); remove
  the "greater" option or keep it unused; preregistration §2 table "one-sided [OPEN-3]"
  -> "two-sided".

### OPEN-15: TOST margins (primary, AC@3/Avg@5, perturbation)

- **Question:** margins for every equivalence claim.
- **Options:** +-0.05, +-0.10, +-0.15 AC@1; same or separate for AC@3/Avg@5.
- **Recommendation:** primary AC@1 +-0.10 (reachable: 0.83-0.99 with 3 reps); +-0.05
  dropped (0.05-0.43). Perturbation: +-0.10 only if the perturbed runs have 3 reps
  (0.71-0.86); with 1 rep, +-0.15 (0.62-0.71) or no equivalence claim. AC@3 and Avg@5:
  same +-0.10, reported without equivalence wording unless the interval is inside.
- **Consequence:** a +-0.10 margin means "differences under 10 points are not
  excluded", which must be said in the text (on 30 dev cases 0.1 is also the
  run-to-run noise threshold). Perturbation with 3 reps costs 2 x 60 x 2 arms x 2 models
  = 480 more runs.
- **Change if accepted:** `compare.py --tost-margin 0.10` in the frozen command
  (TOST now only on AC@1: extend to AC@3/Avg@5 if wanted); preregistration §6.3.

### OPEN-2 / OPEN-4: Holm on sensitivity blocks; secondary family composition

- **Question:** are Holm and TOST applied to the sensitivity analyses
  (`quality_flag = ok`, errors-dropped view)? Which p-values form the secondary family?
- **Options:** (a) sensitivity descriptive: estimates and CIs only, raw p shown
  (current); (b) Holm re-applied on each sensitivity block.
- **Recommendation:** (a) for OPEN-2. For OPEN-4: secondary family = one two-sided test
  per (contrast, model) on AC@1, pooled OB+TT where the arm runs on both: H7 A2-A1 and
  A4-A3; H6 A2-A7 (OB); H4-size (A2-A4 on TT) - (A2-A4 on OB) and H4-traces
  (A9t-A2 - A9t-A4) - (A2 - A4); H2 and H3 as the (A2-A4) difference between tagged and
  untagged cases; H5 deferred to OPEN-16. Interaction contrasts tested by the same
  sign-flip on per-cluster differences.
- **Consequence:** about 7 tests x 2 models = 14 in the secondary family: little power
  for interactions (the H2-H4 contrasts use subsets), which matches their exploratory
  status. Current `compare.py` puts "every non-primary pair present in the file" in the
  family, so the family depends on which runs are passed: freeze the list instead.
- **Change if accepted:** `compare.py` gets a fixed `SECONDARY_FAMILY` list and
  interaction contrasts (difference of differences over case subsets); preregistration
  §6.5 and §6.8.

### OPEN-16: cross-model logistic regression or GEE

- **Question:** model for the arm x model interaction (H5), and how fractional hits enter.
- **Options:** (a) GEE binomial, exchangeable working correlation, cluster = (system,
  service, fault), one row per repetition; (b) logistic with cluster-robust SE, one row
  per repetition; (c) drop the model, report per-model differences and the
  difference-of-differences with the cluster sign-flip test.
- **Recommendation:** (c) for the test, (a) as descriptive. Reason: with 2 factorial
  models, H5 is one contrast, (A2-A4 | gpt-oss) - (A2-A4 | Sonnet), which the paired
  sign-flip handles without a parametric model; GEE with 60 clusters is fine for
  estimates but its sandwich SE is optimistic at this size. Repetitions enter GEE as
  separate rows (no fractional outcome needed). H5 as written names Qwen and Mistral,
  which are not in the factorial: restrict H5 to the models actually run.
- **Consequence:** no new dependency for the test; GEE needs `statsmodels` (check
  `pyproject.toml`) only if kept as descriptive.
- **Change if accepted:** `compare.py` interaction block; preregistration §6.4 and the
  H5 row of §2.

### OPEN-14: multiplicity of secondary metrics

- **Recommendation:** exploratory and uncorrected, labelled as such; only the secondary
  hypothesis family (OPEN-4) gets Holm. **Change:** preregistration §5.2 one sentence.

### OPEN-5: metric per hypothesis

- **Recommendation:** AC@1 difference for H2-H5 and H7; H6 "wrong top-1" = 1 - AC@1 on
  all cases (errors-as-miss view, consistent with the primary view) plus the L3
  false-rejection rate as a descriptive rate. H6 and A7 on OB only; H2/H3 on OB and TT;
  H7 on OB and TT. **Change:** preregistration §5.1 and §2 table.

## 3. Design and runs

### OPEN-10: repetitions subset and non-determinism cases

- **Question:** which arms run 3 reps; which 20 cases (and seed) for the
  non-determinism analysis.
- **Options:** (a) 3 reps for the full 2x2 factorial A1-A4 (both models), non-
  determinism measured on all their test cases, the "20 cases" subset dropped; (b) 3 reps
  only for A2/A4/B2, A1/A3/A5-A7/A9t at 1 rep, secondary contrasts against A2 use A2
  rep 1; (c) as (b) plus a 20-case x 3 subset for one single-agent arm, chosen by seeded
  stratified draw (10 OB + 10 TT, one per (service, fault) cell where possible).
- **Recommendation:** (a) if the budget allows, otherwise (b). Reason: (a) gives every
  H1/H7 pair equal reps (no code change), and non-determinism is then measured on 150
  cases instead of 20, which removes the selection question. (b) is cheaper but needs
  `compare.py` to pair "first repetition" explicitly and loses power on H7.
- **Consequence (runs on 150 test cases, 2 models):** factorial 1 200 runs at 1 rep;
  (a) adds 2 400 (3 600 total for A1-A4), (b) adds 1 200 (A2, A4) + 600 (B2 x 2 models
  if run twice more). Using dev token means (A1 46k, A2 46k, A3 89k, A4 53k per case,
  gpt-oss, OB; `rce011_log.md`), (a) adds about 40 M tokens per model over (b) (2 extra reps x
  150 cases x (46k + 89k) for A1 and A3); TT cases are larger (42 candidates), so these are lower bounds.
- **Change if accepted:** (a) none in code; (b) `compare.py` option
  `--first-rep-only-for <arm>` or an explicit pairing rule; (c) a seeded selector in
  `agent_v2/data/` and a committed list `experiments/v2/nondeterminism_cases.csv`.
  Preregistration §5.1, §6.6; plan §6 run counts.

### OPEN-11: run-order seed

- **Finding:** `agent_v2/runner.py` runs cases in registry order; no order
  randomisation exists (plan §3 requires it).
- **Recommendation:** implement a seeded shuffle of the case list per (arm, model, rep)
  with the seed recorded in `run.json`; seed 20261218 + a stable hash of (arm, model,
  rep). **Change:** `runner.py` (outside this sheet's area), preregistration §4.3/§10.

### OPEN-19 (remaining part): retry of provider/endpoint errors

- **Finding:** the runner records provider errors and never retries
  (`runner.py` line 234).
- **Options:** (a) no retry: error = miss (current); (b) up to N re-runs of the whole
  case after an infrastructure error (HTTP 5xx, timeout, connection), never after a
  model output; the attempt count is recorded.
- **Recommendation:** (b) with N = 2, re-runs only of cases whose record is `error` with
  an infrastructure cause, done before analysis and logged. Reason: the vLLM endpoint is
  ephemeral; counting its outages as misses measures the tunnel, not the arm.
- **Change if accepted:** runner `--retry-errors 2` (resume already skips done cases);
  error classification field in the record; preregistration §6.7.

### OPEN-18: abstain in healthy controls

- **Recommendation:** count only `status = incident` with a non-empty ranking as a false
  positive; report `abstain` and `format_failure` as separate rates. Reason: abstaining on
  a healthy window is the desired behaviour. **Change:** scorer of the healthy-control
  rate; preregistration §5.2.

### OPEN-20: E2 gate (RCE-027)

- **Recommendation:** "above chance" = lower bound of the 95 % cluster-bootstrap CI of
  A2 AC@1 on OB test above B0 (0.10 over 10 candidates); "compared with BARO" = paired
  difference reported, no pass/fail. If the gate fails: continue to E3 and report (the
  experiment is about the A2-A4 contrast, not about A2 alone); no tuning on test.
  **Change:** preregistration §6.9.

### OPEN-21: stopping rules not in the specs

- **Recommendation:** endpoint lost mid-stage: pause up to 14 days, then drop that model
  from the stage and report the completed model; a model deprecated before its stage:
  substitute only with a re-run of the admission gate, logged as a deviation; partial
  completion: no analysis of an incomplete (arm, model) cell (pairing requires equal
  case sets). **Change:** preregistration §8.

### OPEN-22: deviation log location

- **Recommendation:** `experiments/v2/deviations.md` (versioned next to the results,
  referenced from §9), so the tag freezes the preregistration and the log can grow
  without editing the tagged file. **Change:** new file at the first deviation;
  preregistration §9 path.

### OPEN-6: H2/H3 tags

- **State:** 270 rows `pending` in `experiments/v2/cases.csv`. Needs the OB reference
  (done) and the TT reference (RCE-009 human audit pending).
- **Recommendation:** compute and commit OB and TT tags before the tag; on SS declare
  H2/H3 not tested (SS LLM arms are exploratory). If the TT audit is not finished, H2/H3
  on TT become post-tag and are reported as exploratory, stated now.
- **Change:** tag computation in `agent_v2/data/registry.py` from the reference
  topology; preregistration §2 and §3.

### OPEN-8 and OPEN-9: frozen configuration and model list

- **State:** gpt-oss-120b chosen (2026-12-15); Sonnet admission gate not run (billed,
  pending budget); `max_llm_calls` 30 (2026-12-16), `tol` 15 s trace / 30 s fallback,
  windows 600/600, strict `G_obs`. Prompts and `arms.yaml` hashes in the latest run
  records (`tune-5`: arms_yaml `0507d67e2f45...`, prompts `6b5ab6d204cf...`).
- **Recommendation:** paste these values with sha256 at tag time, after the Sonnet
  gate; Gemini out. The A9t-A4 rule (KG-derived declared topology in L3, author
  2026-12-16, RCE-041) is still to be written into §4.1. The tag cannot precede the
  Sonnet gate, because H1 is tested per factorial model.

### OPEN-25: B1 membership per system

- **Recommendation:** OB: BARO, mmBARO, CIRCA, mmCIRCA, RCD (3-run mean), TraceRCA,
  MicroRank (reported with its truncation note); TT: the same minus CIRCA (published
  figures only, not paired); PDiagnose out unless run before the tag. Only test cases
  enter paired comparisons. **Change:** preregistration §4.1 B1 row.

### OPEN-23: constitution amendment

- **State:** PR #14 (`v2/rds-001-constitution`, `c3d5db8`) is open against `main`, not
  merged into `dev-v2`; `specs/constitution.md` on `dev-v2` still has the v1 invariants.
- **Recommendation:** re-base the amendment on `dev-v2` as a new PR and update its §7
  bullet to "3 repetitions per case for the main arms (decision 2026-12-16), averaged
  per case; unit = injection case; cluster resampling", so the amendment and the
  preregistration agree. Merge before the tag.
- **Change:** `specs/constitution.md` only (outside this sheet's area).

## 4. Summary for the author

| Point | Recommendation |
|---|---|
| OPEN-12 | Cluster sign-flip test on per-case means as confirmatory; McNemar on majority reported |
| OPEN-13 | Stratify the bootstrap by system only, percentile CI |
| OPEN-7 | alpha 0.05 (Holm), TOST 90 % CI, seeds written literally (20261216 bootstrap/sign-flip, 20261218 run order) |
| OPEN-3 | Two-sided |
| OPEN-15 | +-0.10 AC@1 primary; perturbation +-0.10 only with 3 reps, else +-0.15 or no claim |
| OPEN-2 | Sensitivity analyses descriptive |
| OPEN-4 | Fixed secondary list, one test per (contrast, model) |
| OPEN-16 | H5 as difference-of-differences sign-flip; GEE descriptive |
| OPEN-14 | Secondary metrics uncorrected, labelled exploratory |
| OPEN-5 | AC@1 differences; H6 = 1 - AC@1 on all cases |
| OPEN-10 | 3 reps for all of A1-A4 (drop the 20-case subset); else pair on rep 1 |
| OPEN-11 | Implement seeded run order (absent in runner) |
| OPEN-19 | Up to 2 re-runs for infrastructure errors only |
| OPEN-18 | Abstain is not a false positive |
| OPEN-20 | CI lower bound above chance; failure does not stop E3 |
| OPEN-21 | Pause 14 days then drop the model; no partial cells |
| OPEN-22 | `experiments/v2/deviations.md` |
| OPEN-6 | Commit OB/TT tags before the tag; SS not tested |
| OPEN-8/9 | Paste config hashes after the Sonnet gate; Gemini out |
| OPEN-25 | B1 list per system as above |
| OPEN-23 | New PR on dev-v2 with §7 updated to 3 reps |
