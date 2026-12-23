# RCAEval classical baselines (spec 008, RCE-006)

Results of the non-LLM RCA methods shipped with RCAEval 1.12.3, run on the same RE2 cases
as the v2 arms, and on RE3 and RE1 (sections below), and scored by the project scorer
(`agent_v2/scoring/rcaeval_metrics.py`).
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
| RCD, repetition 1 (n = 90) | 0.1333 | 0.2111 | 0.2022 | 0.09 / 0.13 / 0.13 | 0.1000 / 0.1889 | OK |
| RCD, 3 runs, failed = miss: mean [min, max] | 0.1148 [0.1000, 0.1333] | 0.1815 [0.1556, 0.2111] | 0.1815 [0.1600, 0.2022] | 0.09 / 0.13 / 0.13 | 0.1000 / 0.1889 | OK (each run) |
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
paper's figures are lower is still open (probe script kept outside the repo). RCD agrees with
both papers: mean of three runs 0.11 / 0.18 / 0.18 (AC@1 / AC@3 / Avg@5) against 0.09 / 0.13 /
0.13 in Table 6 and 0.10 / 0.19 (AC@1 / AC@3) in GALA+.

Erratum (2026-12-17). Until this date the RCD rows above were compared with
0.10 / 0.64 / 0.54, and a "reproduction discrepancy" at AC@3 was recorded here, in the RCD
variance section and in `tasks.md` (2026-12-04, 2026-12-14). That was the **multi-source**
RCD row of RCAEval Table 6; the metric-based RCD row, which is what `--method rcd` runs, is
0.09 / 0.13 / 0.13, and GALA+ Table 1 gives 10.00 % / 18.89 % on Train Ticket. With the right
row there is no RCD discrepancy on RE2-TT. Only the reference column and these notes
change; no result file does.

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

## RE3 and RE1 (2026-12-17)

