# Plan — 007 · System redesign v2 (HOW)

> Implements `spec.md`. Governed by `specs/constitution.md` (after the
> amendment of RDS-001). Evaluation protocol: `specs/008-rcaeval-evaluation/`.

## 1. Repository layout

v1 stays where it is; everything new has `v2` in its path. Each v1 top-level
folder gets a short README line "v1, frozen at v1.0-online-boutique".

```
agent/                         v1, frozen (no edits)
agent_v2/
  evidence/                    L0: metrics.py, logs.py (drain3), traces.py, onset.py, cache.py
  knowledge/                   interface.py + backends/{kg,rag,kg_text,none}.py
  agents/                      orchestrator.py, evidence_agents.py, single_agent.py, prompts/
  validation/                  consistency.py (L3), interventional.py (optional, CIRCA-style)
  output/                      schema.json, validate.py
  kg/                          multi-source extractors, fusion, provenance, validator/
  providers/                   anthropic, openai_compat (vLLM), google (optional)
  baselines/                   rcaeval_classical.py, simple_harness.py, contemporary/
  perturbation/                rename_map.py, apply.py, leak_test.py
  reporting/                   macros.py (JSON -> .tex with provenance)
config/                        v1, frozen
config/v2/
  models.yaml  arms.yaml  budgets.yaml  profiles/{ob_upstream,sockshop,trainticket}.yaml
experiments/                   v1, frozen
experiments/v1_errata/         separate front (GT corrections 10.1-10.4)
experiments/v2/                runs/<system>/<model>/<arm>/, cache_l0/, results/, figures/
data/                          RCAEval downloads (gitignored)
tests/v2/                      offline tests (CI)
infrastructure/memgraph-rcaeval-ob/   Bolt 7689, Lab 3002
infrastructure/memgraph-rcaeval-ss/   Bolt 7690, Lab 3003
infrastructure/memgraph-rcaeval-tt/   Bolt 7691, Lab 3004
specs/007-redesign-v2/  specs/008-rcaeval-evaluation/
```

Writing (TFG v2 in Spanish, paper v2 in English, shared `references.bib`,
`generated/` macros, SOTA matrix, claim-evidence matrix) lives in a separate
private docs repository created by the user. `agent_v2/reporting/macros.py`
takes `--out <docs-repo>/generated/`.

Git: integration branch `dev-v2` from `main` (after the AWS-talk branch is
merged, so the Bedrock provider and spec 006 are present); one branch per
front `v2/<front>`; release tags `v2.0-redesign-dev-freeze`,
`v2.0-redesign-prereg`, `v2.0-redesign-results`.

## 2. L0 evidence (deterministic)

> Refined by `contracts/l0_and_interface.md` (2026-12-08): names, candidate set, windows,
> z floor, drain3 ids, `G_obs` variants, cache. Where they differ, the contract wins.

Input per case: `metrics.json`/metrics CSV, `logs.csv`, `traces.csv`,
`inject_time.txt` (formats confirmed in 008 E0).

- **Window.** Normal = `[t_inj - W_n, t_inj)`, anomalous = `[t_inj, t_inj + W_a]`;
  `W_n`, `W_a` in `config/v2/budgets.yaml` (default 10 min / 10 min, calibrated
  on dev). `t_inj` is given to every arm, as in the RCAEval protocol.
- **Metrics.** Per series robust z-score of the anomalous window against the
  normal window (median / MAD), max |z| and first crossing time; series mapped
  to services by name rules in the profile.
- **Logs.** drain3 templates mined on the normal window; per service and
  template, counts normal vs anomalous, new templates, error-level ratio.
- **Traces.** Observed call topology from parent/child spans (normal window =
  the reference topology for L3 and one source of the KG validator); per edge
  p50/p99 latency and error rate, normal vs anomalous; edges that disappear.
- **Onset.** Earliest anomalous signal per service across modalities.
- **Pre-ranking.** Evidence-only score per service (weighted max of normalized
  anomaly magnitudes, earliest onset as tie-break). Also the "L0-only" arm.
- **Evidence ids.** `m:<svc>:<metric>@<t>`, `log:<svc>:tpl<k>`,
  `tr:<a>-><b>:<stat>`, `on:<svc>`. Cache in `experiments/v2/cache_l0/<case>.json`
  with sha256; identical for all arms.
