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
  queueing and are upper bounds. Budgets are per case and unaffected.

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

## Hierarchical arms: delegation

| Run | delegations / case | cases with a delegation | by agent (metrics / logs / traces) | sub-agent LLM calls mean (max) | delegations at the cap of 4 |
|---|---|---|---|---|---|
| tune-2-A2 | 0.87 | 19 / 30 | 7 / 9 / 10 | 1.96 (4) | 1 |
| tune-2-A4 | 0.63 | 13 / 30 | 3 / 2 / 14 | 2.11 (4) | 1 |
| tune-3-A2 | 0.97 | 19 / 30 | 8 / 4 / 17 | 2.38 (4) | 7 |
| tune-3-A4 | 0.60 | 15 / 30 | 2 / 3 / 13 | 2.28 (4) | 3 |

The orchestrator delegates in fewer than one call per case: the case input already carries
the evidence summary (items, onsets, the evidence-only ranking), so the evidence agents are
optional reading. No delegation was stopped by the shared budget. The per-delegation cap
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

Maxima per case stay below 184k input and 14k output tokens in every run. TT cases have
about three times as many candidate services, so their case input and tool results are
larger; the RE3-TT engineering pilot (spec 008 E1) is where the TT figure is measured.

## Proposed final values (for the author; the freeze is the author's)

| Parameter | Provisional | Proposed | Evidence on dev |
|---|---|---|---|
| `max_llm_calls` | 20 | 20 | max used 20 (hierarchical, 1-2 of 30 cases end at the cap), single max 16 |
| `max_tool_calls` | 40 | 40 | max used 17; never binding; no reason to change before the TT pilot |
| `max_input_tokens` | 400 000 | 400 000 | max used 184k (A3); TT inputs are larger |
| `max_output_tokens` | 40 000 | 40 000 | max used 13.4k |
| `max_wall_clock_s` | 900 | 900 | max 240 s (sequential) / 161 s (concurrent) |
| `max_l3_rounds` | 2 | 2 | rarely used after iteration 1: `l3_rounds` mean 0-0.1 per case, reaching the limit in 1-2 cases per hierarchical run and in 1 single-agent case |
| `max_subagent_llm_calls` | 4 | 4 | mean 2.0-2.4 per delegation; cap reached in 12 of 92 delegations, never stopped by the shared budget |
| L3 `tol` | 15 s | 15 s (unchanged) | frozen by RCE-008; wrong CONFIRMED is not a `tol` effect (above) |
| L3 `G_obs` | strict | strict (unchanged) | RCE-008 |
| windows W_n / W_a | 600 / 600 s | 600 / 600 s (unchanged) | spec 008 §6 primary analysis; 360 / 360 for controls |
| RAG k | 5 | 5 (unchanged) | RDS-042 |

The budgets are not binding on OB dev for the single agent; they are kept, not lowered, so
that TT (larger) is not cut by a limit tuned on the smaller system. They should be
confirmed against the RE3-TT engineering pilot before the freeze.

## Open points for the author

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