RE3 (30 cases per system, code-level faults f1-f5) and RE1 (125 per system, resource and
network faults, metrics only) were added on 2026-12-17 with the same runner, scorer and
60-minute per-case limit as RE2. Every case of `experiments/v2/cases.csv` is `test`. Neither
the RCAEval paper (Table 6 is RE2-TT only; RE3 is only a GitHub demo) nor GALA+ (Table 1 is
RE2-OB and RE2-TT) reports RE3 or RE1, so the tables below have no published reference
column. The published reference for RE1 is Pham et al., ASE'24, "Root Cause Analysis for
Microservice System based on Causal Inference: How Far Are We?" (DOI
10.1145/3691620.3695065), Table 5; see "RE1 against ASE'24 Table 5" below. BARO (FSE'24)
used an earlier 100-case collection without DISK faults, so it is not a reference for RE1.

Columns: n is the number of cases with a ranking; failed cases (upstream exceptions or
timeouts) are dropped in `overall` and counted as misses in `overall_errors_as_miss`, the
view used for the paired comparison. Both views are given when they differ.

### RE3-OB (Online Boutique), 30 cases

| Method | n | Failed | AC@1 | AC@3 | Avg@5 | Cross-check |
|---|---|---|---|---|---|---|
| BARO | 30 | 0 | 0.0000 | 0.9667 | 0.7667 | OK (Evaluator) |
| mmBARO | 30 | 0 | 0.0000 | 0.9667 | 0.7600 | OK (Evaluator) |
| CIRCA | 30 | 0 | 0.8333 | 1.0000 | 0.9600 | OK (Evaluator) |
| mmCIRCA | 30 | 0 | 0.7000 | 1.0000 | 0.9133 | OK (Evaluator) |
| TraceRCA, failed dropped | 28 | 2 | 0.0357 | 0.0357 | 0.0500 | OK (Evaluator) |
| TraceRCA, failed = miss | 30 | | 0.0333 | 0.0333 | 0.0467 | |
| RCD (unseeded, single run) | 30 | 0 | 0.7000 | 0.7333 | 0.7200 | OK (Evaluator) |
| MicroRank, failed dropped | 28 | 2 | 0.0000 | 0.0357 | 0.0214 | OK (Evaluator) |
| MicroRank, failed = miss | 30 | | 0.0000 | 0.0333 | 0.0200 | |
| B0 chance (mean N = 12.80) | 30 | 0 | 0.0806 | 0.2417 | 0.2417 | n/a (exact) |

### RE3-SS (Sock Shop), 30 cases

No spans (13 cases ship a header-only `traces.csv`), so no trace methods.

| Method | n | Failed | AC@1 | AC@3 | Avg@5 | Cross-check |
|---|---|---|---|---|---|---|
| BARO | 30 | 0 | 0.0000 | 0.9667 | 0.7400 | OK (Evaluator) |
| mmBARO | 30 | 0 | 0.0000 | 0.9333 | 0.7400 | OK (Evaluator) |
| CIRCA | 30 | 0 | 0.6667 | 0.9667 | 0.8933 | OK (Evaluator) |
| mmCIRCA | 30 | 0 | 0.5000 | 0.9667 | 0.8800 | OK (Evaluator) |
| RCD (unseeded, single run) | 30 | 0 | 0.1000 | 0.4667 | 0.4600 | OK (Evaluator) |
| B0 chance (mean N = 11.37) | 30 | 0 | 0.0894 | 0.2682 | 0.2682 | n/a (exact) |

### RE3-TT (Train Ticket), 30 cases

| Method | n | Failed | AC@1 | AC@3 | Avg@5 | Cross-check |
|---|---|---|---|---|---|---|
| BARO | 30 | 0 | 0.7667 | 1.0000 | 0.9533 | OK (Evaluator) |
| mmBARO | 30 | 0 | 0.7667 | 1.0000 | 0.9467 | OK (Evaluator) |
| CIRCA | deferred (see below) | | | | | |
| mmCIRCA | deferred | | | | | |
| TraceRCA, failed = miss | 0 of 30 | 30 | 0.0000 | 0.0000 | 0.0000 | n/a (no case) |
| RCD (unseeded, single run) | 30 | 0 | 0.0000 | 0.0000 | 0.0067 | OK (Evaluator) |
| MicroRank, failed = miss | 0 of 30 | 30 | 0.0000 | 0.0000 | 0.0000 | n/a (no case) |
| B0 chance (mean N = 68.23) | 30 | 0 | 0.0147 | 0.0440 | 0.0440 | n/a (exact) |

### RE1-OB, RE1-SS, RE1-TT, 125 cases each

| System | Method | n | Failed | AC@1 | AC@3 | Avg@5 | Cross-check |
|---|---|---|---|---|---|---|---|
| RE1-OB | BARO | 125 | 0 | 0.7360 | 0.9280 | 0.8960 | OK |
| RE1-OB | CIRCA | 125 | 0 | 0.6160 | 0.8880 | 0.8448 | OK |
| RE1-OB | RCD (unseeded, single run) | 125 | 0 | 0.5600 | 0.6800 | 0.6752 | OK |
| RE1-OB | B0 chance (mean N = 13.45) | 125 | 0 | 0.0745 | 0.2236 | 0.2236 | n/a (exact) |
| RE1-SS | BARO | 125 | 0 | 0.8480 | 0.9920 | 0.9600 | OK |
| RE1-SS | CIRCA | 125 | 0 | 0.7040 | 0.9520 | 0.9024 | OK |
| RE1-SS | RCD, failed dropped | 124 | 1 | 0.3871 | 0.4919 | 0.5016 | OK |
| RE1-SS | RCD, failed = miss | 125 | | 0.3840 | 0.4880 | 0.4976 | |
| RE1-SS | B0 chance (mean N = 11.01) | 125 | 0 | 0.0908 | 0.2725 | 0.2725 | n/a (exact) |
| RE1-TT | BARO | 125 | 0 | 0.5600 | 0.8080 | 0.7792 | OK |
| RE1-TT | CIRCA | deferred | | | | | |
| RE1-TT | RCD (unseeded, single run) | 125 | 0 | 0.0960 | 0.1760 | 0.1584 | OK |
| RE1-TT | B0 chance (mean N = 64.00) | 125 | 0 | 0.0156 | 0.0469 | 0.0469 | n/a (exact) |

### RE1 against ASE'24 Table 5

Pham et al., ASE'24 (DOI 10.1145/3691620.3695065), Table 5 reports Avg@5 per fault type only
(no AC@1 or AC@3), averaged over 10 runs. Its t_Delta = 0 rows match our setup (RCAEval
`main.py` with the injection time as given). The published overall below is the plain mean
of the five fault cells (cpu, mem, disk, delay, loss), which equals our per-case mean
because every RE1 system has 25 cases per fault. Ours is one run; failed cases dropped.

| System | Method | Avg@5 ours | Avg@5 ASE'24 (t_Delta = 0) | Ours minus published |
|---|---|---|---|---|
| RE1-OB | BARO | 0.896 | 0.906 | -0.010 |
| RE1-OB | CIRCA | 0.845 | 0.816 | +0.029 |
| RE1-OB | RCD | 0.675 | 0.634 | +0.041 |
| RE1-SS | BARO | 0.960 | 0.954 | +0.006 |
| RE1-SS | CIRCA | 0.902 | 0.946 | -0.044 |
| RE1-SS | RCD | 0.502 (0.498 failed = miss) | 0.510 | -0.008 |
| RE1-TT | BARO | 0.779 | 0.826 | -0.047 |
| RE1-TT | RCD | 0.158 | 0.122 | +0.036 |

Our per-fault Avg@5 (from `by_fault` of each JSON; 25 cases per cell except RE1-SS RCD
delay, 24):

| System | Method | cpu | mem | disk | delay | loss |
|---|---|---|---|---|---|---|
| RE1-OB | BARO | 0.984 | 0.992 | 0.936 | 0.920 | 0.648 |
| RE1-OB | CIRCA | 0.904 | 0.912 | 0.928 | 0.920 | 0.560 |
| RE1-OB | RCD | 0.936 | 0.880 | 0.792 | 0.248 | 0.520 |
| RE1-SS | BARO | 0.984 | 0.984 | 0.960 | 0.984 | 0.888 |
| RE1-SS | CIRCA | 0.936 | 0.888 | 0.920 | 0.944 | 0.824 |
| RE1-SS | RCD | 0.704 | 0.424 | 0.696 | 0.375 | 0.304 |
| RE1-TT | BARO | 0.872 | 0.928 | 0.888 | 0.576 | 0.632 |
| RE1-TT | RCD | 0.120 | 0.000 | 0.432 | 0.112 | 0.128 |

- **BARO on RE1-OB and RE1-SS is within 0.01** of the published figure.
- **RCD gaps (0.008 to 0.041) are within the measured run-to-run spread.** We ran one
  unseeded run; ASE'24 averages 10. Our three RE2 runs per system span 0.012 to 0.049 of
  Avg@5 (see "RCD variance").
- **Real, unexplained gaps:** CIRCA on RE1-SS (-0.044 overall; lower on mem, 0.89 vs 0.98,
  and on delay and loss); CIRCA on RE1-OB disk (0.93 vs 0.70, higher); BARO on RE1-TT delay
  (0.58 vs 0.77). BARO is deterministic given the failure time, so its gap is not run-to-run
  noise. Possible causes, none checked yet: our CIRCA tie-order fix, the 600 s windows, and
  the RCAEval code version (1.12.3 here) against the one behind the paper.
- RE1-TT CIRCA is deferred (see below), so it has no row.

### Notes on RE3 and RE1

- **Inputs of RE3: a mirror, not a link.** RCAEval reads RE3 from
  `<RCAEval>/data/RE3/RE3-{OB,SS,TT}`. That folder is built by
  `agent_v2/baselines/rcaeval_re3_mirror.py`: `inject_time.txt`, `simple_metrics.csv` and
  `traces.csv` (when it has rows) are hard links to the extracted archive; nothing else is
  linked, in particular **not `root_cause.txt`** (RE3-SS, it holds the answer) and not
  `logs.csv`. The sha256 of every mirrored and derived file is in
  `re3_inputs_manifest.json`, keyed by case id.
- **Multi-source series derived, not shipped.** The RE3 archives have no `logts.csv` /
  `tracets_err.csv` / `tracets_lat.csv` (`data_schema.md` 8.2), which `main.py` reads for
  mmBARO and mmCIRCA, so on the raw archive every case would fail. The mirror derives them
  with RCAEval's own converter (`RCAEval.convert.derive.log_series` / `trace_series`, 15 s
  bins, Drain3 0.9.11 with RCAEval's default masks; `drain3` installed into the RCAEval
  virtualenv as its `convert` extra). These are RCAEval 1.12.3's documented generic
  settings, not the system-specific ones behind the released RE2 files, so mmBARO and
  mmCIRCA on RE3 depend on this derivation. RE3-SS has no spans, so only `logts.csv`.
