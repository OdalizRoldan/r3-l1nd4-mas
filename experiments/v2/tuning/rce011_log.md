# RCE-011 tuning log (dev split only)

Spec 008 RCE-011: prompts, budgets, windows and L3 `tol` tuned on the 30 RE2-OB dev cases
(rep 1) only. No test case was run or inspected (`agent_v2.tuning_report` refuses any run
with a non-dev case). Development runs, not results.

- Model: gpt-oss-120b (vLLM behind a LiteLLM proxy, T=0). Author's decision 2026-12-15:
  gpt-oss-120b is the second factorial model (RCE-010). No Anthropic call was made.
- L0 cache: variant `main` (600/600 s), built with `agent_v2.evidence.cache` for the 30 dev
  cases (not versioned). RAG index: `qwen3-embedding-8b`, k = 5 (unchanged).
- Runs: `experiments/v2/runs/tune-<n>-<arm>-gptoss/` (`cases.jsonl`, `run.json`,
  `summary.json`; transcripts are not versioned). Numbers below by
  `uv run python -m agent_v2.tuning_report experiments/v2/runs/tune-*/`; full output in
  `rce011_runs.json` next to this file.
- Concurrency: iteration 0 ran one case at a time; iterations 1-3 ran with `--workers 3` and
  up to four runs in parallel on the same endpoint, so wall-clock figures include endpoint
  queueing and are upper bounds. Budgets are per case and unaffected. Iteration 4 ran with
  `--workers 2` and two runs in parallel (another job was using the machine).
- Iteration 4 (reduced case input, option C) numbers: `rce011_tune4_runs.json` (same
  report, with the tool-call mix and the rank-1 agreement between repeated runs).

## Iterations

| Run | AC@1 | AC@3 | Avg@5 | format fail. | abstain | LLM calls mean (max) | tool calls mean (max) | input tok. mean (max) | output tok. mean (max) | wall s mean (max) | rank-1 CONFIRMED but wrong | delegations / case |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tune-0-A1-gptoss | 0.467 | 0.767 | 0.720 | 0 | 1 | 6.5 (20) | 5.1 (17) | 29093 (92094) | 3558 (13353) | 55 (240) | 11 | - |
| tune-0-A3-gptoss | 0.500 | 0.900 | 0.813 | 0 | 0 | 5.7 (16) | 4.3 (13) | 41844 (150988) | 3422 (10839) | 54 (194) | 13 | - |
| tune-1-A1-gptoss | 0.567 | 0.833 | 0.767 | 0 | 0 | 7.3 (15) | 6.2 (12) | 34765 (75896) | 3802 (7189) | 65 (120) | 11 | - |
| tune-1-A3-gptoss | 0.567 | 0.800 | 0.747 | 0 | 0 | 6.9 (13) | 5.9 (12) | 60420 (183879) | 3521 (6258) | 68 (124) | 12 | - |
| tune-2-A1-gptoss | 0.433 | 0.833 | 0.727 | 0 | 0 | 7.3 (15) | 6.3 (14) | 35974 (123700) | 3596 (7898) | 55 (119) | 15 | - |
| tune-2-A3-gptoss | 0.500 | 0.833 | 0.780 | 0 | 0 | 7.9 (13) | 6.9 (12) | 63128 (118543) | 3984 (7371) | 66 (121) | 13 | - |
| tune-2-A2-gptoss | 0.400 | 0.900 | 0.767 | 0 | 0 | 10.0 (20) | 8.1 (17) | 44326 (120730) | 4901 (9730) | 75 (133) | 15 | 0.87 |
| tune-2-A4-gptoss | 0.500 | 0.800 | 0.760 | 1 | 0 | 8.9 (20) | 7.2 (16) | 59072 (129226) | 4322 (7748) | 73 (133) | 12 | 0.63 |
| tune-3-A1-gptoss | 0.467 | 0.900 | 0.800 | 0 | 0 | 8.0 (14) | 7.0 (13) | 37644 (83977) | 3989 (7989) | 61 (151) | 15 | - |
| tune-3-A3-gptoss | 0.600 | 0.900 | 0.853 | 0 | 0 | 6.0 (12) | 5.0 (11) | 45497 (138214) | 3174 (6786) | 54 (112) | 11 | - |
| tune-3-A2-gptoss | 0.600 | 0.833 | 0.793 | 0 | 0 | 8.9 (20) | 6.8 (15) | 33147 (68155) | 4283 (8871) | 70 (152) | 10 | 0.97 |
| tune-3-A4-gptoss | 0.600 | 0.867 | 0.807 | 0 | 0 | 7.1 (16) | 5.5 (12) | 43146 (141835) | 3872 (9239) | 70 (156) | 10 | 0.60 |
| tune-3-dev-single-kg_text-gptoss | 0.667 | 0.900 | 0.840 | 0 | 0 | 5.0 (11) | 4.0 (10) | 23702 (70566) | 3300 (8754) | 57 (161) | 10 | - |
| tune-3-dev-single-none-gptoss | 0.533 | 0.933 | 0.813 | 0 | 0 | 5.1 (10) | 4.1 (9) | 22273 (69957) | 2790 (5252) | 50 (93) | 12 | - |
| tune-4-A1-gptoss | 0.467 | 0.767 | 0.727 | 0 | 0 | 9.6 (17) | 8.5 (16) | 41381 (104019) | 5014 (9890) | 74 (146) | 14 | - |
| tune-4b-A1-gptoss | 0.400 | 0.733 | 0.660 | 0 | 0 | 9.5 (17) | 8.4 (16) | 40812 (103581) | 5055 (10854) | 84 (199) | 16 | - |
| tune-4-A3-gptoss | 0.467 | 0.767 | 0.713 | 1 | 0 | 9.2 (18) | 8.1 (17) | 83759 (286128) | 4786 (11493) | 81 (197) | 14 | - |
| tune-4-A2-gptoss | 0.600 | 0.767 | 0.740 | 3 | 0 | 17.7 (20) | 13.6 (16) | 38657 (57838) | 6470 (9663) | 99 (150) | 6 | 3.33 |
| tune-4b-A2-gptoss | 0.467 | 0.800 | 0.720 | 0 | 0 | 18.0 (20) | 13.9 (17) | 39243 (59210) | 6754 (12225) | 103 (278) | 12 | 3.33 |
| tune-4-A4-gptoss | 0.533 | 0.800 | 0.740 | 0 | 0 | 17.9 (20) | 13.8 (16) | 45910 (107301) | 6966 (11994) | 109 (187) | 11 | 3.20 |
| tune-4-B2-gptoss | 0.567 | 0.800 | 0.753 | 0 | 0 | 4.7 (9) | 3.7 (8) | 13003 (42555) | 2034 (4569) | 26 (55) | - | - |

