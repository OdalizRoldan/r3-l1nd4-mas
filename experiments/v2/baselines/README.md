# RCAEval classical baselines (spec 008, RCE-006)

Results of the non-LLM RCA methods shipped with RCAEval 1.12.3, run on the same RE2 cases
as the v2 arms and scored by the project scorer (`agent_v2/scoring/rcaeval_metrics.py`).
One JSON per method and dataset: `<dataset>/<method>.json`, holding provenance (RCAEval
revision, virtualenv, command, date, wall time), the overall and per-fault AC@1..5 / Avg@5,
the per-case service ranking keyed by opaque case id (`experiments/v2/cases.csv`), and the
cross-check against the per-fault Avg@5 that RCAEval itself prints.

Reproduce with `agent_v2/baselines/rcaeval_classical.py` (setup in its docstring).

## Scoring

Service-level, as RCAEval does: each ranked candidate `<service>_<indicator>` is folded to
`<service>` (with the `-db` suffix removed), duplicates keep the first occurrence, and a case
hits at k when the injected service is among the first k. AC@k is the share of cases hit at
k; Avg@5 is the mean of AC@1..5. The unit of analysis is the case (90 per system: 5
services x 6 faults x 3 reps for RE2).

For the metric methods, the per-fault Avg@5 of our scorer is compared with RCAEval's printed
output (`cross_check_vs_rcaeval_output`); a mismatch makes the script exit with code 2. All
metric runs so far match, which validates the scorer used for every other arm.

## RE2-OB (Online Boutique), n = 90

| Method | AC@1 | AC@3 | Avg@5 | GALA+ Table 1 (AC@1 / AC@3) | Cross-check |
|---|---|---|---|---|---|
| BARO | 0.1444 | 0.8778 | 0.7422 | 0.1444 / 0.8778 | OK |
| CIRCA | 0.6000 | 0.8778 | 0.8200 | 0.6667 / 0.9000 | OK |
| mmBARO (multi-source) | 0.1667 | 0.8778 | 0.7556 | - | OK |
| mmCIRCA (multi-source) | 0.5111 | 0.7889 | 0.7556 | - | OK |
| TraceRCA | 0.1000 | 0.6556 | 0.6200 | 0.1319 / 0.6154 | n/a (adapter) |
| MicroRank | 0.0000 | 0.3778 | 0.3311 | not reported | n/a (adapter) |
| RCD | 0.6778 | 0.7889 | 0.7733 | 0.6444 / 0.7222 | OK |
| B0 chance (mean N = 12.02) | 0.0832 | 0.2497 | 0.2497 | - | n/a (exact) |

## RE2-TT (Train Ticket), n = 90

References: RCAEval paper, Table 6 (RE2-TT, AC@1 / AC@3 / Avg@5, two decimals) and GALA+
Table 1 (Train Ticket, AC@1 / AC@3).

