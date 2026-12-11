# Tasks — 007 · System redesign v2

> **Source of truth** for this feature's tasks. ID = `RDS-NNN`. Each task has a
> verifiable **Done**. Governed by `spec.md` / `plan.md`.

**Legend:** `[ ]` pending · `[~]` in progress · `[x]` done · `[!]` blocked.

---

## M0 — Groundwork → CA16, CA17

- [ ] **RDS-001** Apply the constitution amendment (spec "Constitution
  amendment"), dated, v1 sections kept as history.
  **Done:** amendment entry at the foot of `specs/constitution.md`; user approved.
- [ ] **RDS-002** Create layout of plan §1 (empty packages, `config/v2/`,
  `experiments/v2/`, `tests/v2/`), add `data/` to `.gitignore`, README line in
  each v1 folder.
  **Done:** `git status` shows only new paths and README additions.
- [ ] **RDS-003** v1 integrity test: checksums of frozen `experiments/*.json`
  and node/edge counts on 7687 (73/85) and 7688 (67/77).
  **Done:** `uv run pytest tests/v2/test_v1_frozen.py` passes; in CI the
  Memgraph part is skipped.
- [ ] **RDS-004** Memgraph stacks 7689/7690/7691 (Lab 3002-3004) with own
  volumes; CLAUDE.md table updated.
  **Done:** each stack up with 0 nodes; 7687/7688 counts unchanged.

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

- [ ] **RDS-020** Case loader for RCAEval formats (after 008 RCE-002 schema
  inspection); opaque case ids; no paths reach the LLM.
- [ ] **RDS-021** Metrics anomalies (robust z, first crossing).
- [ ] **RDS-022** drain3 log templates, normal vs anomalous counts.
- [ ] **RDS-023** Trace topology + per-edge stats + disappearing edges.
- [ ] **RDS-024** Onsets, evidence-only pre-ranking (L0-only arm), evidence ids,
  cache with sha256.
  **Done (M2):** tests on 3 fixture cases; cache files identical across two runs.

## M3 — KG multi-source and validator → CA2, CA3, CA4

- [ ] **RDS-030** Pin source versions matching RCAEval deployments (OB
  upstream, Sock Shop, Train Ticket); record SHAs. Verify whether Sock Shop
  upstream is one repo per service (R1 poly-repo case).
- [ ] **RDS-031** S1 config extractor (reuse 003/005 logic in `agent_v2/kg/`).
- [ ] **RDS-032** S2 tree-sitter extractors (Go, Python, Node.js, Java, C#).
- [ ] **RDS-033** S3 contracts (proto, OpenAPI). S4 traces. S5 curated YAML
  with mandatory justification.
- [ ] **RDS-034** Fusion with `sources`, `rule`, confidence; rules table doc.
- [ ] **RDS-035** Manual reference annotation per system, done before looking
  at the fused output; adjudication log; second annotator if available.
- [ ] **RDS-036** Validator: P/R/F1 (with and without S4), constraint
  assertions, drift report.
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
- [ ] **RDS-052** Hierarchical graph (orchestrator + 3 evidence agents).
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

- [ ] **RDS-060** RCAEval classical baselines wrapper -> v2 schema.
- [ ] **RDS-061** Simple-harness agent.
- [ ] **RDS-062** Check OpenRCA / Flow-of-Action code; adapt one or record why not.
- [ ] **RDS-063** Rename maps (neutral, plausible), apply to all channels,
  back-mapping.
- [~] **RDS-064** Leak test as hard gate in the runner.
  **Progress (2026-12-10):** rename-leak tokens derived from the KG export (services,
  datastores, gRPC methods, REST service segments, `hipstershop`) and
  `assert_no_rename_leak`; wiring as a gate waits for the runner.
  **Progress (2026-12-11):** label gate wired: every text that reaches the model (system
  prompt, case input, tool results, control messages) passes `assert_no_leak`; a hit
  stops the case before the model sees it (`error`, tested). The rename gate needs the
  rename maps (RDS-063): `--rename-map` is refused until then.

## M7 — Reporting → CA14

- [ ] **RDS-070** `macros.py` with provenance comments; `--out` to the docs repo.
  **Done:** a fixture JSON produces macros and a table that compile in LaTeX.

## M8 — Freeze

- [ ] **RDS-080** End-to-end smoke on 3 dev cases per arm and model; tag
  `v2.0-redesign-dev-freeze` (user creates the tag).
