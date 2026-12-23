# Spec — 007 · System redesign v2 (MAS-KG vs MAS-RAG, same architecture)

> **WHAT** and **WHY**, without the HOW (`plan.md`). Governed by
> `specs/constitution.md`, which this feature proposes to amend (section
> "Constitution amendment"). The v1 system (tag `v1.0-online-boutique`) and all
> its frozen artifacts stay untouched; v2 lives in new packages and folders.
> Evaluation protocol on RCAEval: `specs/008-rcaeval-evaluation/`.
> Status: proposed (25-11-26).

**Naming.** "v2" is already used twice in this repo: the historical Online
Boutique "benchmark v2" (spec 004) and the "MAS-KG version 2" portability
milestone (`docs/mas-v2.md`, spec 005). In this spec, **"v2 redesign"** means
the architecture and evaluation redesign that answers review round 1. Release
tags for it use the prefix `v2.0-redesign-*`.

## Purpose (WHY)

Review round 1 (TFG reviewer and KGSWC reviewers, 28-09-26; objections C1-C12,
R1, R2.5, R3.1, recorded in the local `docs/informe_revision1.md`) showed that the
v1 comparison does not isolate the knowledge substrate:

- The RAG baseline and the MAS differed in architecture, tools and information
  channels, not only in the substrate (C1). Part of the large v1 gap came from
  the RAG arm having no topology source at all.
- The KG was both the system's memory and the evaluation oracle (C2); its
  extraction rules were not validated against an independent reference (C3).
- Repetitions at T=0 and several queries per scenario were analysed as
  independent observations (C4).
- An LLM judge and an LLM claim extractor sat inside the evaluation chain (C6).
- Layer 3 was called "counterfactual" but is a reachability consistency check
  (C7), and it rejected the correct cause in S7 (partial failure).
- One system, one LLM, a weak baseline, and leaky perturbation (C9, C10, C11).

v2 rebuilds the system so that **the only difference between the two main arms
is the knowledge backend behind the same tool interface**, evaluates without
any LLM in the scoring chain, and validates the KG against an independent
reference. The expected outcome is an honest effect size. A small KG advantage
on Online Boutique is an acceptable, publishable finding; the pre-registered
hypotheses (below) state where a larger advantage is expected.

## Positioning (R2.5)

The work is positioned as **AIOps / LLM-agent RCA for microservices**. The
"ontology" contribution of v1 is downscaled to a typed property-graph schema
with provenance; no Semantic Web claims.

## Capability (WHAT)

A hierarchical multi-agent RCA system that, given an incident window of
telemetry (metrics, logs, traces) from a microservice system, returns a
structured, machine-verifiable diagnosis, with a swappable knowledge backend
(KG | RAG | KG-as-text | none), plus a multi-source KG builder with per-edge
provenance and a KG validator.

## Architecture v2

| Layer | Component | LLM | Notes |
|---|---|---|---|
| L0 | Shared deterministic evidence | no | Metric anomalies (pre/post window), log templates (drain3) with pre/post counts, per-edge trace latency/error stats, onset times, observed call topology, evidence-only candidate pre-ranking. Every item carries a stable `evidence_id`. Same cache for every arm. |
| L1 | Orchestrator = knowledge agent | yes | Owns the knowledge tools. Backend selected by config: `kg` (Cypher on Memgraph), `rag` (vector retrieval over the raw source artifacts the KG was built from), `kg_text` (serialized KG returned as text), `none` (knowledge tools absent). Same tool names and signatures for every backend. |
| L2 | Evidence agents: metrics, logs, traces | yes | Read only L0 evidence for their modality. **No KG/RAG access.** |
| L3 | Structural and temporal consistency validation | no | Checks a hypothesis against the **trace-observed** topology and L0 onset times, not against the KG. Verdict `CONFIRMED / REJECTED / INCONCLUSIVE` with reasons. |
| Out | Structured diagnosis | no | JSON schema (below), validated in code. |

Removed from v1: the persistence specialist and the working-memory `Finding`
store together with the "no memory" ablation. They did not pay for themselves
and confounded the substrate comparison.

**Finalize-only-on-confirmed is enforced in code**, not by prompt: the graph
refuses a final answer unless L3 returned `CONFIRMED` for rank 1. On budget
exhaustion the system emits its ranking with `validation: "unconfirmed"`.

**Budgets.** Hard caps per case on tool calls, LLM calls, input/output tokens
and wall-clock, identical across arms; values calibrated on the dev split and
frozen before test (spec 008).

