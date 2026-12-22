# Contract: L0 evidence and the knowledge interface (before RCE-004)

> Fixes, before any L0 or agent code is written, the choices that could bias the comparison
> between knowledge sources (KG, RAG, KG-as-text, none). Refines `plan.md` §2, §5 and §7;
> where they differ, this file wins and the plan gets a pointer. Origin: second E0 review
> (`experiments/v2/reviews/e0_full_review.md` §3-4), triaged with the author on 2026-12-08.
> The two author decisions (§4 healthy controls, §11 `kg_text`) were approved on 2026-12-09.
> The rest is the default unless dev measurements (§10) say otherwise; any change after the
> freeze is a logged deviation.

## 1. Inputs and isolation

- The L0 module receives file paths (`metrics.csv`, `logs.csv`, `traces.csv`), the
  injection time and the system id. It never receives the case key, the directory name or
  the fault type, and nothing it writes contains them.
- Every time in L0 output is **seconds relative to `t_inj`** (integer for metrics and
  traces, 15 s bins for logs). No absolute timestamps leave L0.
- Not read, ever: `cluster_id`, `log_template` (present only in 24 RE2-OB rep-1 cases, so
  only in dev), the RCAEval-derived `logts.csv`, `tracets_*.csv`, `simple_metrics.csv`.
  A test asserts that these columns and files are not opened.

## 2. Canonical names and the candidate set

- **Canonical name** = the cAdvisor container name in `metrics.csv` (`checkoutservice`,
  `ts-order-service`). The only alias is OB's trace `serviceName` `frontendservice` ->
  `frontend`, kept in one table in code with a test.