| Method | AC@1 | AC@3 | Avg@5 | RCAEval Table 6 | GALA+ Table 1 | Cross-check |
|---|---|---|---|---|---|---|
| BARO | 0.6667 | 0.8222 | 0.8000 | 0.67 / 0.82 / 0.80 | 0.6667 / 0.8222 | OK |
| CIRCA | not reproduced (see note) | | | 0.32 / 0.47 / 0.46 | 0.5333 / 0.7111 | - |
| mmCIRCA (n = 83, timed-out cases dropped) | 0.1687 | 0.3614 | 0.3325 | 0.06 / 0.11 / 0.13 | - | OK |
| mmCIRCA (n = 90, timed out = miss) | 0.1556 | 0.3333 | 0.3067 | - | - | |
| RCD, repetition 1 (n = 90) | 0.1333 | 0.2111 | 0.2022 | 0.10 / 0.64 / 0.54 | - | OK |
| RCD, 3 runs, failed = miss: mean [min, max] | 0.1148 [0.1000, 0.1333] | 0.1815 [0.1556, 0.2111] | 0.1815 [0.1600, 0.2022] | 0.10 / 0.64 / 0.54 | - | OK (each run) |
| TraceRCA (n = 73, failed cases dropped) | 0.6849 | 0.7808 | 0.7781 | 0.66 / 0.79 / 0.77 | 0.6444 / 0.7556 | n/a (adapter) |
| TraceRCA (n = 90, failed = miss) | 0.5556 | 0.6333 | 0.6311 | - | - | n/a (adapter) |
| MicroRank (n = 73, failed cases dropped) | 0.1507 | 0.3699 | 0.3014 | 0.16 / 0.37 / 0.31 | - | n/a (adapter) |
| MicroRank (n = 90, failed = miss) | 0.1222 | 0.3000 | 0.2444 | - | - | n/a (adapter) |
| mmBARO (n = 89, failed case dropped) | 0.6966 | 0.8202 | 0.8067 | 0.69 / 0.82 / 0.81 | - | OK |
| mmBARO (n = 90, failed = miss) | 0.6889 | 0.8111 | 0.7978 | - | - | |
| B0 chance (mean N = 68.06) | 0.0147 | 0.0441 | 0.0441 | - | - | n/a (exact) |

Per-case time limit on RE2-TT. mmCIRCA, RCD and CIRCA run under a 60-minute limit per case
(`--case-timeout-min 60`, recorded as `case_timeout_min` in the provenance): a case that
exceeds it is stopped and recorded as `{"error": "Timeout: ...", "timeout_minutes": 60}`, and
the run continues (`rcaeval_main_resume.py`). Such cases are reported like any other failed
case: dropped in `overall` and counted as misses in `overall_errors_as_miss`, and the number
of timeouts is given per method below the table. The limit is wall-clock time, so the machine
must not sleep during a run. mmCIRCA timed out on 7 of the 90 cases, all of them
`ts-train-service` or `ts-travel-service` cases; RCD had no timeouts in repetition 1 and 2 and 3
timeouts in repetitions 2 and 3 (see the RCD variance section). The RCAEval paper does
not state a limit, so its figures may include cases that ran longer.

