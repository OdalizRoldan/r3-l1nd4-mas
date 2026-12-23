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
- [x] **RDS-042** Labelled retrieval set; nomic vs Qwen3-Embedding-8B
  recall@5/10; freeze winner.
  `agent_v2/knowledge/rag/retrieval_eval.py` (2026-12-11): 37 tool-call queries (OB 17, TT 20,
  all five tools; seeded sample of KG-derived candidates, rule fixed before running), gold =
  chunks covering the S1-S3 evidence of the answering KG edges; built from topology, not
  cases (no split leakage). Overall recall@5 / recall@10 / hit@5: nomic 0.264 / 0.307 /
  0.432, Qwen3-Embedding-8B 0.421 / 0.647 / 0.730. Winner `qwen3-embedding-8b`, frozen in
  `config/v2/arms.yaml` (k = 5). Weakest tools for both: `get_dependents`, `get_paths`.
  `experiments/v2/rag/retrieval_eval.{json,md}`, `tests/v2/test_retrieval_eval.py`.
- [~] **RDS-044** Code-aware hybrid RAG (R1 + R4; author decision 2026-12-22, before the
  preregistration freeze; survey of code-retrieval techniques in the paper worktree).
  R1: BM25 over the same chunks with an identifier-aware tokenizer, fused with the dense
  ranking by RRF (constant 60, fixed in advance); R4: deterministic identifier-variant
  expansion of entity names in the lexical query; no LLM, no KG-derived content. Variants
  `dense_v0` (RDS-042 behaviour), `hybrid_v1` (R1), `hybrid_qexp_v4` (R1+R4, default for
  every arm using RAG); k = 5 and a cap of 12 000 returned characters per call for all;
  per-case `knowledge_results` (characters, chars/4 token estimate) in the runner record.
  Decision rule written before the rerun (preregistration note 2026-12-22): adopt R1+R4;
  report recall@5/10 per tool of V0/V1/V4 as descriptive evidence; no tuning.
  **Progress (2026-12-22):** `agent_v2/knowledge/rag/lexical.py`, `backends/rag.py`
  (variants, cap, call log), `retrieval_eval.py --variants` (query-vector cache, offline
  mode), `perturbation/gate.py` (BM25 vocabulary and expansion in the knowledge surface),
  `runner.py`, `config/v2/arms.yaml`; `tests/v2/test_rag_hybrid.py`. BM25 records
  `experiments/v2/rag/[neutral/]<sys>/bm25.json`. Lexical-only diagnostics (no embedding
  needed) in `experiments/v2/rag/retrieval_eval_rds044_lexical.{json,md}`.
  Pending: (1) the V0/V1/V4 rerun needs the query embeddings of the 37 queries from the
  Qwen3-Embedding-8B endpoint (`VLLM_BASE_URL` was not set on 2026-12-22); one run of
  `retrieval_eval --variants dense_v0 hybrid_v1 hybrid_qexp_v4 bm25_v1 bm25_qexp_v4`
  caches them; (2) the leak gate now finds original names in the BM25 vocabulary of both
  neutral corpora (identifiers that glue a name to another word, e.g. `frontendServer`,
  `convertCurrency`, `OrderServiceImpl`, `AuthDto`), which the whole-token text gate does
  not catch in the chunk text either; perturbed runs of the hybrid variants are blocked
  until the rename rule is extended (author decision; needs re-embedding the neutral
  indexes).
  **Update (2026-12-23):** rename rule extended (Rewriter pass 3, word runs inside
  identifiers; spec 008 RCE-025 note): freshly renamed corpora give 0 gate hits for OB and
  TT. Still pending: re-embedding the neutral indexes and reloading the TT neutral stack.
- [x] **RDS-043** Test: prompts and tool schemas identical across backends.
  **Done (2026-12-11):** `tests/v2/test_single_agent.py`: system prompts of kg, rag, kg_text
  and none are identical once the knowledge block is removed (kg and rag fully identical);
  tool schemas identical (kg = rag = TOOL_SPECS, the same evidence and L3 tools for all);
  no prompt or tool description names a system, a backend or a service.

## M5 — Agents, L3, output → CA5, CA7, CA8, CA9, CA15

- [~] **RDS-050** JSON Schema + validator; `format_failure` logging.
  **Progress (2026-12-10):** validator and closed-set scorer in
  `agent_v2/scoring/closed_set.py` (no folding, no repair, back-map for perturbed
  runs, primary and answered views, chance over the closed set); logging of
  `format_failure` waits for the runner.
  **Done (2026-12-11):** the graph's final node parses the reply strictly (`json.loads`,
  no fence stripping, no repair, the model is not asked to fix it) and validates it with
  `closed_set.validate`; `agent_v2/runner.py` records every outcome (scored, abstain,
  no_incident, format_failure with its reasons, error) per case in `cases.jsonl`.