- **Candidate set per system** = the application services of `data_schema.md` §3.1 (OB 10,
  SS 8, TT 42 including `ts-ui-dashboard`). Datastores (`redis`, `*-db`, `*-mongo`, `*-mysql`,
  `rabbitmq`) are entities with evidence of their own but never candidates. Infrastructure
  (`loadgenerator`, `istio-init`, `frontend-external`, `PassthroughCluster`,
  `InboundPassthroughClusterIpv4`, GKE nodes, TT's aggregated `ts` network series) is
  dropped.
- Every knowledge backend takes and returns canonical names. The KG backend maps
  PascalCase node names to canonical names at the interface with a mapping derived from the
  profile and tested to be a bijection over the candidate set. An unknown name in a tool
  call returns an error; there is no fuzzy matching.
- The final ranking is validated against the candidate set. A name outside it is a
  `format_failure` (FR5) and is never repaired.
- Chance (B0) for the LLM arms is recomputed over this candidate set.

## 3. Knowledge every arm gets (including `none`)

The candidate list with each entity's kind (service, datastore), `t_inj` (as time 0), the
SLI entity (`frontend`, `front-end`, `ts-ui-dashboard`) and the L0 evidence. Nothing else.
In particular L0 uses no profile knowledge: no `client_op_regex`, no `ts-X-mongo` ownership
convention, no datastore owner. Whatever structure the evidence implies, all arms see
alike; structure beyond it is what the knowledge sources are compared on.

**Amended 2026-12-16 (option C, author's decision; RCE-011 iteration 4):** "the L0 evidence"
is no longer pasted into the case input. Every LLM arm receives the same reduced case input:
case id, time 0, windows, candidates, the SLI entity, entities (name, kind, candidate flag) and
per-modality availability (`agent_v2.agents.prompts.CASE_INPUT_KEYS`). The evidence items,
anomalous entities, onsets and the evidence-only pre-ranking are reached through tools: the
single agent via `get_evidence_summary` and the per-entity evidence tools, the hierarchical
orchestrator only through its evidence agents, B2 via `get_l0_summary`. The pre-ranking is
never shown to an LLM arm; it stays in A8/A8b. All arms still see the same L0 evidence;
only the channel changes.

## 4. Windows and healthy controls

- `W_n = W_a = 600 s`, the same as the B1 baselines (RCAEval `--length 20`). The data have
  720 s on each side.
- **Healthy controls (OPEN-17; approved by the author 2026-12-09).** With 720 s before
  injection, a 600 s control window does not fit. Pseudo-injection at `t_inj - 360 s` with 360/360 windows,
  and the test cases are also cached at 360/360 so that the false-positive rate is compared
  with detection at the same window length (reported as a sensitivity analysis, the primary
  analysis stays at 600/600).

## 5. Metrics

- Robust z per series: `z = (x - median_n) / s`, with
  `s = max(1.4826 * MAD_n, 0.01 * |median_n|, 1e-6)` (the floor handles flat normal
  windows) and `|z|` capped at 100.
- First crossing: first second of the anomalous window from which `|z| >= 3` holds for 10
  consecutive seconds. Threshold and persistence are tuned on dev only, then frozen.
- A column absent from the normal window and present in the anomalous one (typically
  `istio-error-total`) is an evidence item of its own ("series appeared").
- Per entity, at most 5 series (largest `max|z|`) become evidence items.

## 6. Logs

- drain3 at a pinned version, with its configuration (similarity threshold, depth, masks
  for numbers, hex, UUIDs, IPs) in a frozen file. Input sorted by
  `(timestamp_ns, container, message)` so mining is deterministic.
- Templates are mined on the normal window. Anomalous lines are matched against them with no
  new clusters; unmatched lines are mined separately as "new templates".
- **Template id = first 8 hex characters of sha256(template text)**, not the mining order.
- The OB-only columns `level`, `req_path` and `error` are not used. The error signal comes
  from a keyword pattern on the message (`error|exception|fail|timeout`, case-insensitive),
  which exists in all three systems.
- Per entity and template: counts per 15 s bin, normal against anomalous; at most 5 templates
  per entity become evidence items.

## 7. Traces and the observed topology

- `G_obs` is cached in two variants:
  - **strict**: an edge `a -> b` when a span of `a` is the parent of a span of `b`, `a != b`,
    normal window only;
  - **extended**: strict plus client spans whose callee can be read from the operation name
    (OB `hipstershop.<Svc>/<Method>`).
  Which one L3 and the arms get is decided by the dev measurement of §10.
- Per edge: call count and p50 and p99 duration (us), normal against anomalous. An edge with
  at least 10 calls in the normal window and none in the anomalous one is "disappeared".
- Error rate per edge only where `statusCode` exists (OB). The cache marks it unavailable
  for TT instead of writing zeros.

## 8. Onset, availability and pre-ranking (A8)

- Onset per entity = the earliest first crossing over its modalities.
- The cache carries a per-system availability record (which signals exist). The pre-ranking
  uses only signals present in both OB and TT: container CPU and memory, Istio latency, log
  templates and trace latency.
- **Pre-ranking, fixed a priori, not tuned.** Each modality's magnitude is rank-normalised
  to [0, 1] within the case. The score is the maximum over modalities, with equal weights.
  Ties break by earliest onset, then by name.

## 9. Evidence ids and the cache

- **One id format:** `m:<svc>:<metric>@<t>`, `log:<svc>:<hash8>`, `tr:<a>-><b>:<stat>`,
  `on:<svc>`. `spec.md`'s `log:tpl17` example follows this file. Ids are stable between runs.
- **Cache:** `experiments/v2/cache_l0/<opaque_id>.json`, canonical JSON (sorted keys, floats
  rounded to 6 decimals). It records the sha256 of the inputs, the parameter set, and the
  versions of Python, numpy, pandas and drain3.
- **Tests (CI):**
  - two runs give byte-identical caches;
  - every cache passes `assert_no_leak`;
  - three fixture cases (one per system) are checked against hand-verified values.
- Scope of RCE-004: the 270 RE2 cases. RE3 waits until its cases are registered (and the
  `ts-route-service_f3_1` folder decided).

## 10. Dev measurements before freezing (no LLM)

On RE2-OB rep 1 (dev) only:

- P(true service in S) and `|S|`, where S is the set of services with an L0 anomaly.
- A8 AC@1/3/5.
- The L3 verdict on the true service, with strict and extended `G_obs`.

They fix the strict-or-extended choice, the z threshold and persistence, and the log
criteria. The same numbers on TT are computed only after the freeze, as a report, not for
tuning.

## 11. Knowledge interface (constraints for RDS-03x, recorded now)

- **RAG chunks keep their owner service (canonical name) and repo-relative path as
  metadata.** Paths in source code do not encode the label; under perturbation both are
  renamed with the rest.
- **RAG retrieval (RDS-044, approved by the author 2026-12-22).** Hybrid dense + BM25
  with reciprocal rank fusion (constant 60) and deterministic identifier-variant expansion
  of the entity names in the lexical query. Allowed inputs: the chunk texts and the
  entity names passed to the tool. Not allowed: anything the KG extractors derive (edges,
  resolved hosts, call annotations, import or call-graph expansion). Same tool names,
  arguments and result shape; k = 5 and the same per-call character cap for every
  variant; characters per knowledge-tool result are logged per case
  (`knowledge_results`). Under perturbation the BM25 index is built from the renamed
  chunks and the expansion runs on the renamed names; the rename leak gate scans the BM25
  vocabulary and the expansion variants (also as concatenations of contiguous words).
  Chunk headers with owner service (the first bullet) are still not implemented (R2 was
  not adopted).
- **A5 `kg_text` (approved by the author 2026-12-09).** The whole KG is serialised as text in the context and counted
  against the input budget (TT: 455 edges). This is a different experiment from "the same
  tools returning text", which would be almost A2.
- Prompts may not name the backend nor contain service names or examples from any system; a
  test enforces it.
- L3 (RDS-051): entry services = the SLI entity plus services without incoming edges in
  `G_obs`. An entity without spans cannot cause a rejection as "earlier unexplained"; it
  yields at most INCONCLUSIVE.