RE2-TT deviations from RCAEval Table 6, still to be explained before the figures are used in
the thesis. mmCIRCA scores about three times the published values (Avg@5 0.33 vs 0.13). In
39 of its 83 scored cases the top-5 is the first five services in alphabetical order
(`ts-admin-*`). That is not a ranking but a silent failure: `mmcirca` in
`RCAEval/e2e/circa.py` wraps `pc_default` in `try/except Exception` and, when it raises,
returns the input columns in their original order as `ranks`. Re-running the
preprocessing of one such case (`ts-auth-service` cpu rep 1) reproduced the failure:
causal-learn's Fisher-z test raises `ValueError: Data correlation matrix is singular`
after about 9 minutes. None of the 39 fallback cases has a hit in the top 5; on the 44
cases where PC succeeded mmCIRCA reaches AC@1 0.3182, AC@3 0.6818, Avg@5 0.6273. The table
keeps the fallback cases as scored (they are what RCAEval's own evaluation counts); why the
paper's figures are lower is still open (probe script kept outside the repo). RCD matches at AC@1 (0.13 vs 0.10) but is far below at AC@3
(0.21 vs 0.64). Three runs (RCD variance section) put AC@3 between 0.16 and 0.21, so the
gap to 0.64 is not run-to-run variance.

CIRCA on RE2-TT was not reproduced; the thesis uses the published figures. It was started
twice and took about 55 minutes per case on this machine (7 of 90 cases in 6.5 h, 2 of them
over the 60-minute limit), i.e. more than three days for the dataset, and both runs were
stopped by memory pressure. CIRCA builds its graph with the same PC / Fisher-z step that
fails silently on 39 of the 83 mmCIRCA cases. It can be run later on a larger machine with
the cases split across processes (about 10 h on 16 vCPU).

mmBARO fails on one case, `ts-train-service` socket rep 1: `RobustScaler` gets an empty
array (`ValueError: Found array with 0 sample(s)`) from that case's log window. RCAEval
1.12.3 `main.py` re-raises a method's exception, which aborts the whole run; the resume
wrapper records the case as `{"error": ...}` and continues (see `rcaeval_main_resume.py`).
RCAEval's printed evaluation skips that file, so the cross-check (n = 89) still holds.

MicroRank fails on the same 17 cases as TraceRCA, with the same `KeyError` on operations
that appear only after the injection. It ranks `ts-auth-service` first in 51 of the 73
scored cases and `ts-station-service` in 21. Its AC@1 at n = 73 (0.151) is about ten times
the chance floor (0.0147), unlike on RE2-OB, where it never ranks the culprit first.

## RE2-SS (Sock Shop), n = 90

No traces in RE2-SS, so only metric (and log-based multi-source) methods apply. Neither
GALA+ nor the RCAEval paper reports RE2-SS.

| Method | AC@1 | AC@3 | Avg@5 | Cross-check |
|---|---|---|---|---|
| BARO | 0.0667 | 0.9556 | 0.7644 | OK |
| mmBARO | 0.0667 | 0.9556 | 0.7622 | OK |
| CIRCA | 0.7889 | 0.9444 | 0.9222 | OK |
| mmCIRCA | 0.6111 | 0.8778 | 0.8311 | OK |
| RCD (unseeded, single run) | 0.5000 | 0.6889 | 0.6689 | OK |
| B0 chance (mean N = 11.02) | 0.0907 | 0.2722 | 0.2722 | n/a (exact) |

## B0 chance (RCE-007)

B0 is the expected score of a uniformly random service ranking, computed exactly (no
sampling) by `agent_v2/baselines/chance.py` into `<dataset>/b0_chance.json`. It uses the
rule of RCAEval 1.12.3 `Evaluator.chance_accuracy` (the floor behind `main.py
--report-chance`): a case with N candidate services and the answer among them has expected
hit@k = min(k, N) / N, a case whose answer is not a candidate counts 0, and AC@k / Avg@5 are
the means over cases, as for every other method. The candidate set of a case is every
service in its `simple_metrics.csv` header, folded like the scorer (`to_service`: text
before the first `_`, `-db` removed; `time` and the `_latency-50` columns RCAEval drops are
ignored). This is what the metric methods rank, so B0 is the floor for the B1 rows above.
The injected service is a candidate in all 270 cases. Since N barely varies, B0 is the same
for every fault (per-fault values in the JSON).

- N includes a few non-service columns that some headers carry and RCAEval also counts
  (`istio-init`, `PassthroughCluster`, `InboundPassthroughClusterIpv4`, `frontend-check` in
  RE2-OB; `istio-init` in some RE2-SS and RE2-TT cases), and on RE2-TT the `-mongo` / `-mysql` datastores, which
  the `-db` rule does not fold. That is why N is 12 (OB), 11 (SS) and 68 (TT) rather than
  the number of application services.
- Secondary figures, stored under `secondary` in each JSON:
  - `rcaeval_window`: N as RCAEval's own `--report-chance` counts it, after its 20-minute
    window and dropping columns constant in it. Avg@5 = 0.2505 (OB), 0.2727 (SS), 0.0441
    (TT), within 0.001 of the header-based figure.
  - `trace_services`: candidates restricted to the services in `traces.csv`
    (`serviceName`), i.e. what TraceRCA and MicroRank can rank. RE2-OB: N = 7 in every
    case, AC@1 0.1429 / AC@3 0.4286 / Avg@5 0.4286. RE2-TT: N = 20-27 (mean 26.08),
    AC@1 0.0387 / AC@3 0.1162 / Avg@5 0.1162. The injected service appears in the traces
    of every case. RE2-SS has no traces.
- The JSON keeps the shape of the B1 results (`overall`, `overall_errors_as_miss` equal to
  it, `by_fault`, empty `errors`, `per_case` with `case_id`, `fault`, `n_candidates` and
  the expected `hits`), so it pairs with any arm by case id.

## A8 and A8b, no LLM (RCE-007, E0b)

A8 is the L0 pre-ranking of each case's cache (`prerank`); A8b is the same ranking without
the services L3 rejects (`agent_v2.validation.consistency.a8b_ranking`). Both were measured
on the 30 RE2-OB dev cases before (`experiments/v2/l0_dev/l3_a8b.md`); here they run on all
270 RE2 cases with the frozen L3 configuration of `config/v2/arms.yaml`, by
`agent_v2/baselines/a8_all.py` into `<dataset>/{a8,a8b}.json` (same layout as the other
methods, plus `by_split`, the per-case L3 mode and the verdict on the true service) and
`a8_summary.json` (the table below, with B0 and BARO re-scored on the same splits).

- Cache: variant `main` (600/600 s), params sha256 `3a7e246078be...`, built for RCE-004b;
  every file checked against `experiments/v2/l0_cache/re2_main_manifest.json` (PR #57,
  `manifest_sha256` in the provenance) before use. No LLM, no tokens, no Memgraph (L3 reads
  `G_obs` and onsets from the cache; the declared topology would come from the versioned KG
  export). Wall time about 3 s.
- L3 mode, chosen per case from the cache (`select_mode`) and recorded: RE2-OB and RE2-TT
  trace mode, strict `G_obs`, tol 15 s (90/90 each). RE2-SS fallback mode with no topology
  (90/90): SS has no traces and no KG yet (RCE-040), so L3 can only reject a service with no
  L0 anomaly and returns INCONCLUSIVE for every anomalous one (tol_fallback_s 30 is recorded
  but has no effect). On SS, A8b is therefore A8 minus the quiet services, not a
  topology check.
- Errors count as misses. There were none (270/270 scored).

Test split is the primary row (RE2-OB 60 cases, RE2-SS and RE2-TT all 90); dev is RE2-OB
rep 1 only and was used to tune L0 and L3.

| System | Split | n | Method | AC@1 | AC@3 | Avg@5 |
|---|---|---|---|---|---|---|
| RE2-OB | test | 60 | B0 chance | 0.0833 | 0.2498 | 0.2498 |
| RE2-OB | test | 60 | BARO | 0.1500 | 0.8833 | 0.7333 |
| RE2-OB | test | 60 | A8 | 0.4500 | 0.8500 | 0.7767 |
| RE2-OB | test | 60 | A8b | 0.5500 | 0.8833 | 0.8200 |
| RE2-SS | test | 90 | B0 chance | 0.0907 | 0.2722 | 0.2722 |
| RE2-SS | test | 90 | BARO | 0.0667 | 0.9556 | 0.7644 |
| RE2-SS | test | 90 | A8 | 0.3111 | 0.9000 | 0.7622 |
| RE2-SS | test | 90 | A8b (fallback, no topology) | 0.3111 | 0.9000 | 0.7622 |
| RE2-TT | test | 90 | B0 chance | 0.0147 | 0.0441 | 0.0441 |
| RE2-TT | test | 90 | BARO | 0.6667 | 0.8222 | 0.8000 |
| RE2-TT | test | 90 | A8 | 0.3222 | 0.5556 | 0.5333 |
| RE2-TT | test | 90 | A8b | 0.3444 | 0.6000 | 0.5800 |
| RE2-OB | dev | 30 | B0 chance | 0.0831 | 0.2494 | 0.2494 |
| RE2-OB | dev | 30 | BARO | 0.1333 | 0.8667 | 0.7600 |
| RE2-OB | dev | 30 | A8 | 0.3667 | 0.9333 | 0.7667 |
| RE2-OB | dev | 30 | A8b | 0.5000 | 0.9333 | 0.8267 |

The dev rows reproduce `l0_dev/l3_a8b.md` (A8 0.37 / 0.93, A8b 0.50 / 0.93).

L3 on the true service and its filter power (all cases of the system):

| System | CONFIRMED | INCONCLUSIVE | REJECTED (false) | Wrong candidates rejected | Mean list length A8 -> A8b |
|---|---|---|---|---|---|
| RE2-OB | 79 | 10 | 1 | 57.1 % | 10.0 -> 4.0 |
| RE2-SS | 0 | 90 | 0 | 0 % | 8.0 -> 6.6 |
| RE2-TT | 68 | 17 | 5 | 60.5 % | 42.0 -> 10.6 |

- False rejections of the true service on test: 1/60 on RE2-OB (currencyservice `delay`,
  rejected by an earlier unexplained anomaly at recommendationservice) and 5/90 on RE2-TT (two `loss` cases rejected by an
  earlier anomaly at `ts-admin-basic-info-service`, three `delay` cases). Dev had none, so
  the 0 % false-rejection rate of RCE-008 does not carry over exactly. Three of them cost a
  hit A8 had: OB `c399b3cd9db` (A8 hit at 5), TT `c23152a4293` and `c34af1dabe9` (A8 hit
  at 2). A8b still beats A8 on every metric of every system with traces.
- On RE2-TT A8 is well below BARO (AC@1 0.32 vs 0.67), unlike on RE2-OB and RE2-SS where it
  is above BARO at AC@1. The L0 pre-ranking is the weak part on TT, not L3.

### A8 and A8b on RE3 (2026-12-17)

Same script and L3 configuration, `--dataset RE3`, on the RE3 `main` cache (every file
checked against `experiments/v2/l0_cache/re3_main_manifest.json`) into
`re3-{ob,ss,tt}/{a8,a8b}.json` and `a8_summary_re3.json`. All 90 RE3 cases are test (RE3 is
secondary, E4; RE3-TT also the E1 pilot). No B0 or classical baselines on RE3 yet, so the
summary holds A8 and A8b only. No errors (90/90 scored). L3 mode: trace, strict `G_obs`,
tol 15 s on OB and TT; fallback with no topology on SS. The RE2 outputs of the script are
unchanged by the `--dataset` option (re-run on the RE2 cache: equal apart from commit,
date and manifest hash of the checkout).

| System | Split | n | Method | AC@1 | AC@3 | Avg@5 |
|---|---|---|---|---|---|---|
| RE3-OB | test | 30 | A8 | 0.0333 | 0.8667 | 0.6533 |
| RE3-OB | test | 30 | A8b | 0.2000 | 0.9667 | 0.7667 |
| RE3-SS | test | 30 | A8 | 0.6000 | 0.9000 | 0.8400 |
| RE3-SS | test | 30 | A8b (fallback, no topology) | 0.6000 | 0.9000 | 0.8400 |
| RE3-TT | test | 30 | A8 | 0.5333 | 0.9333 | 0.8667 |
| RE3-TT | test | 30 | A8b | 0.2333 | 0.4667 | 0.4133 |

| System | CONFIRMED | INCONCLUSIVE | REJECTED (false) | Wrong candidates rejected | Mean list length A8 -> A8b |
|---|---|---|---|---|---|
| RE3-OB | 13 | 16 | 1 | 61.2 % | 10.0 -> 3.4 |
| RE3-SS | 0 | 30 | 0 | 0 % | 8.0 -> 7.3 |
| RE3-TT | 8 | 7 | 15 | 75.2 % | 42.0 -> 8.6 |

- RE3-TT: L3 rejects the true service in 15/30 cases (8 ts-auth-service, 7
  ts-route-service), 11 of them for "earlier unexplained anomaly at
  ts-admin-basic-info-service", the same service behind two of the five RE2-TT false
  rejections. A8b is therefore far below A8 on RE3-TT. This is the upstream-caller bias
  declared as a limitation on 2026-12-16 (RCE-011 point 4), much stronger on code-level
  faults; recorded, L3 not reopened (RE3-TT is the engineering pilot, no tuning on it).
- RE3-OB: A8 puts the true service first in 1/30 cases (top 1 is `frontend` or
  `checkoutservice` in 22) but in the top 3 in 26; L3 removes the callers and lifts AC@1 to
  0.20. The true service is a leaf (adservice, cartservice, currencyservice, emailservice)
  whose code-level faults show first at its callers.

## Notes on the comparison

- **BARO on RE2-OB reproduces GALA+ exactly**, so data, case set and scoring agree with
  the published setup.
- **CIRCA is 6.7 points lower at AC@1 than GALA+.** The likely cause is a fix listed in the
  RCAEval changelog: earlier versions of CIRCA (and PageRank) silently returned candidates in
  column order when scores tied, which inflates AC@k on datasets whose column order happens
  to favour the answer. GALA+ does not state the RCAEval revision it used. Our number is the
  one produced by the tagged 1.12.3 release.
- **TraceRCA: 90 vs 91 cases.** GALA+'s 13.19% = 12/91, which suggests it counted one case
  twice; the RCAEval archive ships a stray `multi-source-data/` copy of one case. Our loader
  keeps only numeric repetition folders, so it scores 90 distinct cases.
- **RCD has the best AC@1 on RE2-OB so far (0.678)**, ahead of CIRCA (0.600) and far ahead
  of BARO (0.144), though BARO still leads at AC@3. It is perfect on cpu and weakest on loss
  (AC@1 0.267). It is also the slowest method: 6.5 h of wall time for 90 cases, alongside
  another run. **RCD is not deterministic:** `RCAEval/e2e/rcd.py` shuffles the columns with
  `np.random.permutation` and `main.py` passes no seed (`seed=None`). This is a single run
  with RCAEval's defaults; run-to-run variance is measured on RE2-TT only (RCD variance
  section); RE2-OB and RE2-SS still have a single run.
