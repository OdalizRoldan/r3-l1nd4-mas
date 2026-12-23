<!-- Produced by agent_v2.stats.compare (RCE-050). Do not edit by hand. -->

# Statistics summary: dev_tune4_4b_a2_vs_a1_2reps.json

**Status:** development: dev split (RE2-OB rep 1), tuning runs; NOT evaluation results.

Commit `b172b4d`; schema `rce050-stats/1`; registry sha256 `6ffb812a18ce`. Bootstrap: 10000 resamples, seed 20261216, percentile CI95, clusters dataset/system/service/fault, strata dataset/system/fault. Unit = case (repetitions averaged first); model is a factor.

Runs:

- `experiments/v2/runs/tune-4-A1-gptoss` (A1, gpt-oss-120b, 30 records, cases.jsonl sha256 `da5f4077711a`)
- `experiments/v2/runs/tune-4-A2-gptoss` (A2, gpt-oss-120b, 30 records, cases.jsonl sha256 `5d06ccb78244`)
- `experiments/v2/runs/tune-4b-A1-gptoss` (A1, gpt-oss-120b, 30 records, cases.jsonl sha256 `d010d9439569`)
- `experiments/v2/runs/tune-4b-A2-gptoss` (A2, gpt-oss-120b, 30 records, cases.jsonl sha256 `8b1c93a1624a`)

## Arms (primary view: failures = miss; all cases; pooled)

| Arm | Model | n | reps | AC@1 [CI] | AC@3 [CI] | Avg@5 [CI] |
|---|---|---|---|---|---|---|
| A1 | gpt-oss-120b | 30 | 2 | 0.433 [0.283, 0.600] | 0.750 [0.633, 0.867] | 0.693 [0.583, 0.800] |
| A2 | gpt-oss-120b | 30 | 2 | 0.533 [0.383, 0.667] | 0.783 [0.667, 0.900] | 0.730 [0.623, 0.833] |

## Paired differences (first - second; primary view; all cases; pooled)

| Pair | Model | Role | n | dAC@1 [CI] | dAC@3 [CI] | dAvg@5 [CI] | McNemar b/c | p (two-sided) | noise |
|---|---|---|---|---|---|---|---|---|---|
| A2 - A1 | gpt-oss-120b | secondary | 30 | 0.100 [-0.033, 0.250] | 0.033 [-0.067, 0.133] | 0.037 [-0.057, 0.133] | 4/3 | 1.0000 | - |

Sensitivity (same pairs, dAC@1 [CI]):

- A2 - A1 (gpt-oss-120b): primary/all n=30: 0.100 [-0.033, 0.250]; primary/quality_ok n=30: 0.100 [-0.033, 0.250]; answered/all n=30: 0.100 [-0.033, 0.250]; answered/quality_ok n=30: 0.100 [-0.033, 0.250]

## Multiplicity (Holm; view=primary, subset=all, scope=pooled, metric=AC@1, test=exact McNemar)

Development split: the family structure is shown for checking the pipeline only; no p-value here supports a confirmatory or secondary claim.

- confirmatory: no test in this file
- secondary (two-sided): A2-A1|gpt-oss-120b p=1.0000, Holm p=1.0000

## Non-determinism (rank-1 agreement across repetitions)

- A1 (gpt-oss-120b): all 2 agree in 21/30 cases; mean pairwise agreement 0.700; modal share {'2/2': 21, '1/2': 9}
- A2 (gpt-oss-120b): all 2 agree in 17/30 cases; mean pairwise agreement 0.567; modal share {'2/2': 17, '1/2': 13}

## Open points (author)

- OPEN-12: McNemar on averaged repetitions: rank-1 hit binarized by strict majority (mean > 0.5; ties counted as miss and reported); McNemar ignores the (system, service, fault) clustering.
- OPEN-13: bootstrap scheme: clusters resampled with replacement inside (dataset, system, fault) strata, percentile intervals.
- OPEN-15: TOST margin not pre-registered; TOST is computed only when --tost-margin is given, on the AC@1 difference.
- OPEN-16: cross-model logistic regression / GEE (hit ~ arm * model + system + fault) is not implemented here.
- OPEN-2/OPEN-4: Holm is applied to the main block only; secondary family = every non-primary pair present in this file.
- OPEN-3: H1 direction: --alternative selects the p-value of the primary pair (default two-sided); one-sided superiority or non-inferiority not decided.
- OPEN-7: alpha and seeds are not fixed in the preregistration; the values used are parameters recorded in 'parameters'.