- **Cross-check on RE3.** `main.py` prints its per-fault Avg@5 only for cpu, mem, disk,
  socket, delay and loss, so on f1-f5 there is nothing to compare against. On RE3 the runner
  recomputes the per-fault Avg@5 with RCAEval's own `service_ranks` and `Evaluator` in the
  RCAEval virtualenv over the same result files (`cross_check_vs_rcaeval_output.source`); for
  the trace adapter outside RE2 the same check applies. Every RE3 run matches. RE1 uses the
  printed figures as on RE2 and matches.
- **BARO and mmBARO score AC@1 = 0 on RE3-OB and RE3-SS** but AC@3 0.93-0.97: they rank
  `redis` first in all 30 RE3-OB cases and `session` first in all 30 RE3-SS cases, the same
  pattern as on RE2 (`redis` first in 77 of 90 RE2-OB cases, `session` in 81 of 90 RE2-SS).
  CIRCA does not have it (AC@1 0.83 on RE3-OB).
- **TraceRCA fails on every RE3-TT case and 2 RE3-OB cases** with the same upstream
  `KeyError` as on RE2-TT: `RCAEval/e2e/tracerca.py` has no pre-injection statistics for an
  operation that appears only after the injection. The RE3 code-level faults create such
  operations in every Train Ticket case (`*_OnCommittedResponseWrapper.sendError` in 15,
  `ts-route-service_RouteRepository.save` in 15) and in two OB cases
  (`currencyservice_Export`). Kept as shipped; the RE3-TT result has `overall: null` (no case
  to average) and all 30 cases as misses in `overall_errors_as_miss`.
