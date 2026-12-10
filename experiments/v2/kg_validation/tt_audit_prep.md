# RE2-TT KG: recall bounds and human-audit preparation (RCE-009, CE12)

Prepared 2026-12-10 on the KG without `OWNS_DB` (132 service pairs, 22 `USES_DB`).
The author must not open this file until her audit sheet is committed (guide §1).

## 1. Recall bound 1: normal-window traces

`agent_v2/kg/audit/trace_observed.py` over all 90 RE2-TT cases (76 ok, 2 truncated,
12 reduced workload), strict `G_obs` rule, normal window: `tt_trace_observed.json`.

- 55 distinct service pairs observed (34 in 77 cases, 20 in 89, 1 in 78). All 55 are in
  the KG: **no observed pair is missing from the KG**.
- 20 services emit Mongo client spans; all 20 have their `USES_DB` edge in the KG. The
  two KG `USES_DB` edges without spans are audited.
- 77 KG pairs (132 - 55) are not observed: 38 gateway proxy routes, the 3 notification
  calls already adjudicated as unreachable, and calls of the 14 idle services or of
  paths the workload does not exercise.

## 2. Recall bound 2: text sweep

`agent_v2/kg/audit/text_sweep.py`: whole-token k8s workload names in each service
folder of the pinned source (593 files, no AST): `tt_text_sweep.json`.

- 155 (service, workload) pairs named; 154 on active lines. The KG holds exactly those
  154 (132 service pairs + 22 `USES_DB`): **the sweep finds nothing the KG lacks**, and
  the KG has nothing the sweep cannot see. The one remaining pair is on a commented line
  and enters the audit as a negative.

Both bounds are recall checks only; precision of the unobserved part needs a person.

## 3. Human audit kit (blind)

- Guide frozen: `agent_v2/kg/validator/reference/FROZEN.json` (TT guide sha256
  `c9e4d7c25802...`, plus the OB guide, the walkthrough, the templates, the audit
  instructions and the sheets); `tests/v2/test_kg_audit.py` fails on any later edit.
- Sheet `reference/audit/tt_audit_sheet.csv` (sha256 `37c821ac663f...`): 199 items in random
  order (seed 20261210), only endpoints and the question.
  - 79 positives = every KG item without trace support (39 call pairs, 38 proxy routes,
    2 `USES_DB`).
  - 120 hard negatives: 55 reverse calls, 24 two-hop shortcuts, 7 siblings
    (travel/travel2, x/x-other, admin-x/x), 1 commented sweep hit, 30 callee datastores,
    3 services the gateway does not proxy to.
- Key: `tt_audit_key.json` (this folder). Second person: 36 items (18 + 18),
  `reference/audit/tt_audit_second.csv`.
- Scoring: `uv run python -m agent_v2.kg.audit.audit_sheet score` gives precision of
  the unobserved positives and the share of negatives confirmed absent, each with an
  exact Clopper-Pearson 95 % CI, and Cohen's kappa on the subsample. With all 79 and
  120 correct the CIs would be [0.954, 1] and [0.970, 1].

Known limit: the `proxy` type is unbalanced by nature (the gateway proxies to 38 of 41
services, so only 3 negatives exist); its precision is reported separately.

## 4. Pending

- The author fills the sheet (about 199 x 2-3 min); a second person fills the subsample.
- OB: full human annotation (`ob_human_TEMPLATE.yaml`).
- Results enter `tt.md` and the TFG as "LLM-assisted reference, recall bounded by
  traces and a text sweep, precision of the unobserved pairs audited by a person".