Deterministic references on the same 30 cases (`experiments/v2/l0_dev/l3_a8b.md`): A8 AC@1
0.37 / AC@3 0.93; A8b 0.50 / 0.93; chance over the 10 OB candidates 0.10 / 0.30.

### Iteration 0: provisional configuration (as merged with RDS-053)

Baseline. Prompts, budgets and L3 as on dev-v2 at 6990516. Findings, from the transcripts:

1. **Wrong CONFIRMED rank 1** (issue 1 of the smoke runs). L3 CONFIRMED a wrong rank 1 in
   11 (A1) and 13 (A3) of 30 cases. This is not a `tol` effect: `tol` only decides
   rejections. With no L0 anomaly a hypothesis is rejected, but every transitive caller of
   the true service is explained by construction, so the callers of the true service are
   CONFIRMED whenever their onsets do not contradict it. On the dev cache (no LLM), 84
   candidates are CONFIRMED over 30 cases, 60 of them wrong; the true service is
   CONFIRMED in 24 cases, INCONCLUSIVE in 6, never REJECTED. The model read CONFIRMED as
   proof.
2. **Abstain / drift loop** (issue 2). In the 6 cases where the true service is
   INCONCLUSIVE ("no symptomatic entry service": the entry service has no anomaly), no
   candidate can be CONFIRMED at all (checked on the cache: the confirmable set is empty in
   all 6). The finalize node still sent the not-confirmed note back, and the model moved
   rank 1 away from a correct answer (smoke case: from the true service to one it had
   itself seen REJECTED), or abstained (1 case in A1). A1 lost 3 of these 6 cases.
3. **RAG license headers** (issue 3). 48 of the 146 OB chunks carry the 13-line Apache
   license header (manifests, `demo.proto`, sources); no chunk is header-only.