- **TraceRCA on RE3-OB is near zero (AC@1 0.03).** 12 of the 30 cases are injected into
  services that emit no spans (adservice 9, cartservice 3; B0 `trace_services` lists them in
  `answer_missing`), so at most 18 can be hit; on the 15 emailservice cases it ranks
  currencyservice, frontend or checkoutservice first.
- **MicroRank has the same defect as TraceRCA on RE3.** It fails on all 30 RE3-TT cases with
  the same `KeyError` on operations that appear only after the injection
  (`*_OnCommittedResponseWrapper.sendError` in 15, `ts-route-service_RouteRepository.save`
  in 15; the same 30 cases as TraceRCA), and on the same 2 RE3-OB cases
  (`currencyservice_Export`). On the 28 scored RE3-OB cases it ranks `frontend` first in 25
  and never ranks the culprit first (AC@1 0), as on RE2-OB. RE3-TT `microrank.json` has
  `overall: null` and all 30 cases as misses in `overall_errors_as_miss`.
- **RCD on RE3.** RE3-OB is the only system where it is competitive (AC@1 0.70; it ranks
  `emailservice` first in 18 cases); on RE3-TT it is at the chance floor (Avg@5 0.0067 vs
  B0 0.0440). Each is one unseeded run with the 60-minute per-case limit; no case timed out.
