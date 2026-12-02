# Tasks — 008 · Evaluation on RCAEval

> **Source of truth** for this feature's tasks. ID = `RCE-NNN`. Governed by
> `spec.md` / `plan.md`. Depends on `specs/007-redesign-v2/tasks.md`.

**Legend:** `[ ]` pending · `[~]` in progress · `[x]` done · `[!]` blocked.

---

## E0 — Data and non-LLM baselines → CE1, CE2, CE3

- [ ] **RCE-001** Download RE2-OB first, then RE2-SS, RE2-TT, RE3, RE1 into
  `data/rcaeval/`; `data_manifest.json` with URLs, sizes, sha256.
  **Progress (2026-11-27):** RE2-OB downloaded and recorded in
  `experiments/v2/data_manifest.json` (md5 matches Zenodo); the rest pending.
- [ ] **RCE-002** Schema inspection report `data_schema.md` (columns, units,
  datastore spans present or not, naming per system).
  **Done:** answers which dependencies are untraced per system.
- [ ] **RCE-003** Case registry with opaque ids, split and H2/H3 tags.
  **Progress (2026-11-27):** `agent_v2/data/registry.py` builds
  `experiments/v2/cases.csv` (RE2-OB: 90 cases, 30 dev / 60 test); leak test in
  `agent_v2/perturbation/leak_test.py`. H2/H3 tags stay `pending` until the KG
  reference exists (RCE-005).
- [ ] **RCE-004** L0 cache for all RE2+RE3 cases (007 M2).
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
- [ ] **RCE-006** Classical baselines B1 on RE2+RE3 (+RE1); compare with
  published numbers.
  **Progress (2026-11-30):** the RCAEval paper reports only RE2-TT (Table 6), so
  the published reference for RE2-OB is GALA+ (Tian et al., ASE'26, Table 1).
  Done: RE2-OB BARO (exact match with GALA+), CIRCA, multi-source BARO and CIRCA,
  TraceRCA; RE2-TT BARO (exact match with Table 6). Trace methods do not run
  through RCAEval 1.12.3 `main.py` on RE2 (it passes the metrics frame, not
  `traces.csv`), so they go through `agent_v2/baselines/rcaeval_trace_adapter.py`.
  Pending: RCD and MicroRank on RE2-OB; CIRCA, TraceRCA and the rest on RE2-TT;
  RE2-SS. See `experiments/v2/baselines/README.md`.
- [ ] **RCE-007** B0 chance, A8 L0-only on all cases.

## E1 — Development and freeze → CE4

- [ ] **RCE-010** Admission gate results (007 RDS-011); choose second
  factorial model (default gpt-oss-120b).
- [ ] **RCE-011** Tune prompts, budgets, windows, `tol` on dev (30 cases) only.
- [ ] **RCE-012** Measure tokens/case; refine cost estimate (plan §6); user
  confirms scope.
- [ ] **RCE-013** Write `preregistration.md` (H1-H7, metrics, Holm family, TOST
  margins, budgets, models, arms); user commits and tags
  `v2.0-redesign-prereg`.

## E2 — Online Boutique test → CE5, CE6, CE7

- [ ] **RCE-020** Factorial A1-A4 x 2 models on OB test (90).
- [ ] **RCE-021** Extra arms A5-A9 (+A10 if built) x 2 models on OB test.
- [ ] **RCE-022** Main arms A2, A4, B2 on the other admitted models.
- [ ] **RCE-023** B2 simple harness and B3 contemporary agent on OB test.
- [ ] **RCE-024** Healthy controls for all arms run on OB.
- [ ] **RCE-025** Perturbation (neutral, plausible) for A2/A4 x 2 models;
  leak gate; TOST.
- [ ] **RCE-026** Non-determinism subset (20 cases x 3).
- [ ] **RCE-027** Gate: A2 above chance and compared with BARO; report.

## E3 — Train Ticket (core; needed for H4) → CE8

- [ ] **RCE-030** Train Ticket profile/KG/validation (007), main and factorial
  arms, healthy controls.

## E4 — Sock Shop no-traces experiment → CE8

- [ ] **RCE-040** Sock Shop profile/KG/validation (007; reference from manual
  annotation only, since there are no traces). Main arms with the trace evidence
  agent disabled and L3 in declared-topology fallback mode; healthy controls.
- [ ] **RCE-041** Implement and test the L3 fallback mode (007) before RCE-040.

## Analysis and artifact → CE9, CE10, CE11

- [ ] **RCE-050** Statistics per plan §4; results JSON.
- [ ] **RCE-051** Macros and tables via 007 RDS-070 into the docs repo.
- [ ] **RCE-052** Cost-effectiveness tables (successes per 1k tokens).
- [ ] **RCE-053** Anonymized artifact bundle ready for a DOI deposit.