### Iteration 1: L3 semantics in the prompt, no futile L3 rounds, header filter

Changes (identical for every knowledge backend; RDS-043 tests green):

- Prompt, validation paragraph: CONFIRMED means "consistent", several candidates (typically
  the cause and its callers) can be CONFIRMED; prefer the one whose anomaly is not explained
  by an anomalous service it calls; REJECTED is never rank 1; INCONCLUSIVE is not evidence
  against; services without an anomaly are REJECTED by construction, so do not check them.
- Not-confirmed note: advice depends on the verdict (REJECTED: move it down; INCONCLUSIVE:
  keep it if the evidence still supports it best).
- Finalize: when L3 can confirm no candidate of the case (computed in code on the cache,
  never shown to the model), the first valid answer is accepted as `unconfirmed` with no L3
  round. This keeps finalize-only-on-confirmed wherever confirmation is reachable.
- RAG backend: the lines of the standard license header are removed from chunk text shown
  to the model (fixed regex, same rule for every system and file); retrieval itself
  (vectors, ranking, k) is unchanged. Saves 12 % of the corpus characters. The scorer was
  not touched.
- Runner: `--workers N` (concurrent cases; default 1).

Result: AC@1 0.567 / 0.567 (A1 / A3), 0 abstentions, 0 format failures. All 6 INCONCLUSIVE
cases now end with the model's own ranking; A1 recovers 3 of them at rank 1 (this part is
deterministic code, not model variance). Wrong CONFIRMED rank 1 unchanged (11 / 12): the
model still prefers an upstream caller (frontend, recommendationservice over
productcatalogservice) in about a third of the cases.

### Iteration 2: list the anomalous callees in the L3 output (reverted)