- **The one RCD failure on RE1-SS is infrastructure, not the method:** case `c1c43507cc7`
  hit `PermissionError: [WinError 5]` when the resume wrapper renamed
  `output/.r3l1nd4_case.json.part` (a Windows file lock). It counts as a miss in
  `overall_errors_as_miss` like any other failure.
- **RE1 inputs.** RCAEval reads RE1 from `data/online-boutique`, `data/sock-shop-2` and
  `data/train-ticket`; these are directory junctions to the extracted RE1-OB/SS/TT
  (no `root_cause.txt` exists in RE1). The metrics file is `simple_data.csv` where the case
  has one (SS, TT), else `data.csv` (OB), as RCAEval's `metric_files` picks it. RE1 windows
  are 360-2100 s per side, so the 20-minute window (600 s per side) takes the whole series
  for most faults. RE1 has no quality flag yet (`unchecked`, `data_schema.md` 8.5), so
  `agent_v2/scoring/sensitivity.py` refuses RE1 results by design.
- **B0 on RE3 and RE1.** Same rule as on RE2. Two RE3-OB headers carry Sock Shop entities
  (N = 24 instead of 12); RE1-OB headers carry a few as well (`carts`, `catalogue`,
  `front-end`, `orders`, `main`; N 13-19); RCAEval counts them, so B0 does. RCAEval's own
  windowed count (`secondary.rcaeval_window`) gives Avg@5 0.2500 (RE3-OB), 0.2727 (RE3-SS),
  0.0441 (RE3-TT), 0.2308 (RE1-OB), 0.2725 (RE1-SS), 0.0469 (RE1-TT). Trace candidates:
  RE3-OB N = 7 in every case, Avg@5 0.2571 (answer missing in 12 cases, see above);
  RE3-TT N = 20-27 (mean 26.33), Avg@5 0.1148.

### Deferred

- **Queue finished on 2026-12-18 15:35** (log `b1_re3_re1.log`, outside the repo). The last
  eight jobs, RCD RE3-OB, RCD RE3-SS, MicroRank RE3-OB, MicroRank RE3-TT, RCD RE1-OB,
  RCD RE1-SS, RCD RE3-TT and RCD RE1-TT, ran in that order in one sequential detached process
  and are in the tables above.
- **Deferred** (same reason as CIRCA on RE2-TT, about 55 min per case on this machine and
  repeated memory-pressure stops): CIRCA and mmCIRCA on RE3-TT, CIRCA on RE1-TT. They stay
  commented out in `run_queue.py`; to run them later, uncomment and re-run the queue.
- **Resume** after a reboot or a crash (finished jobs are skipped, an interrupted job
  resumes from its last case; check first that no run is alive, then add `--break-lock`
  to a single `rcaeval_classical.py` call only if a killed run left its lock):

      RCAEVAL_HOME=<clone> uv run python agent_v2/baselines/run_queue.py

  from the repo root, logging to `b1_re3_re1.log`. The RE3 mirror must exist first; it is resumable
  too (`rcaeval_re3_mirror.py`, command in its docstring).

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
| RE2-SS | test | 90 | A8b (fallback, declared KG) | 0.4111 | 0.9111 | 0.8022 |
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
| RE2-SS | 83 | 7 | 0 | 43.7 % | 8.0 -> 4.2 |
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
| RE3-SS | test | 30 | A8b (fallback, declared KG) | 0.6000 | 0.9333 | 0.8467 |
| RE3-TT | test | 30 | A8 | 0.5333 | 0.9333 | 0.8667 |
| RE3-TT | test | 30 | A8b | 0.2333 | 0.4667 | 0.4133 |

| System | CONFIRMED | INCONCLUSIVE | REJECTED (false) | Wrong candidates rejected | Mean list length A8 -> A8b |
|---|---|---|---|---|---|
| RE3-OB | 13 | 16 | 1 | 61.2 % | 10.0 -> 3.4 |
| RE3-SS | 30 | 0 | 0 | 22.1 % | 8.0 -> 5.9 |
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