- [x] **RDS-051** L3 consistency per plan §7 with unit tests (S7-like case):
  `agent_v2/validation/consistency.py`, `tests/v2/test_l3_consistency.py`.
  **Status (2026-12-16):** fallback mode for cases without traces added for spec 008
  RCE-041 (plan §7 "Fallback mode", declared topology from the KG, automatic and recorded
  selection); trace mode unchanged. Unblocks A9t (RDS-052 note). `tests/v2/test_l3_fallback.py`.
- [x] **RDS-052** Hierarchical graph (orchestrator + 3 evidence agents).
  `agent_v2/agents/hierarchical.py` (2026-12-11): orchestrator = single-agent graph with
  knowledge tools + `ask_{metrics,logs,traces}_agent` + `verify_hypothesis` (no direct
  evidence tool); evidence agents restricted to one L0 modality (no onsets or pre-ranking,
  which mix modalities), free-text findings with evidence ids; one shared budget counter set,
  sub-agents never take the orchestrator's last LLM call, `max_subagent_llm_calls` per
  delegation (provisional, RCE-011); final node unchanged. Arms A2, A4, A5, A6, A7 in
  `config/v2/arms.yaml`; A9t waits for how L3 works without traces (RCE-041). Parity test
  extended (orchestrator prompt = single prompt with one sentence replaced). Smoke on 3 RE2-OB
  dev cases x {A2, A4}, gpt-oss-120b: `experiments/v2/runs/smoke3-A{2,4}-gptoss/`.
  `tests/v2/test_hierarchical_agent.py`.
  **Amended (2026-12-16, option C):** the orchestrator's case input no longer carries the L0
  evidence (contract §3 amendment); it reaches evidence only through the evidence agents.
  Delegation rose from 0.6-1.0 to 3.2-3.3 per case on OB dev (rce011_log.md, iteration 4);
  `max_llm_calls` raised to 30 for all arms because the hierarchical arms hit 20 in 6-14/30.
- [x] **RDS-053** Single-agent graph.
  **Done (2026-12-11):** `agent_v2/agents/single.py` (LangGraph: agent, tools, finalize),
  `evidence_tools.py` (L0 evidence per entity, observed topology, `verify_hypothesis`),
  `prompts.py` (one template, knowledge block per backend; case input per contract §3);
  arms A1, A3 and dev-only variants in `config/v2/arms.yaml`; runner `agent_v2/runner.py`
  (resumable, dev split only unless `--allow-test`). Offline tests with a scripted model;
  live smoke on 3 RE2-OB dev cases with gpt-oss-120b (no numbers reported: not a result).
- [x] **RDS-054** Finalize-only-on-confirmed node + budgets in graph state.
  **Done (2026-12-11):** the finalize node runs L3 on rank 1 in code; not CONFIRMED and
  budget left -> back to the agent with the L3 reason (at most `max_l3_rounds`); else the
  ranking is emitted with `validation: unconfirmed`. Counters (LLM calls, tool calls,
  input/output tokens, wall clock) live in graph state and are checked before every LLM
  and tool call; the last allowed call goes without tools. Budget values in
  `config/v2/arms.yaml` are PROVISIONAL, to be calibrated in RCE-011.
- [x] **RDS-055** Test asserting scoring modules import no LLM client.
  `tests/v2/test_closed_set_scoring.py::TestNoLLMInScoring`.
- [ ] **RDS-056** (optional) Interventional CIRCA-style variant.

## M6 — Baselines and perturbation → CA12, CA13

- [x] **RDS-060** RCAEval classical baselines wrapper -> v2 schema.
  **Status (2026-12-11):** `agent_v2/baselines/rcaeval_classical.py`,
  `rcaeval_trace_adapter.py`, `rcaeval_main_resume.py`, `run_queue.py` write
  `experiments/v2/baselines/<dataset>/<method>.json` keyed by opaque case id; runs are
  tracked in 008 RCE-006.
