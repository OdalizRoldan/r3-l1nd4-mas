# Tasks — 007 · System redesign v2

> **Source of truth** for this feature's tasks. ID = `RDS-NNN`. Each task has a
> verifiable **Done**. Governed by `spec.md` / `plan.md`.

**Legend:** `[ ]` pending · `[~]` in progress · `[x]` done · `[!]` blocked.

---

## M0 — Groundwork → CA16, CA17

- [ ] **RDS-001** Apply the constitution amendment (spec "Constitution
  amendment"), dated, v1 sections kept as history.
  **Done:** amendment entry at the foot of `specs/constitution.md`; user approved.
- [~] **RDS-002** Create layout of plan §1 (empty packages, `config/v2/`,
  `experiments/v2/`, `tests/v2/`), add `data/` to `.gitignore`, README line in
  each v1 folder.
  **Done:** `git status` shows only new paths and README additions.
  **Status (2026-12-11):** `agent_v2/`, `config/v2/`, `experiments/v2/` and `tests/v2/`
  exist and `/data/` is in `.gitignore`; no v1-folder README line pointing to v2 was found
  (`agent/README.md`, `experiments/README.md`).
- [ ] **RDS-003** v1 integrity test: checksums of frozen `experiments/*.json`
  and node/edge counts on 7687 (73/85) and 7688 (67/77).
  **Done:** `uv run pytest tests/v2/test_v1_frozen.py` passes; in CI the
  Memgraph part is skipped.
- [~] **RDS-004** Memgraph stacks 7689/7690/7691 (Lab 3002-3004) with own
  volumes; CLAUDE.md table updated.
  **Done:** each stack up with 0 nodes; 7687/7688 counts unchanged.
  **Status (2026-12-11):** `infrastructure/memgraph-rcaeval-ob/` (7689/3002) and
  `infrastructure/memgraph-rcaeval-tt/` (7691/3004) exist and are in the CLAUDE.md table;
  7690/3003 is only reserved for RE2-SS (comment in the TT compose file), no stack yet.

## M1 — Providers and models → CA10

- [x] **RDS-010** `agent_v2/providers/` with anthropic and openai_compat
  (`VLLM_BASE_URL` from `.env`); `config/v2/models.yaml` per plan §8;
  `.env.example` updated (no real URL).
  **Done:** offline unit tests with mocked clients pass.
  **Status (2026-12-11):** `agent_v2/providers/` (`base.py`: one `Provider` over
  `ChatAnthropic` / `ChatOpenAI`, temperature 0, `chat()` returns text, tool calls and token
  usage; `describe()` records the `/v1/models` entry and upstream model id, never the endpoint
  or backend address; retries for tunnel drops), `config/v2/models.yaml` (plan §8 plus
  `apertus-70b` as candidate), `.env.example` with an empty `VLLM_BASE_URL`;
  `tests/v2/test_providers.py` (offline). The endpoint is a LiteLLM proxy in front of vLLM.
- [~] **RDS-011** Admission gate script; run on the four selected models;
  record vLLM version, quantization, tool parser.
  **Done:** `experiments/v2/model_admission.json` with pass/fail per model.
  **Status (2026-12-11):** `agent_v2/providers/admission.py` (10 tool-calling + 10
  schema prompts, synthetic names, strict JSON; 90% each). Admitted: gpt-oss-120b,
  Qwen3.8-27B, Mistral-Small-4 (100% / 100% each). Not admitted: Apertus-70B (server has no
  tool parser for it: HTTP 400 on every tool call; schema replies fenced). Pending: Sonnet 4.6
  (billed, needs the author's approval); vLLM version and tool parser not exposed by the
  proxy (`unknown`, to be filled by the endpoint operator). `experiments/v2/model_admission.{json,md}`.
  **Decision (2026-12-11):** no Anthropic API budget for now; development and smoke runs use
  the admitted open models only. The Sonnet 4.6 gate is deferred until tokens are purchased
  (expected end of the week or the next one).
- [ ] **RDS-012** (optional, blocked on tokens) Google provider.
  **Done:** gate passed or recorded as deferred.

## M2 — L0 evidence → FR2

- [x] **RDS-020** Case loader for RCAEval formats (after 008 RCE-002 schema
  inspection); opaque case ids; no paths reach the LLM.
  **Status (2026-12-11):** `agent_v2/data/rcaeval.py` (loader), opaque ids from
  `agent_v2/data/registry.py`, label/path leak check in `agent_v2/perturbation/leak_test.py`;
  merged with L0 in PR #29.
- [x] **RDS-021** Metrics anomalies (robust z, first crossing).
  **Status (2026-12-11):** `agent_v2/evidence/metrics.py`; tests in
  `tests/v2/test_evidence_l0.py` (onset, first crossing, short spike, flat window).
- [x] **RDS-022** drain3 log templates, normal vs anomalous counts.
  **Status (2026-12-11):** `agent_v2/evidence/logs.py`; new-template onset and
  order-invariance tests in `tests/v2/test_evidence_l0.py`.
- [x] **RDS-023** Trace topology + per-edge stats + disappearing edges.
  **Status (2026-12-11):** `agent_v2/evidence/traces.py`; disappearing-edge test in
  `tests/v2/test_evidence_l0.py`.
- [x] **RDS-024** Onsets, evidence-only pre-ranking (L0-only arm), evidence ids,
  cache with sha256.
  **Done (M2):** tests on 3 fixture cases; cache files identical across two runs.
  **Status (2026-12-11):** `agent_v2/evidence/cache.py` (sha256, prerank, evidence ids)
  and `test_cache_is_deterministic_leak_free_and_ranked` in `tests/v2/test_evidence_l0.py`
  (synthetic fixtures). Threshold tuning on dev in `experiments/v2/l0_dev/tuning.md`; the
  full RE2 cache build is tracked in 008 RCE-004/RCE-004b.

## M3 — KG multi-source and validator → CA2, CA3, CA4

- [~] **RDS-030** Pin source versions matching RCAEval deployments (OB
  upstream, Sock Shop, Train Ticket); record SHAs. Verify whether Sock Shop
  upstream is one repo per service (R1 poly-repo case).
  **Status (2026-12-11):** OB pinned at `d138db5` (`config/v2/profiles/ob_upstream.yaml`)
  and Train Ticket at `56b95d7` (`config/v2/profiles/tt_v010.yaml`); Sock Shop not pinned
  and the poly-repo check is not recorded.
- [x] **RDS-031** S1 config extractor (reuse 003/005 logic in `agent_v2/kg/`).
  **Status (2026-12-11):** `agent_v2/kg/sources/s1_config.py`, used for the OB and TT
  KGs (`experiments/v2/kg/{ob,tt}/`).
- [x] **RDS-032** S2 tree-sitter extractors (Go, Python, Node.js, Java, C#).
  **Status (2026-12-11):** `agent_v2/kg/sources/s2_code.py` (node-kind table for go,
  python, csharp, java, javascript) and `agent_v2/kg/sources/rest.py` (Java/Python REST
  clients); tests in `tests/v2/test_kg_v2.py`, `tests/v2/test_kg_v2_tt.py`.
- [x] **RDS-033** S3 contracts (proto, OpenAPI). S4 traces. S5 curated YAML
  with mandatory justification.
  **Status (2026-12-11):** `agent_v2/kg/sources/s3_contract.py` (proto for OB, Spring
  controllers for TT; no OpenAPI file parser, none needed by OB/TT),
  `s4_traces.py`, `s5_curated.py` (rejects entries without `justification`).
- [x] **RDS-034** Fusion with `sources`, `rule`, confidence; rules table doc.
  **Status (2026-12-11):** `agent_v2/kg/fusion.py` and rules table `agent_v2/kg/RULES.md`.
- [~] **RDS-035** Manual reference annotation per system, done before looking
  at the fused output; adjudication log; second annotator if available.
  **Status (2026-12-11):** references and adjudication logs for OB and TT in
  `agent_v2/kg/validator/reference/` (`ob.yaml`, `ob_a2.yaml`, `tt.yaml`, `tt_a2.yaml`,
  `*_annotator_adjudication.yaml`); the human files exist only as templates
  (`ob_human_TEMPLATE.yaml`, `tt_human_TEMPLATE.yaml`) and the TT human audit is pending
  (008 RCE-009); Sock Shop not started.
- [x] **RDS-036** Validator: P/R/F1 (with and without S4), constraint
  assertions, drift report.
  **Status (2026-12-11):** `agent_v2/kg/validator/{validate,constraints,report}.py`;
  reports `experiments/v2/kg_validation/ob.{json,md}` and `tt.{json,md}`.
- [ ] **RDS-037** TODO(lit): integrate applicable methods from the
  KG-validation literature review.
  **Done (M3):** `experiments/v2/kg_validation/<system>.{json,md}` for OB first.

## M4 — Knowledge interface → CA1, CA11

- [x] **RDS-040** Interface + `kg`, `kg_text`, `none` backends.
  `agent_v2/knowledge/` (2026-12-10): five tools with one spec, canonical names (services
  = k8s name, datastores = L0 metric entity, bijection tested), no fuzzy matching; `kg`
  cites its Cypher and is checked against the KG export on Memgraph 7689; `kg_text` =
  whole KG as text (OB ~1.8k chars, TT ~31k chars); `none` = no tools, no context.
  `tests/v2/test_knowledge_interface.py`.
- [x] **RDS-041** RAG corpus over raw artifacts + `rag` backend.
  `agent_v2/knowledge/rag/` + `backends/rag.py` (2026-12-10): corpus = the KG's own inputs
  (S1 config, S2 code as enumerated by the S2 extractor, S3 contracts, S5 curated file;
  no S4), sha256-checked against the KG build; 60-line chunks, 15 overlap, path header;
  exact cosine search (deterministic); one query per tool call from a fixed template that
  names no system; same argument errors as `kg`. Indexes built with both RDS-042
  candidates: OB 52 files / 146 chunks, TT 551 files / 909 chunks
  (`experiments/v2/rag/<sys>/index_<embedder>.json`; vectors in the unversioned cache).
  `tests/v2/test_rag_backend.py`. vLLM endpoint on 2026-12-10: Qwen3-Embedding-8B,
  Mistral-Small-4 and Qwen3.8-27B answer; gpt-oss-120b returns 500 (backend down).
- [ ] **RDS-042** Labelled retrieval set; nomic vs Qwen3-Embedding-8B
  recall@5/10; freeze winner.
- [ ] **RDS-043** Test: prompts and tool schemas identical across backends.

## M5 — Agents, L3, output → CA5, CA7, CA8, CA9, CA15

- [~] **RDS-050** JSON Schema + validator; `format_failure` logging.
  **Progress (2026-12-10):** validator and closed-set scorer in
  `agent_v2/scoring/closed_set.py` (no folding, no repair, back-map for perturbed
  runs, primary and answered views, chance over the closed set); logging of
  `format_failure` waits for the runner.
- [x] **RDS-051** L3 consistency per plan §7 with unit tests (S7-like case):
  `agent_v2/validation/consistency.py`, `tests/v2/test_l3_consistency.py`.
- [ ] **RDS-052** Hierarchical graph (orchestrator + 3 evidence agents).
- [ ] **RDS-053** Single-agent graph.
- [ ] **RDS-054** Finalize-only-on-confirmed node + budgets in graph state.
- [x] **RDS-055** Test asserting scoring modules import no LLM client.
  `tests/v2/test_closed_set_scoring.py::TestNoLLMInScoring`.
- [ ] **RDS-056** (optional) Interventional CIRCA-style variant.

## M6 — Baselines and perturbation → CA12, CA13

- [x] **RDS-060** RCAEval classical baselines wrapper -> v2 schema.
  **Status (2026-12-11):** `agent_v2/baselines/rcaeval_classical.py`,
  `rcaeval_trace_adapter.py`, `rcaeval_main_resume.py`, `run_queue.py` write
  `experiments/v2/baselines/<dataset>/<method>.json` keyed by opaque case id; runs are
  tracked in 008 RCE-006.
- [ ] **RDS-061** Simple-harness agent.
- [ ] **RDS-062** Check OpenRCA / Flow-of-Action code; adapt one or record why not.
- [x] **RDS-063** Rename maps (neutral, plausible), apply to all channels,
  back-mapping.
  **Status (2026-12-11):** back-mapping exists in the scorer (`back_map` in
  `agent_v2/scoring/closed_set.py`); no rename maps and no channel rewriting found.
  **Done (2026-12-11):** neutral level only (spec 008 revision 2026-12-09).
  `agent_v2/perturbation/rename_map.py`: deterministic map per system from the KG export
  (svc/store/client/op/route/pkg tokens, sha256-seeded order, not alphabetical), every
  `rename_tokens` entry covered; maps in `experiments/v2/perturbation/{ob,tt}_neutral.json`
  (OB 41 tokens, TT 166) with sha256 in `manifest.json`. `apply.py`: renamed KG (kg_text,
  EntityNames, Cypher for a separate stack; never 7689/7691), RAG chunks and a re-embedded
  index under `cache/neutral/`, L0 cache entries, prompts/case inputs; each artifact passes
  the rename leak gate. Backends accept an injected renamed KG and candidate set.
  Checked on the real OB/TT RAG chunks and 5 real L0 dev entries (gate passes).
  `tests/v2/test_rename.py`.
- [~] **RDS-064** Leak test as hard gate in the runner.
  **Note (2026-12-11):** the rename gate functions exist (`agent_v2/perturbation/apply.py`,
  RDS-063); wiring them into the runner lands with the single-agent runner (PR #43).
  **Progress (2026-12-10):** rename-leak tokens derived from the KG export (services,
  datastores, gRPC methods, REST service segments, `hipstershop`) and
  `assert_no_rename_leak`; wiring as a gate waits for the runner.

## M7 — Reporting → CA14

- [ ] **RDS-070** `macros.py` with provenance comments; `--out` to the docs repo.
  **Done:** a fixture JSON produces macros and a table that compile in LaTeX.

## M8 — Freeze

- [ ] **RDS-080** End-to-end smoke on 3 dev cases per arm and model; tag
  `v2.0-redesign-dev-freeze` (user creates the tag).