### A8 and A8b on the 360 s windows: case360 and healthy controls (2026-12-18)

Prep for RCE-024, no LLM. Same script and L3 configuration with `--variant case360` and
`--variant control360` on the RE2 caches of those variants (270 cases each; every file
checked against `experiments/v2/l0_cache/re2_{case360,control360}_manifest.json`, the LF
blob of the manifest hashed in `manifest_sha256`). Outputs:
`re2-{ob,ss,tt}/{a8,a8b}_{case360,control360}.json` and
`a8_summary_{case360,control360}.json`; the `main` files are not touched (a re-run of `main`
into a scratch folder is equal to the committed files apart from commit, run date and the
hash of a CRLF checkout of the manifest). Non-main outputs carry the window in the
provenance and an `l0_window` block per case and per system (anomalous entities, L3 verdict
on the A8 and A8b top-1 and on every anomalous candidate). The variant summary re-scores
the `main` A8/A8b on the same cases (`a8_main`, `a8b_main`). No errors (540/540 scored).
L3 modes as on `main`: trace on OB and TT, fallback with no topology on SS.

Window-length effect, test split (OB 60, SS 90, TT 90), AC@1 / AC@3 / Avg@5:

| System | Method | main 600/600 | case360 360/360 |
|---|---|---|---|
| RE2-OB | A8 | 0.450 / 0.850 / 0.777 | 0.433 / 0.817 / 0.757 |
| RE2-OB | A8b | 0.550 / 0.883 / 0.820 | 0.517 / 0.850 / 0.807 |
| RE2-SS | A8 | 0.311 / 0.900 / 0.762 | 0.322 / 0.833 / 0.738 |
| RE2-SS | A8b | 0.411 / 0.911 / 0.802 | 0.367 / 0.867 / 0.771 |
| RE2-TT | A8 | 0.322 / 0.556 / 0.533 | 0.267 / 0.478 / 0.484 |
| RE2-TT | A8b | 0.344 / 0.600 / 0.580 | 0.267 / 0.567 / 0.536 |

Shorter windows cost a little almost everywhere (largest drop 0.078, TT A8 AC@3; SS AC@1
rises by 0.011); A8b stays at or above A8. L3 false rejections of the true service on
case360: 3/90 OB, 3/90 TT (main: 1, 5).

Healthy controls (`control360`, pseudo-injection 360 s before the injection, both windows
before the fault). A8 always outputs a ranking, so it has no "no incident" answer; what is
informative is how much L0 flags and what L3 says about the top candidate:

| System | Anomalous entities, median (range) control / case360 | Anomalous candidates, median (range) control / case360 | A8b length, mean control / case360 |
|---|---|---|---|
| RE2-OB | 6 (2-9) / 8 (4-11) | 5 (2-9) / 8 (3-10) | 2.2 / 4.1 |
| RE2-SS | 7 (2-14) / 8 (5-14) | 5 (1-8) / 7 (3-8) | 4.9 / 6.4 |
| RE2-TT | 28.5 (14-46) / 35 (22-53) | 20 (10-26) / 23.5 (12-37) | 6.8 / 11.0 |

L3 verdict on the top-1 (90 windows per system; A8b drops REJECTED by construction, so its
top-1 is CONFIRMED or INCONCLUSIVE; A8b was never empty):

| System | Variant | A8 top-1 C / I / R | A8b top-1 C / I | Windows with >= 1 CONFIRMED candidate |
|---|---|---|---|---|
| RE2-OB | control360 | 32 / 35 / 23 | 41 / 49 | 49 |
| RE2-OB | case360 | 64 / 11 / 15 | 76 / 14 | 79 |
| RE2-SS | control360 | 46 / 25 / 19 | 57 / 33 | 57 |
| RE2-SS | case360 | 73 / 7 / 10 | 82 / 8 | 82 |
| RE2-TT | control360 | 70 / 6 / 14 | 82 / 8 | 88 |
| RE2-TT | case360 | 80 / 4 / 6 | 86 / 4 | 89 |