- Anonymization: the LLM never sees file paths or RCAEval directory names
  (they encode the label); case ids are opaque.

## 3. KG: multi-source extraction and rules

Sources per system, pinned to the commit/version RCAEval deployed (TODO: confirm
versions in 008 E0):

| Source | Method | Produces |
|---|---|---|
| S1 config | manifests, env vars, URLs (reuse 003/005 parsers: DSN, URL, specific-before-generic rules) | service-level `DEPENDS_ON`, `USES_DB` candidates |
| S2 code | tree-sitter AST queries per language (Go, Python, Node.js, Java, C#): client stub invocations, HTTP client calls with resolvable targets, DB driver usage, migrations/DDL | method-level `CALLS`, `USES_DB` evidence |
| S3 contract | `.proto`, OpenAPI/Swagger | `RpcMethod`/`Endpoint` nodes, `EXPOSES` |
| S4 observed | normal-period traces of the RCAEval cases | `CALLS` (method if span names carry it) |
| S5 curated | YAML with mandatory `justification` and reference | anything the rest cannot resolve |

Rules table (published in TFG and paper):

| Rule | Edge | Required evidence | Ambiguity resolution |
|---|---|---|---|
| R-CALL-M | `CALLS{method}` | S2 invocation of that method, or S4 span of that method | none: without it, R-DEP |
| R-DEP | `DEPENDS_ON` | S1 configured target, no method evidence | kept service-level |
| R-USES | `USES_DB` | S1 connection config or S2 driver use | none |
| R-EXP | `EXPOSES` | S3 contract | none |
| R-CUR | any | S5 entry with justification | logged in the adjudication file |

Fusion: union of edges keyed by (type, src, dst, method); `sources` = list of
contributing sources; confidence `high` if >= 2 independent sources (S1-S4),
`medium` if 1, `curated` if only S5. Schema keeps constitution §4 invariants
(PascalCase label + `name`), plus `DEPENDS_ON` and `Endpoint` for REST.

## 4. KG validator

`agent_v2/kg/validator/`:

1. **Reference.** `reference/<system>.yaml` = S4 normal-trace topology UNION
   manual annotation from code and docs (done independently of the extractor
   output, then compared). Each disagreement gets an adjudication entry
   (edge, evidence, decision, who). Second annotator if available; Cohen's
   kappa on edge presence over the candidate pair set.
   Note: S4 is both a KG source and part of the reference; P/R/F1 is therefore
   reported (a) for the full fused KG and (b) for the fused KG without S4, which
   is the strictly independent comparison.
2. **P/R/F1** at three levels (service pair, method, datastore), per source and
   fused. P = |E_kg ∩ E_ref| / |E_kg|, R = |E_kg ∩ E_ref| / |E_ref|.
3. **Constraint checks** as Cypher assertions with expected empty results.
4. **Drift report**: declared (S1-S3) vs observed (S4) edges, both directions.
5. TODO(lit): add any method from the KG-validation literature review that
   fits (e.g., shape constraints, sampling-based accuracy estimation).

Output: `experiments/v2/kg_validation/<system>.json` + markdown.

## 5. Knowledge interface and backends

> Constraints on names, RAG chunk metadata and `kg_text`: `contracts/l0_and_interface.md` §2, §11.

Tools (same names, args and return shape in every backend):
`get_dependencies(service)`, `get_dependents(service)`,
`get_paths(source, target, max_hops)`, `get_datastores(service)`,
`describe_service(service)`.

- `kg`: parameterised Cypher; returns facts + the query text.
- `rag`: builds a query string from the tool name and args, retrieves top-k
  chunks from the vector store built over the raw artifacts S1-S3 + S5 notes
  (not over the KG), returns chunk texts with source paths anonymized.
  RDS-044 (author decision 2026-12-22): retrieval is hybrid by default
  (`hybrid_qexp_v4`): the dense ranking is fused with a BM25 ranking over the same
  chunks (identifier-aware tokenizer: whole token plus its `-`/`_`/`.`/camelCase parts,
  lowercase; k1 = 1.2, b = 0.75) by reciprocal rank fusion with constant 60; the BM25
  query appends the identifier variants of each entity name (one fixed rule: words,
  joined plain/kebab/snake/Pascal/camel/UPPER_SNAKE, plus `_ADDR`/`_HOST`/`_PORT`); the
  dense query is the unchanged template. k = 5 and a cap of 12 000 returned characters
  per call hold for every variant (`dense_v0` = previous behaviour, `hybrid_v1` = R1).
  Rules and constants: `agent_v2/knowledge/rag/lexical.py`; config in
  `config/v2/arms.yaml` (`rag.variant`, `rag.max_result_chars`).
- `kg_text`: returns the serialized relevant KG facts as text, without query
  semantics (tests "structure vs access").
- `none`: tools not registered.

Embeddings: labelled retrieval set (one gold chunk set per tool call over 40
queries generated from the reference topology), recall@5/10 for
`nomic-embed-text` vs `Qwen/Qwen3-Embedding-8B` (served at `VLLM_BASE_URL`).
Winner frozen in `config/v2/arms.yaml`.

## 6. Agents

LangGraph. Hierarchical: orchestrator (knowledge tools + `ask_metrics_agent`,
`ask_logs_agent`, `ask_traces_agent`, `verify_hypothesis`) and three evidence
agents restricted to their L0 modality. Single: one agent with knowledge +
evidence tools + `verify_hypothesis`. A final node validates the JSON
(`output/schema.json`) and enforces finalize-only-on-confirmed: if rank 1 lacks
a `CONFIRMED` verdict and budget remains, control returns to the orchestrator
with the L3 reasons; on exhaustion, emit with `validation: "unconfirmed"`.
Budget counters live in graph state and are checked before every LLM/tool
call.

## 7. L3 structural and temporal consistency

Input: hypothesis `h`, L0 anomalies and onsets, observed topology `G_obs`
(normal-window traces; edge a->b means a calls b).

```
S = services with an L0 anomaly
if h not in S: return REJECTED("no anomaly on h")
for s in S \ {h}:
    explained = s is a (transitive) caller of h in G_obs
                or s is a callee of h with anomaly onset >= onset(h)
    if not explained and onset(s) < onset(h) - tol:
        return REJECTED("earlier unexplained anomaly at s")
    if not explained: mark s as unexplained
if no caller path exists from any symptomatic entry service to h and h is not an entry service:
    return INCONCLUSIVE("h not reachable in observed topology")
return CONFIRMED(unexplained=...)   # silent callers are allowed (S7 lesson)
```

`tol` in `budgets.yaml`. Unit tests: S7-like partial failure confirmed; earlier
unrelated anomaly rejected; untraced dependency yields INCONCLUSIVE, not
REJECTED. False-rejection rate vs RCAEval GT is reported (008).

**Fallback mode for cases without traces (spec 008 RCE-041, 2026-12-16).** Used by
RE2-SS (no `traces.csv`) and by arm A9t (the L0 cache replaced by its no-traces view,
`agent_v2/evidence/no_traces.py`: trace evidence removed, onsets, anomalous set and
pre-ranking recomputed from metrics and logs). Selection is automatic and recorded
(`select_mode`, run record `l3_mode`):

```
if cache.availability.traces:            mode = trace     # the pseudocode above, unchanged
elif a declared topology G_decl exists:  mode = fallback, topology = declared
else:                                    mode = fallback, topology = none

fallback/declared: the pseudocode above with G_obs := G_decl, where
    G_decl = KG CALLS | DEPENDS_ON | USES_DB edges with >= 1 non-trace source
             (S1, S2, S3, S5; S4-only edges dropped), canonical names
    "no spans" reads "outside G_decl" (still cannot reject)
fallback/none:
    if h not in S: return REJECTED("no anomaly on h")
    return INCONCLUSIVE("no topology available")
```

Same `tol` (15 s, frozen by RCE-008). Fallback verdicts carry `mode: "fallback"` and
`topology`; trace-mode verdicts are byte-identical to RDS-051. Dev measurement on RE2-OB
dev with traces dropped: `experiments/v2/l0_dev/l3_fallback_dev.md`.

Optional interventional variant (`validation/interventional.py`): causal
skeleton = KG `CALLS`/`DEPENDS_ON`/`USES_DB` reversed to the propagation
direction; per node, regression of its metrics on its parents fitted on the
normal window; test whether `h`'s anomalous-window residual is significant
while parents are not (CIRCA-style regression-based hypothesis testing). Used
only as the optional arm.

## 8. Providers and models

`config/v2/models.yaml`:

```yaml
models:
  sonnet-4.6:      {provider: anthropic, model: claude-sonnet-4-6, temperature: 0}
  gpt-oss-120b:    {provider: openai_compat, base_url_env: VLLM_BASE_URL, model: openai/gpt-oss-120b, temperature: 0}
  qwen3.8-27b:     {provider: openai_compat, base_url_env: VLLM_BASE_URL, model: Qwen/Qwen3.8-27B, temperature: 0}
  mistral-small-4: {provider: openai_compat, base_url_env: VLLM_BASE_URL, model: mistralai/Mistral-Small-4-119B-2603, temperature: 0}
  gemini:          {provider: google, model: TODO, enabled: false}   # needs purchased tokens
embeddings:
  qwen3-embedding-8b: {provider: openai_compat, base_url_env: VLLM_BASE_URL, model: Qwen/Qwen3-Embedding-8B}
  nomic-embed-text:   {provider: ollama, model: nomic-embed-text}
```

Run metadata: `/v1/models` entry, `/version` of vLLM if exposed, quantization
and tool parser (from the endpoint operator; recorded in `models.yaml` notes if
not queryable). Admission gate: 10 tool-calling prompts + 10 schema prompts;
pass threshold 90% each.

## 9. Perturbation, baselines, reporting

- **Perturbation.** `rename_map.py` builds neutral and plausible maps per
  system; `apply.py` rewrites KG build inputs, RAG corpus, L0 cache (metric
  names, log lines, span service names) and prompts; scoring maps back.
  `leak_test.py` scans every model input (prompts, tool results) for original
  names (case-insensitive, token and substring with word boundaries); any hit
  aborts the run.
- **Classical baselines.** Wrap the RCAEval implementations; same window; output
  converted to the v2 schema (ranking only).
- **Simple harness.** Single ReAct agent, generic tools (`list_services`,
  `get_l0_summary`, `query_metrics`, `query_logs`, `query_traces`), minimal
  prompt, same budget, no KG/RAG/L3.
- **Contemporary agent.** Check code availability of OpenRCA and
  Flow-of-Action; adapt the one that runs; if none, record why.
- **Reporting.** `macros.py` reads `experiments/v2/results/*.json`, emits
  `\newcommand{\<Name>}{<value>}` with a comment line
  `% src=<file> commit=<sha> sha256=<hash>`, and `.tex` tables.

## 10. Traceability to review objections

| Objection | Addressed by |
|---|---|
| C1 comparison does not isolate the KG | FR1, FR6, CA1, CA11, CA15; 2x2 factorial (008) |
| C2 KG is memory and oracle | GT from RCAEval injections (008); L3 against observed topology; FR9, CA2 |
| C3 extraction assumptions | FR7, FR8, CA2, CA3 |
| C4 pseudo-replication | 008 statistics (unit = case, cluster bootstrap, model as factor) |
| C5 healthy-control false positives | `status` field; 008 healthy windows |
| C6 LLM in evaluation chain | FR5, CA8, CA9; 008 metrics |
| C7 inflated counterfactual | FR4, FR13, CA5, CA6, CA7 |
| C8 absolute claims | writing rules in the docs repo (no absolutes; numbers via macros) |
| C9 weak baseline / SOTA | FR12, FR14, CA11, CA12; SOTA matrix (docs repo) |
| C10 one system, one LLM | FR10, FR11, CA10; three systems (008) |
| C11 perturbation leaks, non-significance != equivalence | FR15, CA13; TOST (008) |
| C12 references and editorial remnants | docs repo (TFG v2 / paper v2 rewrite) |
| R1 monorepo, drift, cost, verifiability | FR9.3, CA4, CA15; Sock Shop as poly-repo case (verify); anonymized artifact with DOI at submission (008) |
| R2.5 AIOps vs Semantic Web | positioning section |
| R3.1 traceable numbers | FR16, CA14 |