- **MicroRank scores AC@1 = 0 on RE2-OB, and this is the method, not the adapter.** It puts
  `frontendservice` first in 89 of 90 cases (frontend is never the injected service) and
  never ranks `checkoutservice` or `emailservice`, although their spans are in `traces.csv`
  (e.g. 9,238 and 1,245 spans in `checkoutservice_cpu/1`). The cause is upstream
  `RCAEval/e2e/microrank.py`: it returns only the top `top_max + 6` = 11 *operations*, and
  the many frontend operations take those slots, so after folding to services only 3-4
  services remain (frontend, currency, productcatalog, recommendation). The 36 cases
  injected into checkout or email can therefore never be hit; currency (18/18) and
  productcatalog (16/18) are hit at 3, recommendation never. The same file also resets
  `operation_operation[op]` on every span (`if op not in operation_trace`, a dict keyed by
  trace id), which drops most call edges before PageRank. Both are kept as shipped: B1 is
  RCAEval 1.12.3 as released, and the RCAEval paper's own MicroRank on RE2-TT is also weak
  (AC@1 0.16, Avg@5 0.31, Table 6). Whether GALA+ reports MicroRank on RE2-OB is still
  to be checked.
- **TraceRCA on RE2-TT agrees with both papers.** An earlier note here claimed GALA+
  reported 1.1% AC@1; that was a misreading of the adjacent PC-PR row. GALA+ reports
  64.44% / 75.56% and RCAEval Table 6 0.66 / 0.79 / 0.77 (AC@1 / AC@3 / Avg@5). Our run
  gives 0.685 / 0.781 / 0.778 on the 73 cases TraceRCA completes, which is how RCAEval
  scores (its `main.py` skips result files holding `"error"`).