- Every control window has L0 anomalies (no zero in any system), fewer than the matching
  case window, as the cache build already showed (`l0_cache/README.md`).
- L3 is not a fault detector. On a healthy window it confirms the A8b top-1 in 41/90 OB and
  82/90 TT windows; on OB it at least drops more (A8b top-1 CONFIRMED 41 vs 76, list length
  2.2 vs 4.1), on TT almost nothing changes (82 vs 86). On SS, with the declared KG since
  2026-12-23, it confirms 57/90 (case360: 82/90). A "no incident" answer therefore cannot be derived from L0 + L3 with the
  frozen thresholds; it has to come from the LLM arms, which is what RCE-024 measures.
- The accuracy fields of the control files are scored against the label of the injection
  that follows the window. They are near the rate expected if the top-1 were independent of
  the label (test AC@1 OB A8 0.217, SS 0.267, TT 0.111; independence from the top-1 and
  label frequencies over all 90: OB 0.140, SS 0.176, TT 0.102). OB and SS are slightly
  above it: some services (currencyservice, recommendationservice on OB; carts on SS) are
  both the most frequent noisy top-1 and frequent targets. Not used as a metric.

### A8b on Sock Shop with the declared KG (2026-12-23)

RCE-040 (PR #69) added the Sock Shop KG (61 nodes / 79 edges, including the six S5 curated
edges of `config/v2/profiles/ss_upstream.curated.yaml`, approved by the author on
2026-12-23). `KG_EXPORTS["SS"]` makes L3 on RE2-SS and RE3-SS run in fallback mode on the
declared topology (`fallback/declared`, 90/90 and 30/30) instead of fallback with no
topology. All A8/A8b files were re-run (`main`, `case360`, `control360` on RE2; `main` on
RE3; same manifests). OB and TT are unchanged apart from commit and run date; A8 is
unchanged everywhere (it does not use L3). The SS rows of the tables above are the new
values; the superseded ones were:

| Dataset | Window | A8b before (no topology), AC@1 / AC@3 / Avg@5 | A8b now (declared KG) |
|---|---|---|---|
| RE2-SS | main | 0.311 / 0.900 / 0.762 | 0.411 / 0.911 / 0.802 |
| RE2-SS | case360 | 0.322 / 0.833 / 0.738 | 0.367 / 0.867 / 0.771 |
| RE3-SS | main | 0.600 / 0.900 / 0.840 | 0.600 / 0.933 / 0.847 |

- L3 on the true service: RE2-SS 83 CONFIRMED / 7 INCONCLUSIVE / 0 REJECTED (before: 0 / 90
  / 0); RE3-SS 30 / 0 / 0. No false rejection on SS in any window. Wrong candidates
  rejected 43.7 % (RE2-SS) and 22.1 % (RE3-SS); A8b list length 8.0 -> 4.2 and 5.9.
- Healthy controls: with a topology, L3 now confirms the A8b top-1 in 57/90 SS control
  windows (OB 41, TT 82), so the conclusion of the previous section holds on all three
  systems: a "no incident" answer cannot come from L0 + L3.
- The figures in the RE2-SS rows of `l0_dev/` and earlier task notes (A8 = A8b on SS) refer
  to the run without topology.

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
- Conclusion for CE3 (corrected 2026-12-17, see the erratum in the RE2-TT section): the
  three RE2-TT runs (AC@1 0.10 to 0.13, AC@3 0.16 to 0.21, Avg@5 0.16 to 0.20) bracket or
  sit a few points above the metric-based RCD of RCAEval Table 6 (0.09 / 0.13 / 0.13) and
  GALA+ (0.10 / 0.19). The earlier "far below at AC@3 (vs 0.64)" compared with the
  multi-source RCD row and is withdrawn.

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