- [x] **RDS-061** Simple-harness agent.
  **Status (2026-12-15):** `agent_v2/baselines/simple_harness.py`, arm `B2` in
  `config/v2/arms.yaml` (`architecture: simple_harness, knowledge: none, l3: false,
  raw_tables: true`), registered in the runner (`--data-root` needed). It reuses the
  single-agent graph (same case input, budgets and their accounting, tool-free last call,
  strict JSON finalize, leak gate) with `with_l3=False`, a minimal prompt (no knowledge or
  validation paragraph; the answer paragraph is the single-agent one verbatim) and the
  generic tools of plan §9: `list_services`, `get_l0_summary` and `query_metrics` /
  `query_logs` / `query_traces` over the case's raw RCAEval tables cut to the L0 window,
  times relative to time 0, output capped per call. Reading of FR14 taken: "L0 evidence
  and raw tables" means both; `raw_tables: false` gives the L0-only variant if that
  reading is changed. Not in the perturbation set (raw tables are not renamed by
  `apply.py`). Tests: `tests/v2/test_simple_harness.py`. Smoke on the 3 OB dev cases of
  `smoke2-*` with gpt-oss-120b: `experiments/v2/runs/smoke-B2-gptoss` (development run,
  not a result).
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
- [x] **RDS-064** Leak test as hard gate in the runner.
  **Note (2026-12-11):** the rename gate functions exist (`agent_v2/perturbation/apply.py`,
  RDS-063); wiring them into the runner lands with the single-agent runner (PR #43).
  **Progress (2026-12-10):** rename-leak tokens derived from the KG export (services,
  datastores, gRPC methods, REST service segments, `hipstershop`) and
  `assert_no_rename_leak`; wiring as a gate waits for the runner.
  **Progress (2026-12-11):** label gate wired: every text that reaches the model (system
  prompt, case input, tool results, control messages) passes `assert_no_leak`; a hit
  stops the case before the model sees it (`error`, tested). The rename gate needs the
  rename maps (RDS-063): `--rename-map` is refused until then.
  **Status (2026-12-15):** done. `runner --perturbation neutral` loads the versioned map per
  system (`agent_v2/perturbation/gate.py`, `Perturbation.load`: manifest sha256 and KG
  export sha256 checked) and runs on the renamed L0 entry, renamed backend (kg_text, rag on
  `cache/neutral/`, kg on a separate stack via `--perturbed-kg-uri`, none) and renamed
  candidates; replies are validated through `back_map` (scorer unchanged). Before the first
  LLM call a preflight scans every channel (system prompt, case input, tool specs, control
  messages, whole L0 entry, backend surface: kg_text context, entity names, every RAG chunk,
  a node/edge dump of the bound Memgraph stack); during the run the guard checks every
  model-visible text, tool results included, against label plus original-name tokens. A
  hit records the case as `error` (`leak gate: rename leak in channel ...`). The gate is on
  by default; `--disable-rename-leak-gate REASON` is the only way off (printed, in
  `run.json` and in every record, part of the config hash, refused on the test split).
  `tests/v2/test_leak_gate.py` (clean renamed case per backend, a leak per channel,
  runtime tool-result leak, disabled flag, unperturbed condition unchanged).

## M7 — Reporting → CA14

- [x] **RDS-070** `macros.py` with provenance comments; `--out` to the docs repo.
  **Done:** a fixture JSON produces macros and a table that compile in LaTeX.
  **Status (2026-12-16):** `agent_v2/reporting/macros.py` reads run directories
  (`run.json` + `cases.jsonl`) and the case registry; it writes
  `\genres@set{res-<split>-<arm>-<model>[-p<level>]-<metric>-<ds>-<sys>}{value}`, each
  preceded by `% <path> | <key> | <commit> | sha256:<hash>` lines (the docs-repo
  convention, read through `\NUM{}`), plus a booktabs tabular of `\NUM{}` cells. Case is
  the unit: repetitions are averaged per case before averaging over cases; the model is a
  factor. Refuses the test split without `--allow-test`, cases outside the declared split,
  config-hash differences within an arm, unbalanced repetitions, uncommitted sources
  without `--allow-dirty` (both flags recorded in the header) and overwriting files it did
  not write. `tests/v2/test_reporting_macros.py` (24 tests: golden macros/table from a
  synthetic fixture, worked-out case-level values, provenance hashes, duplicate names,
  refusals, CLI writes only its files, pdflatex compile in three load orders with the
  baseline preamble and a LaTeX duplicate-name error; LaTeX tests skip without
  pdflatex). The results JSON of RCE-050 (`experiments/v2/results/`) is not read yet: its
  format is not defined.

## M8 — Freeze

- [ ] **RDS-080** End-to-end smoke on 3 dev cases per arm and model; tag
  `v2.0-redesign-dev-freeze` (user creates the tag).