### Output schema (C6)

```json
{
  "case_id": "opaque id",
  "status": "incident | no_incident | abstain",
  "ranking": [{"service": "svc", "score": 0.0}],
  "rejected": [{"service": "svc", "reason": "text", "evidence_ids": ["..."]}],
  "claimed_edges": [["caller", "callee"]],
  "affected_services": ["svc"],
  "evidence_ids": ["m:svc:cpu@t", "log:tpl17", "tr:a->b:p99"],
  "validation": "confirmed | unconfirmed | not_run"
}
```

`ranking` holds up to 5 services. Free text is not scored.

## Functional requirements

- **FR1 Knowledge interface.** One tool interface with four backends. The RAG
  backend indexes the same raw artifacts the KG extractors read (manifests,
  contracts, source code, curated notes). Swapping the backend changes nothing
  else in the run (prompts differ only in the backend name, if at all).
- **FR2 L0 evidence.** Deterministic, cached per case, shared by all arms and by
  the classical baselines' input window. Evidence ids are stable and resolvable.
- **FR3 Evidence agents** for metrics, logs and traces, each restricted to its
  L0 modality.
- **FR4 L3 validation** with published pseudocode. It tolerates partial and
  silent propagation: callers of the hypothesised cause are not required to be
  symptomatic (lesson of S7). It rejects a hypothesis when a symptomatic service
  has strictly earlier onset and is not explainable through the observed
  topology, or when the hypothesised cause shows no L0 anomaly.
- **FR5 Structured output** validated against a JSON Schema; schema violations
  are recorded as `format_failure`, never silently repaired by an LLM.
- **FR6 Architectures.** `single` (one agent with knowledge + evidence tools +
  L3) and `hierarchical` (orchestrator + three evidence agents + L3), so the
  2x2 factorial substrate x architecture can run (spec 008).
- **FR7 Multi-source KG extraction with provenance (C2, C3).** Sources:
  declared configuration (manifests, env vars, URLs), source code via
  tree-sitter AST (client stub invocations, no regex), interface contracts
  (proto / OpenAPI), observed traces from the normal period, and curated edges
  with written justification. Every edge carries `sources: [...]`, the
  extraction `rule` id, and a rule-based confidence.
- **FR8 Extraction rules.** Method-level `CALLS` only when code or trace
  evidence shows that method is invoked; otherwise a service-level
  `DEPENDS_ON`. `USES_DB` = the service holds a driver or connection config to
  the datastore. (`OWNS_DB` was dropped on 2026-12-10, author decision: the
  annotation guides and this rule defined ownership differently and no arm
  reads it; see `agent_v2/kg/RULES.md`.) The
  rules table is published (plan §3) and goes into the TFG and the paper.
- **FR9 KG validator (C2, C3, R1).**
  1. P/R/F1 of edges per source and for the fused graph, at service-pair,
     method and datastore level, against an **independent reference** =
     RCAEval normal-period trace topology UNION manual annotation from code and
     docs, with every disagreement adjudicated and logged. Ideally annotated by
     a second person; inter-annotator agreement (Cohen's kappa over candidate
     pairs) is reported.
  2. Schema and constraint checks expressed as executable assertions (every
     edge has at least one source; every method exposed by exactly one service;
     no dangling nodes; label/name
     invariants of constitution §4).
  3. Declared-vs-observed drift report: edges declared but never observed, and
     observed but undeclared. **Detection only**; incremental KG update is out
     of scope (future work, separate research topic).
  4. TODO(lit): align the validator with state-of-the-art KG validation and
     quality-assessment methods (a literature review is in progress; results
     go to `docs/research_notes/`). Placeholder kept until that review lands.
- **FR10 Multi-model providers (C10).** Anthropic (Sonnet 4.6) and an
  OpenAI-compatible vLLM endpoint whose base URL comes from `VLLM_BASE_URL` in
  `.env` (ephemeral ngrok URL, never committed). Google Gemini is an optional
  provider, deferred until tokens are purchased. Each run records provider,
  model id, vLLM version, quantization and tool-call parser when available.
- **FR11 Model admission gate.** A model enters the grid only after passing a
  tool-calling and schema-conformance smoke test. Selected: `claude-sonnet-4-6`,
  `openai/gpt-oss-120b`, `Qwen/Qwen3.8-27B`,
  `mistralai/Mistral-Small-4-119B-2603`. Not selected: Devstral-Small-2 (coding
  model), Apertus-70B (tool calling unverified; may be re-admitted if it passes
  the gate), Mistral-Small-3.2 (superseded by Small-4).
