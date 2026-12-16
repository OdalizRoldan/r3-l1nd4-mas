<!-- Produced by agent_v2.stats.compare (RCE-050). Do not edit by hand. -->

# Statistics summary: dev_tune4_a2_vs_a1.json

**Status:** development: dev split (RE2-OB rep 1), tuning runs; NOT evaluation results.

Commit `0c69523`; schema `rce050-stats/1`; registry sha256 `f99da3b3d146`. Bootstrap: 10000 resamples, seed 20261216, percentile CI95, clusters dataset/system/service/fault, strata dataset/system/fault. Unit = case (repetitions averaged first); model is a factor.

Runs:

- `experiments/v2/runs/tune-4-A1-gptoss` (A1, gpt-oss-120b, 30 records, cases.jsonl sha256 `da5f4077711a`)
- `experiments/v2/runs/tune-4-A2-gptoss` (A2, gpt-oss-120b, 30 records, cases.jsonl sha256 `5d06ccb78244`)

## Arms (primary view: failures = miss; all cases; pooled)

| Arm | Model | n | reps | AC@1 [CI] | AC@3 [CI] | Avg@5 [CI] |
|---|---|---|---|---|---|---|
| A1 | gpt-oss-120b | 30 | 1 | 0.467 [0.300, 0.633] | 0.767 [0.633, 0.900] | 0.727 [0.613, 0.833] |
| A2 | gpt-oss-120b | 30 | 1 | 0.600 [0.433, 0.767] | 0.767 [0.633, 0.900] | 0.740 [0.613, 0.860] |

## Paired differences (first - second; primary view; all cases; pooled)

| Pair | Model | Role | n | dAC@1 [CI] | dAC@3 [CI] | dAvg@5 [CI] | McNemar b/c | p (two-sided) | noise |
|---|---|---|---|---|---|---|---|---|---|
| A2 - A1 | gpt-oss-120b | secondary | 30 | 0.133 [-0.067, 0.367] | 0.000 [-0.167, 0.167] | 0.013 [-0.133, 0.160] | 8/4 | 0.3877 | - |

Sensitivity (same pairs, dAC@1 [CI]):

- A2 - A1 (gpt-oss-120b): primary/all n=30: 0.133 [-0.067, 0.367]; primary/quality_ok n=30: 0.133 [-0.067, 0.367]; answered/all n=27: 0.185 [-0.037, 0.407]; answered/quality_ok n=27: 0.185 [-0.037, 0.407]

## Multiplicity (Holm; view=primary, subset=all, scope=pooled, metric=AC@1, test=exact McNemar)

Development split: the family structure is shown for checking the pipeline only; no p-value here supports a confirmatory or secondary claim.

- confirmatory: no test in this file
- secondary (two-sided): A2-A1|gpt-oss-120b p=0.3877, Holm p=0.3877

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