- **RCD on RE2-OB is 3.3 points above GALA+ at AC@1** (0.678 vs 0.644; 0.789 vs 0.722 at
  AC@3). RCD is unseeded (see the RCD note), so part of the gap may be run-to-run
  variation; with a single run that is not measured. GALA+ does not report MicroRank.
- **TraceRCA fails on 17 of the 90 RE2-TT cases** with a `KeyError` inside upstream
  `RCAEval/e2e/tracerca.py`: an operation that only appears after the injection (15 times a
  MongoDB client span, `getMore`/`killCursors ts.orders`; once `GET /error`, once a bare
  `POST`) has no pre-injection mean. The failures cluster on ts-order, ts-route and
  ts-train under mem and socket faults. Every result JSON now carries both `overall`
  (RCAEval convention, failed cases dropped) and `overall_errors_as_miss` (all cases, a
  failure scored as a miss), plus `error_messages`. **The paired comparison with the v2 arms
  uses `overall_errors_as_miss`**, since the arms answer every case; for TraceRCA on RE2-TT
  that is AC@1 0.556 / Avg@5 0.631. Results produced before this field existed (all RE2-OB
  runs, BARO on RE2-TT) had no failed cases, so both views coincide for them.

## Trace methods: why an adapter

RCAEval 1.12.3 `main.py` passes every method the per-case metrics frame
(`simple_metrics.csv`), so TraceRCA and MicroRank fail on RE2 with `KeyError: 'methodName'`.
`agent_v2/baselines/rcaeval_trace_adapter.py` calls the same RCAEval functions with the
span frame from `traces.csv` and the injection time converted to microseconds (the unit of
`startTime`/`duration`; the conversion inside these functions is commented out upstream).
It writes RCAEval-style result files to a private temp folder, which are then scored by the
same scorer as the metric methods. There is no RCAEval printout to cross-check against.