- **FR12 RAG embeddings.** Compare `nomic-embed-text` (v1) with
  `Qwen/Qwen3-Embedding-8B` on a labelled retrieval check (recall@5, recall@10)
  over the v2 RAG corpus; adopt the better one, so the baseline is as strong as
  possible. Decision recorded before the dev freeze.
  **FR12b Code-aware retrieval (RDS-044, author decision 2026-12-22).** The RAG backend
  adds two deterministic, local, LLM-free code-retrieval techniques on top of the FR12
  embedder: R1, a BM25 index over the same chunks with an identifier-aware tokenizer, fused
  with the dense ranking by reciprocal rank fusion (constant 60); R4, expansion of each
  entity name in the lexical query into its identifier variants by one fixed rule. k stays
  5, a per-call character cap applies to every variant, and nothing derived by the KG
  extractors enters RAG. The dense-only behaviour stays selectable (`dense_v0`); the arms
  use R1+R4 (`hybrid_qexp_v4`). R2 (chunk headers), R3 (syntax-aware chunking), rerankers,
  LLM query rewriting and embedder changes were not adopted.
- **FR13 Optional interventional arm (C7).** An L3 variant that performs an
  interventional hypothesis test in the style of CIRCA (Li et al., KDD 2022:
  regression-based hypothesis testing on a causal graph derived from the call
  graph), using the KG as the causal skeleton and the normal-period metrics to
  fit per-node models. It tests whether a genuinely interventional check helps
  over the consistency check. Only this variant may be called
  "interventional"; nothing in v2 is called "counterfactual".