Change: `verify_hypothesis` also returned the anomalous services the hypothesis calls in
`G_obs`, with onsets, plus one prompt sentence asking to compare them before ranking a
caller first. A2 / A4 (hierarchical, merged from PR #46 during this iteration) were run
with this configuration too.

Result: worse, AC@1 0.433 / 0.500 (A1 / A3), wrong CONFIRMED rank 1 up to 15 / 13. The
extra list did not move the model off upstream callers and added flips. **Reverted**; not
part of the final configuration. The A2 / A4 numbers of this iteration show the delegation
behaviour (below) but are not the final configuration.

### Iteration 3: iteration-1 configuration again (final candidate) and noise check

Same prompts and code as iteration 1 (prompt sha256 `aeba526a3989...` in both `run.json`),
after the merge of PR #46; all four factorial arms plus the dev-only `kg_text` and `none`
single-agent variants.

Result: A1 0.467, A3 0.600, A2 0.600, A4 0.600; kg_text 0.667, none 0.533. **Run-to-run
variance at T=0 is large on this endpoint**: the same configuration gave A1 0.567 then
0.467 and A3 0.567 then 0.600; rank 1 agrees between tune-1 and tune-3 in 18 / 30 cases
(A1) and 22 / 30 (A3). With n = 30 one case is 0.033, so differences below about 0.1 AC@1
between single runs are not interpretable, and no further prompt iteration can be judged
on one run per configuration. Tuning stopped here (gains flat within noise).

Pooled over the two runs of the final configuration (60 case-runs): A1 AC@1 0.517, A3
0.583. A2 and A4 have one run each (0.600).

### Iteration 4: reduced case input (option C)

**Decision (author, 2026-12-16).** Open point 5 below: in iterations 2-3 the A2 / A4
orchestrator delegated only 0.6-1.0 times per case because its case input already carried
the L0 evidence list, the onsets, the anomalous entities and the evidence-only pre-ranking.
To make the architecture factor measurable while keeping "same input for every arm", every
LLM arm now gets the same **reduced case input**, and the evidence is reached only through
each architecture's own tools. The pre-ranking is given to no LLM arm; it remains the
deterministic arms A8 / A8b.

Changes (code in `agent_v2/agents/`, `agent_v2/baselines/simple_harness.py`; identical for
every knowledge backend, RDS-043 tests green):

- **Case input** (`prompts.case_message`, keys `prompts.CASE_INPUT_KEYS`): `case_id`,
  `time_0` note, `window_s`, `candidates`, `entry_service`, `entities` (name, kind,
  candidate flag; no onset) and `availability`. Removed: `evidence`,
  `anomalous_entities`, the per-entity `onset` and `evidence_only_ranking`. Nothing removed
  was needed for the task to be well posed: the candidate list, the entities and the entry
  service define it, and `availability` only says which signals exist (it was kept because
  an agent cannot otherwise tell "no log anomaly" from "no logs").
- **Single agent** (A1, A3, and the dev-only `kg_text` / `none` variants): new read-only
  evidence tool `get_evidence_summary` (no argument), returning exactly what the case input
  carried before minus the pre-ranking: the anomalous entities with kind and onset (earliest
  first crossing over all modalities) and every evidence item with its id. The system
  prompt's evidence paragraph says the evidence is not in the case input and names this
  tool.
- **Hierarchical** (A2, A4, ...): the orchestrator has no evidence tool (unchanged) and
  cannot call `get_evidence_summary`; the delegation sentence says each evidence agent
  reports which entities are anomalous in its modality and from when. Each evidence agent
  still sees its own modality's evidence items in its input.
- **Per-entity evidence tools** now return the onset of their own modality
  (`get_metric_evidence`: metric onset; `get_log_evidence`: log onset, new field;
  `get_trace_evidence`: trace onset, new field). Before, `get_metric_evidence` returned the
  onset combined over all modalities, which reached the metrics evidence agent and
  contradicted RDS-052 ("an evidence agent never sees onsets aggregated over
  modalities"). The single agent still gets the combined onsets from the summary tool.
- **B2**: `get_l0_summary` without an entity returns the same case-level summary
  (`prompts.evidence_summary`, identical data to `get_evidence_summary`); with an entity it
  is unchanged. The harness intro says the case input does not contain the evidence.
- **Leak gate**: the label gate also scans the evidence summary before the first LLM call
  (the evidence left the case input but still reaches the model through tool results, each
  of which is scanned when it is returned); a leaking cache is still stopped before the model
  sees anything.
- **Runner / report**: the prompt hash now covers the case-input keys and the evidence tool
  schemas (they were not hashed before); each case record carries `tool_calls_by_name`
  (top-level agent); `agent_v2.tuning_report` adds the tool-call mix and the rank-1
  agreement between runs of the same arm.

Prompt sha256 (`run.json`, `config_sha256.prompts`): A1 / A3 `6bd2186330f2...`, A2 / A4
`6b5ab6d204cf...`, B2 `5019c8cf6ef5...` (tune-3: `aeba526a3989...`). Budgets, L3, windows,
RAG k unchanged. No prompt fix was needed during the iteration: every single-agent case
called `get_evidence_summary` (once, 1.0-1.03 per case) and every hierarchical case
delegated.

Runs: A1, A3, A2, A4, B2 once (`tune-4-*`), then A1 and A2 a second time (`tune-4b-*`) to
measure the run-to-run noise of this configuration. The code merged `origin/dev-v2` with
PR #50 (macros) and #51 (L3 fallback) before the runs; the L3 fallback does not trigger on
OB (traces available), so L3 behaved as in tune-3.

| Arm | tune-3 AC@1 (full input) | tune-4 AC@1 (reduced) | tune-3 AC@3 | tune-4 AC@3 | tune-3 Avg@5 | tune-4 Avg@5 | format fail. tune-4 | tokens / case tune-3 -> tune-4 | wall s / case tune-3 -> tune-4 |
|---|---|---|---|---|---|---|---|---|---|
| A1 (single, KG) | 0.567 / 0.467 (tune-1 / tune-3) | 0.467 / 0.400 | 0.833 / 0.900 | 0.767 / 0.733 | 0.767 / 0.800 | 0.727 / 0.660 | 0 / 0 | 41.6k -> 46.1k | 61 -> 74-84 |
| A3 (single, RAG) | 0.567 / 0.600 | 0.467 | 0.800 / 0.900 | 0.767 | 0.747 / 0.853 | 0.713 | 1 | 48.7k -> 88.5k | 54 -> 81 |
| A2 (hier., KG) | 0.600 | 0.600 / 0.467 | 0.833 | 0.767 / 0.800 | 0.793 | 0.740 / 0.720 | 3 / 0 | 37.4k -> 45.6k | 70 -> 99-103 |
| A4 (hier., RAG) | 0.600 | 0.533 | 0.867 | 0.800 | 0.807 | 0.740 | 0 | 47.0k -> 52.9k | 70 -> 109 |
| B2 (simple harness) | - (not run on the full input) | 0.567 | - | 0.800 | - | 0.753 | 0 | - -> 15.0k | - -> 26 |

Tokens are input + output, mean per case, all LLM calls including the evidence agents.
Pooled AC@1 over the two runs of each configuration: A1 0.517 (full) -> 0.433 (reduced),
A2 0.600 (full, one run) -> 0.533 (reduced). References on the same cases: A8 0.37 / 0.93
(AC@1 / AC@3), A8b 0.50 / 0.93, chance 0.10 / 0.30.

**Tool use (top-level agent, mean calls per case).**

| Run | knowledge | evidence | verify | delegation | B2 tools | cases using evidence (or delegation) |
|---|---|---|---|---|---|---|
| tune-3-A1 (full input) | 3.83 | 0.07 | 3.10 | - | - | 2 / 30 |
| tune-3-A3 (full input) | 2.40 | 0.10 | 2.47 | - | - | 3 / 30 |
| tune-4-A1 | 4.13 | 1.57 (summary 1.03) | 2.83 | - | - | 30 / 30 |
| tune-4b-A1 | 4.00 | 1.50 (summary 1.00) | 2.93 | - | - | 30 / 30 |
| tune-4-A3 | 3.77 | 1.53 (summary 1.00) | 2.83 | - | - | 30 / 30 |
| tune-3-A2 (full input) | 2.47 | - | 2.07 | 0.97 | - | 19 / 30 |
| tune-3-A4 (full input) | 2.00 | - | 2.10 | 0.60 | - | 15 / 30 |
| tune-4-A2 | 1.13 | - | 1.40 | 3.33 | - | 30 / 30 |
| tune-4b-A2 | 1.13 | - | 1.83 | 3.33 | - | 30 / 30 |
| tune-4-A4 | 1.00 | - | 1.90 | 3.20 | - | 30 / 30 |
| tune-4-B2 | - | - | - | - | 3.70 | 30 / 30 |

With the full input the single agents practically never used the evidence tools (2-3 of 30
cases): they reasoned from the case input and the knowledge tools. With the reduced input
they call the summary once and then the per-entity tools in some cases (metrics 0.2-0.3,
traces 0.1-0.2, logs 0.03-0.07 per case). B2 called `get_l0_summary` without an entity in
all 30 cases (2.07 `get_l0_summary` calls per case in total, a case-level one in every case), plus
`list_services` 0.67, `query_traces` 0.43, `query_metrics` 0.37, `query_logs` 0.17.

**Delegation (A2 / A4).**

| Run | delegations / case | cases with a delegation | by agent (metrics / logs / traces) | sub-agent LLM calls mean (max) | delegations at the cap of 4 | delegations stopped by the shared budget | cases at `max_llm_calls` (20) |
|---|---|---|---|---|---|---|---|
| tune-3-A2 (full input) | 0.97 | 19 / 30 | 8 / 4 / 17 | 2.38 (4) | 7 | 0 | 1 |
| tune-3-A4 (full input) | 0.60 | 15 / 30 | 2 / 3 / 13 | 2.28 (4) | 3 | 0 | 0 |
| tune-4-A2 | 3.33 | 30 / 30 | 34 / 32 / 34 | 3.24 (4) | 66 of 100 | 8 | 14 |
| tune-4b-A2 | 3.33 | 30 / 30 | 37 / 31 / 32 | 3.21 (4) | 61 of 100 | 6 | 12 |
| tune-4-A4 | 3.20 | 30 / 30 | 35 / 29 / 32 | 3.36 (4) | 68 of 96 | 3 | 6 |

The orchestrator now asks all three evidence agents in every case (about one question per
modality, typically "which candidates are anomalous in your modality and from when"), then
checks one or two hypotheses with L3. The architecture factor is now exercised.

**Findings.**

1. **Accuracy: no change beyond run-to-run noise, with one consistent direction on AC@3.**
   All AC@1 differences against tune-3 are at most 0.133 for single runs and 0.084 / 0.067
   pooled (A1 / A2), inside the noise measured below. AC@3 is lower in every reduced-input
   run (0.733-0.800 against 0.800-0.900): the removed pre-ranking (A8 AC@3 0.93) was
   probably anchoring the lower ranks. Rank-1 hits are not worse for the hierarchical arms;
   A2 has fewer wrong-but-CONFIRMED rank-1 answers in one run (6) and as many as before in
   the other (12).
2. **Run-to-run noise is as large as before.** Rank-1 agreement between the two identical
   runs: A1 21 / 30, A2 17 / 30 (tune-1 vs tune-3: 18 and 22). AC@1 differs by 0.067 (A1)
   and 0.133 (A2) between identical runs. Agreement across configurations (tune-3 vs
   tune-4) is in the same range (13-20 / 30), so the configuration change is not
   distinguishable from noise on one or two runs. This supports decision (1) of 2026-12-16
   (3 repetitions per case for the main arms).
3. **The hierarchical arms now hit the LLM-call budget.** With the shared
   `max_llm_calls = 20`, A2 ends at the cap in 12-14 of 30 cases (A4: 6), the per-delegation
   cap of 4 LLM calls is reached in 61-71 % of delegations, and 3-8 delegations per run are
   stopped by the shared budget. In 3 A2 cases (tune-4 only) the forced tool-free last call
   returned an empty reply, recorded as `format_failure` (never repaired). Those replies
   used 264-1283 output tokens on 2-4k input tokens, so they are not cut by the per-call
   `max_tokens`; most likely the model emitted a tool call, which the forced-answer rule
   strips, leaving no text. In 5 tune-4-A2
   cases the orchestrator never called `verify_hypothesis` (finalize still ran L3). The
   budget was not binding in tune-3 (1 case at the cap). This is a calibration question
   for the author (below), not changed here: budgets are identical across arms and their
   values belong to the freeze.
4. **Cost.** A1 +11 % tokens, A2 +22 %, A4 +13 %; A3 +82 % (more knowledge calls with long
   RAG chunks after reading the summary; max 286k input tokens in one case, still below the
   400k budget). Wall clock per case rises 20-56 % (also affected by the concurrency). B2 is
   the cheapest LLM arm by far (15k tokens, 26 s per case) and its AC@1 (0.567, one run) is
   in the same range as the others.
5. **Format failures.** A3 1 (a datastore, `redis`, ranked as a candidate), A2 3 (empty
   forced last reply, finding 3). Both kinds existed before (tune-2-A4: 1).

## Hierarchical arms: delegation

| Run | delegations / case | cases with a delegation | by agent (metrics / logs / traces) | sub-agent LLM calls mean (max) | delegations at the cap of 4 |
|---|---|---|---|---|---|
| tune-2-A2 | 0.87 | 19 / 30 | 7 / 9 / 10 | 1.96 (4) | 1 |
| tune-2-A4 | 0.63 | 13 / 30 | 3 / 2 / 14 | 2.11 (4) | 1 |
| tune-3-A2 | 0.97 | 19 / 30 | 8 / 4 / 17 | 2.38 (4) | 7 |
| tune-3-A4 | 0.60 | 15 / 30 | 2 / 3 / 13 | 2.28 (4) | 3 |

The orchestrator delegates in fewer than one call per case: the case input already carries
the evidence summary (items, onsets, the evidence-only ranking), so the evidence agents are
optional reading. (Iterations 2-3, full case input; for the reduced input of iteration 4 see
the delegation table there: 3.2-3.3 delegations per case, in every case.) No delegation was stopped by the shared budget. The per-delegation cap
of 4 LLM calls is reached in 12 of 92 delegations (2 in iteration 2, 10 in iteration 3); at
the cap the evidence agent's last call is made without tools and it still answers.

## Tokens per case (feeds RCE-012)

Final configuration (iteration 3; A1 and A3 also iteration 1), gpt-oss-120b, RE2-OB dev,
mean per case (input + output tokens, all LLM calls of the case including evidence agents):

| Arm | input | output | total | LLM calls |
|---|---|---|---|---|
| A1 (single, KG) | 34.8k-37.6k | 3.8k-4.0k | about 40k | 7-8 |
| A3 (single, RAG) | 45.5k-60.4k | 3.2k-3.5k | about 52k | 6-7 |
| A2 (hier., KG) | 33.1k | 4.3k | about 37k | 8.9 |
| A4 (hier., RAG) | 43.1k | 3.9k | about 47k | 7.1 |
| single, kg_text (A5-like) | 23.7k | 3.3k | about 27k | 5.0 |
| single, none (A6-like) | 22.3k | 2.8k | about 25k | 5.1 |

With the reduced case input (iteration 4, option C) the means become: A1 about 46k (41k
input + 5k output, 9.5-9.6 LLM calls), A3 about 89k (84k + 5k, 9.2), A2 about 46k (39k +
7k, 17.7-18.0), A4 about 53k (46k + 7k, 17.9), B2 about 15k (13k + 2k, 4.7).

Maxima per case stay below 184k input and 14k output tokens in every run of iterations 0-3;
in iteration 4 the maximum is 286k input tokens (one A3 case) and 12k output. TT cases have
about three times as many candidate services, so their case input and tool results are
larger; the RE3-TT engineering pilot (spec 008 E1) is where the TT figure is measured.

## Proposed final values (for the author; the freeze is the author's)

| Parameter | Provisional | Proposed | Evidence on dev |
|---|---|---|---|
| `max_llm_calls` | 20 | 20, **to be revisited for option C** | iterations 0-3: max used 20 (hierarchical, 1-2 of 30 cases end at the cap), single max 16. Iteration 4 (reduced input): hierarchical A2 12-14 / 30 cases and A4 6 / 30 end at the cap; single max 18 |
| `max_tool_calls` | 40 | 40 | max used 17; never binding; no reason to change before the TT pilot |
| `max_input_tokens` | 400 000 | 400 000 | max used 184k (A3); TT inputs are larger |
| `max_output_tokens` | 40 000 | 40 000 | max used 13.4k |
| `max_wall_clock_s` | 900 | 900 | max 240 s (sequential) / 161 s (concurrent) |
| `max_l3_rounds` | 2 | 2 | rarely used after iteration 1: `l3_rounds` mean 0-0.1 per case, reaching the limit in 1-2 cases per hierarchical run and in 1 single-agent case |
| `max_subagent_llm_calls` | 4 | 4, **to be revisited for option C** | iterations 2-3: mean 2.0-2.4 per delegation; cap reached in 12 of 92 delegations, never stopped by the shared budget. Iteration 4: mean 3.2-3.4, cap reached in 195 of 296 delegations, 17 stopped by the shared budget |
| L3 `tol` | 15 s | 15 s (unchanged) | frozen by RCE-008; wrong CONFIRMED is not a `tol` effect (above) |
| L3 `G_obs` | strict | strict (unchanged) | RCE-008 |
| windows W_n / W_a | 600 / 600 s | 600 / 600 s (unchanged) | spec 008 §6 primary analysis; 360 / 360 for controls |
| RAG k | 5 | 5 (unchanged) | RDS-042 |

The budgets are not binding on OB dev for the single agent; they are kept, not lowered, so
that TT (larger) is not cut by a limit tuned on the smaller system. They should be
confirmed against the RE3-TT engineering pilot before the freeze.

## Open points for the author

**Decisions of 2026-12-16 (author).** Points 1-5 below were decided as follows (recorded in
spec 008 `tasks.md` RCE-011 / RCE-013 and in `experiments/v2/preregistration.md`):
(1) the main arms run 3 repetitions per case; single-run AC@1 differences below about 0.1 on
30 cases are declared within run-to-run noise; (2) the finalize rule (no L3 round when no
candidate is confirmable) is accepted as part of RDS-054; (3) the RAG license-header filter
is accepted as part of the A3/A4 definition; (4) the L3 upstream-caller bias is declared a
limitation, L3 is not reopened; (5) option C: reduced case input for every LLM arm, the
pre-ranking only in A8/A8b (iteration 4). New points raised by iteration 4 follow point 5.

1. **Non-determinism at T=0.** Rank-1 agreement between two identical runs is 18-22 / 30.
   The non-determinism subset (RCE-026, 20 cases x 3) is therefore important, and the
   preregistration may need more than one repetition per case for the main arms, or a
   statement that single-run AC@1 differences below about 0.1 are within run-to-run noise
   on 30 cases.
2. **Finalize rule change.** Skipping the L3 round when no candidate is confirmable is a
   refinement of RDS-054 ("not CONFIRMED and budget left -> back to the agent"). It is
   tested and documented in `single.py`; the author should accept it as part of the frozen
   design or ask for it to be reverted.
3. **RAG header filter.** Presentation-only (same chunks, header lines removed). Accept as
   part of the A3/A4 definition, or revert.
4. **Upstream-caller bias remains.** About a third of the rank-1 answers are a caller of the
   true service that L3 CONFIRMS. Iteration 2 (surfacing the anomalous callees) did not
   help. A stronger fix would change L3 (e.g. a parsimony rule among CONFIRMED candidates),
   which is frozen by RCE-008; not attempted.
5. **A2/A4 delegation rate is low** (0.6-1.0 per case) because the orchestrator's case input
   already contains the evidence summary. Whether the orchestrator should see less (so that
   the hierarchy is used) is a design question of RDS-052 / plan §6, not tuned here.
6. **Budget under option C (new, iteration 4).** The shared `max_llm_calls = 20` now binds
   the hierarchical arms (A2 12-14 / 30 cases at the cap, 3 empty forced replies recorded as
   `format_failure` in one run, 5 cases without an orchestrator `verify_hypothesis` call),
   while the single agents stay at 9-10 calls. Options: raise `max_llm_calls` for every arm
   (identical budgets, e.g. 30; costs nothing for the single agents, which do not use it),
   lower `max_subagent_llm_calls` (fewer reads per delegation), or keep 20 and report the
   budget pressure as part of the architecture's cost. Not changed here: budget values are
   identical across arms and belong to the freeze; one more dev run per hierarchical arm is
   needed after the choice.
7. **AC@3 drop without the pre-ranking (new, iteration 4).** Every reduced-input run has a
   lower AC@3 (0.733-0.800) than the full-input runs (0.800-0.900), while AC@1 is within
   noise. Expected (the pre-ranking alone has AC@3 0.93), and it is the price of keeping
   A8 / A8b out of the LLM input; noted so that the secondary metrics are not read as a
   regression of the agents.
8. **Contract text.** Spec 007 contract §3 ("Knowledge every arm gets ... and the L0
   evidence") and RDS-052 still describe the evidence as part of the case input; under
   option C it is reached through tools. A pointer to this iteration should be added there
   by the owner of `specs/007-redesign-v2/` (not edited here).

### Iteration 5: `max_llm_calls` 30 (author's decision 2026-12-16)

Option C input, only the budget changed (20 -> 30, all arms). Hierarchical arms, 30 OB dev
cases, gpt-oss-120b, one run each (`tune-5-{A2,A4}-gptoss`).

| Run | AC@1 | AC@3 | Avg@5 | FF | cases at the cap | max LLM calls | tokens in / out | deleg/case | wrong confirmed |
|---|---|---|---|---|---|---|---|---|---|
| tune-4 A2 (cap 20) | 0.600 | 0.767 | 0.740 | 3 | 14 | 20 | 38.7k / 6.5k | 3.33 | 6 |
| tune-4b A2 (cap 20) | 0.467 | 0.800 | 0.720 | 0 | 12 | 20 | 39.2k / 6.8k | 3.33 | 12 |
| tune-5 A2 (cap 30) | 0.567 | 0.833 | 0.787 | 0 | 0 | 26 | 41.8k / 7.5k | 3.13 | 12 |
| tune-4 A4 (cap 20) | 0.533 | 0.800 | 0.740 | 0 | 6 | 20 | 45.9k / 7.0k | 3.20 | 11 |
| tune-5 A4 (cap 30) | 0.633 | 0.800 | 0.767 | 2 | 0 | 26 | 49.6k / 7.5k | 3.27 | 8 |

- The budget no longer binds: no case reaches 30 (maximum 26), and the 3 empty forced replies
  of tune-4 A2 do not recur. Cost: about +8% input tokens per case.
- tune-5 A4 has 2 format failures unrelated to the budget (20 and 24 LLM calls): a wrong
  `case_id` and a truncated JSON string. Strict parsing records them as failures (RDS-050).
- verify_hypothesis is now called in 30/30 cases in both arms (25-29/30 at cap 20).
- Rank-1 agreement with the cap-20 runs: A2 20/30, A4 19/30, the same range as two identical
  runs (17/30), so accuracy differences remain within noise.