## Resuming an interrupted run

Every run is resumable: re-run the same command and it continues where it stopped.

- **Metric methods** go through `agent_v2/baselines/rcaeval_main_resume.py`, which runs the
  unmodified RCAEval `main.py` but drops from its case list the cases that already have a
  result file in `output/results`. `main.py`'s final evaluation still reads every result
  file, so the cross-check covers all 90 cases.
- **Trace methods** write to `output/trace_runs/<dataset>_<method>/` (removed once scored),
  and the adapter skips cases already there; each file is written atomically.
- A marker (`output/.r3l1nd4_run.json`, or `<dataset>_<method>.run` for trace runs) records
  which method, dataset, window and virtualenv the partial results belong to. Another method
  refuses to start over them unless `--fresh` is passed, which discards them.
- A run killed hard (power loss, `taskkill /F`) leaves its lock; `--break-lock` removes it.
  Check first that no run is alive.
- `provenance.segments` counts the segments (1 = uninterrupted); `wall_seconds` adds up
  the segments, except one killed hard, whose time is lost.
- Verified on BARO / RE2-OB: killed after 37 of 90 cases, resumed, and the result was
  identical to the uninterrupted run case by case (cross-check OK).

## Environment notes

- RCAEval runs in its own clone with its own virtualenv (Python 3.13, `.venv`), never in this
  project's environment; downloaded data is linked into its `data/RE2/` folder.
