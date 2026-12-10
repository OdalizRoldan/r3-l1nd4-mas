# RCE-008: L3 and A8b on dev (no LLM)

Split: RE2-OB rep 1 (dev, 30 cases). L0 cache: parameters version 2 (params sha256
`3a7e246078be...`), variant `main` (600/600 s). Script:
`uv run python -m agent_v2.validation.dev_report --cache-root <cache> --split dev`.
Full per-case output: `l3_a8b_dev.json` in this folder.

L3 is `agent_v2/validation/consistency.py` (spec 007 plan §7, contract §11). A8b is the A8
pre-ranking with the services L3 rejects removed.

## Grid

```
G_obs     tol  CONF  INC  REJ  wrongRej  |A8b|  A8 AC@1/3/5      A8b AC@1/3/5
strict      0    20    5    5      0.68    3.0  0.37/0.93/1.00   0.50/0.83/0.83
strict     15    24    6    0      0.59    3.8  0.37/0.93/1.00   0.50/0.93/1.00
strict     30    24    6    0      0.53    4.2  0.37/0.93/1.00   0.50/0.93/1.00
strict     60    24    6    0      0.41    5.0  0.37/0.93/1.00   0.50/0.93/1.00
extended    0    18    5    7      0.69    2.8  0.37/0.93/1.00   0.47/0.77/0.77
extended   15    23    6    1      0.60    3.7  0.37/0.93/1.00   0.47/0.90/0.97
extended   30    24    6    0      0.54    4.1  0.37/0.93/1.00   0.50/0.93/1.00
extended   60    24    6    0      0.41    5.0  0.37/0.93/1.00   0.50/0.93/1.00
```

- CONF / INC / REJ: L3 verdict on the true service (REJ = false rejection).
- wrongRej: share of the wrong anomalous candidates (anomalous services other than the true
  one, 203 in total) that L3 rejects, i.e. its filter power.
- |A8b|: mean length of the A8b list (A8 lists all 10 services).

## Findings

1. **No false rejection from tol = 15 s with the strict graph.** At tol = 0 the strict
   graph rejects the true service in 5 of 30 cases, all from onsets one or two bins apart;
   one bin (15 s) of tolerance removes them. The extended graph still rejects one true
   service at 15 s (an earlier anomaly at adservice, an edge only the extended variant has).
2. **The filter is useful.** At strict / 15 s, L3 rejects 59 % of the wrong anomalous
   candidates, so A8b keeps 3.8 services on average and A8 AC@1 rises from 0.37 to 0.50 with
   AC@3 and AC@5 unchanged (0.93 and 1.00). This is the deterministic reference the LLM arms
   have to beat; the AC@1 margin left above it is 0.50.
3. **Extended G_obs adds nothing on dev.** It never confirms more true services and at
   tol <= 15 it rejects more of them. Its extra edges (to adservice, cartservice,
   shippingservice) come from client spans only.
4. **The 6 INCONCLUSIVE verdicts are all "no symptomatic entry service"**: the true
   service is reachable from frontend in `G_obs`, but frontend shows no anomaly in the
   case (cpu on email and checkout, disk on checkout, recommendation and email, socket on
   email). L3 correctly does not confirm without a user-visible symptom; it does not reject
   either. No case was INCONCLUSIVE because of topology.
5. Larger tol only weakens the filter (wrongRej 0.59 -> 0.41 at 60 s) with no gain on the
   true service.

## Decision (approved by the author on 2026-12-10)

- `G_obs` for L3 and the arms: **strict**.
- `tol` = **15 s** (one trace/log bin), the smallest value without false rejections on dev;
  to be written in `config/v2/budgets.yaml` when that file is created.
- The same table on TT is computed only after the freeze, as a report.
- Recorded as `DEFAULT_G_VARIANT` / `DEFAULT_TOL_S` in
  `agent_v2/validation/consistency.py`; no further tuning of either value.