- **FR14 Baselines.** Adapters for the RCAEval classical methods, a
  simple-harness LLM agent (single agent, generic data-access tools over the
  case's L0 evidence and raw tables, no KG/RAG, no L3, minimal prompt) and one
  contemporary LLM RCA agent (OpenRCA or Flow-of-Action) if its code runs.
- **FR15 Perturbation support (C11).** One rename map applied to every channel
  (KG, RAG corpus, telemetry, prompts) with back-mapping before scoring, and an
  automatic leak test that fails the run if any original name appears in any
  model input. Two levels: neutral (`svc-07`) and plausible-but-different names.
- **FR16 Traceable numbers (R3.1).** A generator turns result JSON into LaTeX
  macros and tables, each carrying source file, commit and sha256 in a comment.
  The output directory is configurable (the writing lives in a separate private
  docs repository).

## Non-functional requirements / invariants

- No LLM anywhere in the scoring chain (C6).
- v1 code (`agent/`), configs (`config/*.yaml`), results (`experiments/*.json`)
  and the Memgraph stacks on 7687 / 7688 are never modified. v2 Memgraph
  stacks use Bolt 7689+ and Lab 3002+.
- All offline logic (L0, L3, validator, schema checks, stats, macro generator)
  has pytest coverage that runs without API keys, in CI.
- Downloaded datasets live in `data/` (gitignored) and are treated as untrusted
  (scripts outside the data directory, Python run with `-I`).
- Secrets only in `.env`. No hardcoded endpoints or model ids in code; models
  in `config/v2/models.yaml`.
- No emojis in files. New docs and commits in English; the TFG in Spanish.

## Pre-registered hypotheses

Stated before any test-split run and frozen with the analysis plan (spec 008).

- **H1** MAS-KG >= MAS-RAG on AC@1 (hierarchical, per model). Expected effect on
  Online Boutique: small, because traces already reveal most of the topology.
- **H2** The KG advantage is larger on cases whose root cause or propagation
  path involves a dependency without spans (e.g., `cartservice -> redis-cart`).
- **H3** The KG advantage is larger on faults that make expected calls
  disappear (absence only detectable against a declared topology).
- **H4** The KG advantage grows with system size (Train Ticket > Online
  Boutique), and is largest when traces are absent (Sock Shop no-traces
  experiment, 008 E4).
- **H5** The KG advantage is larger for smaller models (Qwen3.8-27B,
  Mistral-Small-4) than for Sonnet 4.6.
- **H6** L3 lowers wrong top-1 answers at a measured false-rejection rate.
- **H7** Hierarchical vs single agent: no direction pre-specified (two-sided).

Case tags for H2/H3 are computed deterministically from the reference topology
and trace coverage, before any LLM run.

## Acceptance criteria

| ID | Criterion | Objection |
|---|---|---|
| CA1 | Swapping `knowledge.backend` among kg/rag/kg_text/none changes only the tool implementation; a test diffs prompts and tool schemas across backends and finds no other difference. | C1 |
| CA2 | KG validator report exists per system with P/R/F1 per source and fused, at three levels, against an adjudicated independent reference; adjudication log and (if available) kappa included. | C2, C3, R1 |
| CA3 | Extraction rules table published; every KG edge has `sources`, `rule` and confidence; constraint checks pass or failures are listed. | C3 |
| CA4 | Drift report (declared vs observed) generated per system. | R1 |
| CA5 | L3 is a deterministic function with pseudocode in the docs and unit tests, including a partial-failure case modelled on S7 that must not be rejected. | C7 |
| CA6 | No component named "counterfactual"; FR13 variant, if built, is reported as "interventional (CIRCA-style)". Jev evaluation recorded as rejected. | C7 |
| CA7 | Finalize-only-on-confirmed enforced by the graph; a test shows a final answer is refused without `CONFIRMED`. | C7 |
| CA8 | Every agent output validates against the JSON Schema or is logged as `format_failure`; no LLM repairs output. | C6 |
| CA9 | Scoring code imports no LLM client (test asserts it). | C6 |
| CA10 | Four models pass (or are excluded by) the admission gate with the result recorded; each run logs provider, model, vLLM version, quantization, parser. | C10 |
| CA11 | Embedding comparison recorded with recall@5/10; the RAG backend uses the winner. RDS-044: the retrieval variants (dense, R1, R1+R4) recorded with recall@5/10 per tool and returned characters per call on the same query set; the RAG backend uses R1+R4 with the same k and character cap for every variant. | C1, C9 |
| CA12 | Classical baselines, simple-harness agent and (if runnable) one contemporary LLM agent produce outputs in the same schema. | C9 |
| CA13 | Leak test passes with zero original names in all model inputs for each perturbed run; it is a hard gate in the runner. | C11 |
| CA14 | Macro generator produces `.tex` macros and tables with provenance comments from result JSON; no number is hand-typed. | R3.1 |
| CA15 | Budgets enforced per case and identical across arms; usage logged per case. | R1 (cost), C1 |
| CA16 | v1 artifacts unchanged: checksum test over frozen JSON and node/edge counts on 7687 (73/85) and 7688 (67/77) still pass. | invariants |
| CA17 | Constitution amendment applied and dated. | C1, C4, C6, C10 |

C4, C5, C8, C11 (statistics), C12 and R2.5 are covered by spec 008 and by the
writing workflow in the docs repository; see the traceability table in
`plan.md` §10.

## Constitution amendment (proposed, applied by task RDS-001)

The current constitution encodes v1 invariants that v2 deliberately changes:

- §1 independent variable: becomes "the knowledge backend behind a fixed tool
  interface" (KG vs RAG vs KG-as-text vs none).
- §3.1 single LLM: becomes "the same model within each paired comparison;
  model is an experimental factor".
- §3.2-3.3 same artifacts / 12 queries: become "same RCAEval cases, same L0
  evidence cache, same window".
- §3.4 same judge: replaced by "no LLM in the scoring chain".
- §3.7 working memory: removed with the memory component.
- §7 reproducibility: "3 repetitions" becomes "repetitions on a pre-declared
  subset, averaged per case; unit of analysis = injection case".

v1 sections stay readable as history ("applies to v1.0-online-boutique").

## Out of scope

- Incremental KG update / config-drift synchronization (detection only).
- Swarm / decentralized agent designs (evaluated and rejected, see
  `docs/reports/Agentes swarm en RCA.md`).
- Typesafe Jev as L3: evaluated and rejected; it is a structured-classification
  model with calibrated outputs, not a causal or counterfactual method.
- Any change to v1 results; corrections of v1 ground truth go to
  `experiments/v1_errata/` (separate front).
- Poly-repo federation beyond what Sock Shop needs.

## Dependencies

- RCAEval data downloaded and inspected (spec 008 E0) to fix the L0 parsers.
- Literature review on KG validation (FR9.4) and the SOTA matrix.
- Access to the vLLM endpoint (`VLLM_BASE_URL`) and Anthropic key; Google key
  optional.

## Relation to other specs

- Supersedes the evaluation design of 002 and 004 for new results; does not
  invalidate them as v1 history.
- Reuses the profile-driven extractors of 003 and the generalizations of 005
  where applicable, in new code under `agent_v2/kg/`.
- 008 defines the RCAEval protocol that consumes this system.