- **RCD** needs Python 3.8 and RCAEval's patched `causallearn` files. The upstream lockfile
  does not install on Windows, so `.venv-rcd` uses minimal binary pins (numpy 1.23.5,
  pandas 2.0.1, networkx 2.5, scikit-learn 1.2.2, scipy 1.10.1, causal-learn 0.1.2.3) plus
  the four patched files from `lib/causallearn` copied over the installed package
  (the equivalent of `script/link.sh`).
- RCAEval writes every method's results to one shared `output/results` folder, so the
  runner takes an exclusive lock (`output/.r3l1nd4.lock`) for metric methods; two metric
  runs at once would score each other's files. Trace methods use a temp folder and need no
  lock.
- Train Ticket traces are large (about 250 MB per case); trace runs on RE2-TT should not be
  run alongside other memory-heavy jobs.

## RCD variance (spec 008 §4, CE3)

RCD is unseeded, so the spec asks for at least three runs with mean and range. On RE2-TT
there are three: repetition 1 is `re2-tt/rcd.json`, repetitions 2 and 3 are
`rcd_variance/rep{2,3}/re2-tt/rcd.json`, same command and the same 60-minute limit per case.
`agent_v2/baselines/rcd_variance.py` writes the summary
`rcd_variance/summary/re2-tt_rcd.json` (per-run metrics in both views, mean, sample SD,
min and max over runs, sha256 of every input).

