<!-- Produced by agent_v2.stats.compare (RCE-050). Do not edit by hand. -->

# Statistics summary: dev_tune5_a2_vs_a4.json

**Status:** development: dev split (RE2-OB rep 1), tuning runs; NOT evaluation results.

Commit `0c69523`; schema `rce050-stats/1`; registry sha256 `f99da3b3d146`. Bootstrap: 10000 resamples, seed 20261216, percentile CI95, clusters dataset/system/service/fault, strata dataset/system/fault. Unit = case (repetitions averaged first); model is a factor.

Runs:

- `experiments/v2/runs/tune-5-A2-gptoss` (A2, gpt-oss-120b, 30 records, cases.jsonl sha256 `feafd482d129`)
- `experiments/v2/runs/tune-5-A4-gptoss` (A4, gpt-oss-120b, 30 records, cases.jsonl sha256 `b929ad312e54`)

## Arms (primary view: failures = miss; all cases; pooled)

| Arm | Model | n | reps | AC@1 [CI] | AC@3 [CI] | Avg@5 [CI] |
|---|---|---|---|---|---|---|
| A2 | gpt-oss-120b | 30 | 1 | 0.567 [0.400, 0.733] | 0.833 [0.700, 0.933] | 0.787 [0.680, 0.887] |
| A4 | gpt-oss-120b | 30 | 1 | 0.633 [0.467, 0.767] | 0.800 [0.667, 0.900] | 0.767 [0.647, 0.880] |

## Paired differences (first - second; primary view; all cases; pooled)

| Pair | Model | Role | n | dAC@1 [CI] | dAC@3 [CI] | dAvg@5 [CI] | McNemar b/c | p (two-sided) | noise |
|---|---|---|---|---|---|---|---|---|---|
| A2 - A4 | gpt-oss-120b | primary | 30 | -0.067 [-0.200, 0.067] | 0.033 [-0.100, 0.167] | 0.020 [-0.067, 0.113] | 2/4 | 0.6875 | within run noise |

Sensitivity (same pairs, dAC@1 [CI]):

- A2 - A4 (gpt-oss-120b): primary/all n=30: -0.067 [-0.200, 0.067]; primary/quality_ok n=30: -0.067 [-0.200, 0.067]; answered/all n=28: -0.107 [-0.214, 0.000]; answered/quality_ok n=28: -0.107 [-0.214, 0.000]

## Multiplicity (Holm; view=primary, subset=all, scope=pooled, metric=AC@1, test=exact McNemar)

Development split: the family structure is shown for checking the pipeline only; no p-value here supports a confirmatory or secondary claim.

- confirmatory (two-sided): A2-A4|gpt-oss-120b p=0.6875, Holm p=0.6875
- secondary: no test in this file

## Non-determinism (rank-1 agreement across repetitions)

- No arm has two or more repetitions per case.

## Open points (author)

- OPEN-12: McNemar on averaged repetitions: rank-1 hit binarized by strict majority (mean > 0.5; ties counted as miss and reported); McNemar ignores the (system, service, fault) clustering.
- OPEN-13: bootstrap scheme: clusters resampled with replacement inside (dataset, system, fault) strata, percentile intervals.
- OPEN-15: TOST margin not pre-registered; TOST is computed only when --tost-margin is given, on the AC@1 difference.
- OPEN-16: cross-model logistic regression / GEE (hit ~ arm * model + system + fault) is not implemented here.
- OPEN-2/OPEN-4: Holm is applied to the main block only; secondary family = every non-primary pair present in this file.
- OPEN-3: H1 direction: --alternative selects the p-value of the primary pair (default two-sided); one-sided superiority or non-inferiority not decided.
- OPEN-7: alpha and seeds are not fixed in the preregistration; the values used are parameters recorded in 'parameters'.