| RE2-TT, failed = miss (n = 90 each) | Rep 1 | Rep 2 | Rep 3 | Mean | SD | Range |
|---|---|---|---|---|---|---|
| AC@1 | 0.1333 | 0.1000 | 0.1111 | 0.1148 | 0.0170 | 0.1000 to 0.1333 |
| AC@3 | 0.2111 | 0.1778 | 0.1556 | 0.1815 | 0.0280 | 0.1556 to 0.2111 |
| Avg@5 | 0.2022 | 0.1822 | 0.1600 | 0.1815 | 0.0211 | 0.1600 to 0.2022 |

- Failed cases dropped instead (`overall`): AC@1 mean 0.1168 (0.1023 to 0.1333), AC@3 mean
  0.1846 (0.1609 to 0.2111), on n = 90, 88 and 87.
- Every run passes the cross-check against RCAEval's own printed output.
- Failures are all timeouts: none in repetition 1; 2 in repetition 2 (ts-order-service loss
  rep 3, socket rep 3) and 3 in repetition 3 (ts-order-service delay rep 1, ts-train-service
  socket rep 1, disk rep 1; two of them flagged `truncated`). Repetitions 2 and 3 ran while
  the machine was also running other jobs, and the limit is wall-clock time, so the extra
  timeouts are more likely machine load than the method. They count as misses in the
  primary view, as for every method.
- Conclusion for CE3: RCD on RE2-TT matches RCAEval Table 6 at AC@1 (0.10) in all three
  runs and stays far below it at AC@3 (0.16 to 0.21 vs 0.64) and Avg@5 (0.16 to 0.20 vs
  0.54). The gap is larger than the spread between runs, so it is a reproduction
  discrepancy, recorded as such, not noise.

RE2-OB and RE2-SS have three runs each too (repetitions 2 and 3 ran on 2026-12-15/16 with no
per-case limit, matching repetition 1; summaries `rcd_variance/summary/re2-{ob,ss}_rcd.json`).
No case failed, so both views coincide, and every run passes the cross-check. Repetition 1 of
RE2-OB predates the errors-as-miss view; with no failed case it equals `overall`, and the
summary tool fills it in that case only (it refuses a legacy file with failures).

| Failed = miss (n = 90 each) | Rep 1 | Rep 2 | Rep 3 | Mean | SD | Range |
|---|---|---|---|---|---|---|
| RE2-OB AC@1 | 0.6778 | 0.6778 | 0.6444 | 0.6667 | 0.0192 | 0.6444 to 0.6778 |
| RE2-OB AC@3 | 0.7889 | 0.7778 | 0.7333 | 0.7667 | 0.0294 | 0.7333 to 0.7889 |
| RE2-OB Avg@5 | 0.7733 | 0.7644 | 0.7244 | 0.7541 | 0.0260 | 0.7244 to 0.7733 |
| RE2-SS AC@1 | 0.5000 | 0.4667 | 0.5222 | 0.4963 | 0.0280 | 0.4667 to 0.5222 |
| RE2-SS AC@3 | 0.6889 | 0.6556 | 0.6778 | 0.6741 | 0.0170 | 0.6556 to 0.6889 |
| RE2-SS Avg@5 | 0.6689 | 0.6511 | 0.6733 | 0.6644 | 0.0118 | 0.6511 to 0.6733 |

- The run-to-run range is 3 to 6 points of AC@1 on every system (about 2 to 5 cases of 90).
  Each RCD figure in the comparison tables is repetition 1; the mean and range above are
  what the text reports for RCD.

