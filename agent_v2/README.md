# agent_v2

MAS v2 (spec `specs/007-redesign-v2/`), evaluated on RCAEval (spec `specs/008-rcaeval-evaluation/`).
v1 lives in `agent/` and is frozen at tag `v1.0-online-boutique`; nothing here imports from it.

| Module | Content |
|---|---|
| `data/rcaeval.py` | Discovers RCAEval cases on disk (`<dataset>-<system>/<service>_<fault>/<rep>/`) |
| `data/registry.py` | Anonymized case registry -> `experiments/v2/cases.csv` (opaque ids, dev/test split, quality flag) |
| `data/quality.py` | Data-quality flag per case (`ok` / `truncated` / `reduced_workload`), rule in spec 008 plan 2.1 |
| `scoring/sensitivity.py` | Sensitivity analysis: metrics of a result JSON on all cases vs `quality_flag == ok` |
| `reporting/macros.py` | Run directories -> LaTeX macros and booktabs table with provenance (RDS-070) |
| `reporting/cost.py` | Cost per case of run directories from the token counters and `config/v2/pricing.yaml` |
| `stats/compare.py`, `stats/methods.py` | Paired statistics of run directories -> results JSON + markdown summary (spec 008 RCE-050) |
| `runner.py`, `run_policy.py` | LLM-arm runner: resumable runs, seeded case order, retry after infrastructure errors (see below) |
| `perturbation/leak_test.py` | Blocking leak test: no case label (and, for perturbed runs, no original name) in model inputs |
| `kg/` | Multi-source KG per system (S1 manifests, S2 code via tree-sitter, S3 protos, S4 dev-split traces, S5 curated) with provenance, Memgraph loader and validator (P/R/F1, constraints, inter-annotator kappa); see `kg/README.md` |

## Runner (LLM arms)

`runner.py` runs one arm with one model over the registry cases of a split; one invocation is
one repetition. No case of the test split runs without `--allow-test`.

```bash
uv run python -m agent_v2.runner --arm A2 --model gpt-oss-120b --system OB --split dev \
    --run-id <run_id> [--rep 1] [--order-seed 20261218] [--max-attempts 3] [--retry-wait-s 30] \
    [--workers N] [--fresh]
```

- Output: `experiments/v2/runs/<run_id>/{run.json,cases.jsonl,summary.json}` and
  `transcripts/` (not versioned). Resumable: cases already in `cases.jsonl` are skipped;
  resuming with another configuration (`config_sha256`) is refused.
- **Run order (preregistration OPEN-11, plan §3).** Cases run in a seeded shuffle: the
  selected case ids are sorted, then shuffled with
  `random.Random(int(sha256("<seed>|<arm>|<model>|<rep>")[:16], 16))`. `run.json` records
  `run_order = {seed, rep, derived_seed, n, order_sha256, order}`. A resumed run continues
  the same order; resuming with another `--order-seed` or `--rep` is refused. The order is
  not part of `config_sha256` (repetitions of one arm must share it for
  `reporting/macros.py`) and scoring never reads it. Runs made before this field resume and
  record the order with a note that their earlier cases ran in registry order.
- **Retry after infrastructure errors (OPEN-19).** An attempt that raises an
  infrastructure error re-runs the whole case (new agent, empty transcript) after
  `--retry-wait-s`, up to `--max-attempts` attempts in total (default 3 = 1 + 2 retries;
  1 disables retries). Infrastructure = in the exception chain, a builtin
  `ConnectionError`/`TimeoutError`, `httpx.TransportError`, `requests.ConnectionError`/
  `Timeout`, `openai`/`anthropic` `APIConnectionError` (incl. `APITimeoutError`), an SDK
  `APIStatusError` with status 408, 429 or >= 500, or a 404 carrying an ngrok marker (tunnel
  gone). These arrive after the provider client's own retries (`providers/base.py`
  `MAX_RETRIES`); the runner never retries a single call. Never retried: `format_failure`,
  `abstain`, `no_incident`, a wrong answer, budget exhaustion, leak-gate blocks, tool errors
  (returned to the model inside the attempt), other 4xx (context length, auth, unknown
  model), missing cache or environment, and any other exception. Each record carries
  `attempts` (per attempt: outcome, latency and, for errors, `error_kind`, `error_class`,
  `status_code`, first error line) and `n_attempts`; error records also carry their own
  `error_kind`/`error_class`. A case whose attempts all fail stays `error` (a miss in the
  primary view). Failed attempts' transcripts are kept as
  `transcripts/<case_id>.attempt<N>.json`. The policy is in `run.json` (`retry_policy`);
  resuming with another policy is refused. Code: `run_policy.py`.
- The seed value and the retry policy are to be declared in the preregistration (they are
  not frozen until the author writes them there).

## Prompt caching (Anthropic, optional, off by default)

Anthropic prompt caching can be turned on per model to lower the bill of the Sonnet 4.6
runs. It changes billing and latency only: the model receives the same system prompt,
tools, messages and sampling parameters, so its answers are unaffected.

- **Off by default.** No model in `config/v2/models.yaml` sets it; with the key absent (or
  `off`/`false`) `ChatAnthropic` is built exactly as before and every request is
  byte-identical to the pre-caching one (`tests/v2/test_prompt_caching.py` checks this on
  the real request payload of a single-agent and a hierarchical case).
- **Turning it on:** add `prompt_caching: 5m` (or `1h`) under `sonnet-4.6` in
  `config/v2/models.yaml`. Only the `anthropic` provider accepts it; an `openai_compat`
  model with the key is refused at load time. Editing `models.yaml` changes the
  `models_yaml` config hash, so a run directory made with caching off cannot be resumed
  with caching on (use a new `--run-id`). `run.json` records `provider.prompt_caching`
  (only when on).
- **Mechanism:** Anthropic automatic caching. One top-level `cache_control`
  (`{"type": "ephemeral"}`, plus `"ttl": "1h"` for 1h) is sent with every request of that
  model (`ChatAnthropic(model_kwargs=...)`), for the orchestrator, the evidence agents and
  the forced last call alike. The API places the breakpoint on the last cacheable block and
  moves it forward as the ReAct conversation grows, so each call reads the previous call's
  prefix (tools + system + earlier turns) and writes only the new turns. No block-level
  markers are added and no message is rewritten.
- **Limits (Anthropic docs, checked 2026-12-17):** prefixes under 1,024 tokens are not
  cached for Sonnet 4.6 (silently; both cache counters stay 0), so the first call of a short
  evidence agent may run uncached. The lookback window is 20 blocks per breakpoint; one
  ReAct turn adds two or three positions, well inside it. A call whose tool list differs
  (the forced last call without tools, a different evidence agent) does not share the
  prefix and writes a new entry. Writes cost 1.25x the input price (5m) or 2x (1h); reads
  0.1x; reads refresh the 5m TTL, which covers the seconds between calls of one case.

### Token counters with caching

`counters` of a case record (single, hierarchical and B2):

| Counter | Meaning |
|---|---|
| `input_tokens` | Every prompt token of every LLM call of the case: uncached + cache writes + cache reads. This is LangChain's `usage_metadata.input_tokens` (Anthropic's raw `input_tokens` field holds only the uncached part; LangChain adds the cache fields back). Same quantity with caching on or off and across providers; the budget `max_input_tokens` checks it, so caching cannot change when a case stops. |
| `cache_creation_input_tokens` | Part of `input_tokens` written to the cache (sum of the 5m and 1h writes). |
| `cache_read_input_tokens` | Part of `input_tokens` read from the cache. |
| `output_tokens` | Generated tokens. |

The two cache counters appear only when the provider reports them (Anthropic always does,
with 0 when caching is off; an OpenAI-compatible server may report `cache_read` for its own
prefix cache). Token comparisons across arms (constitution section 3, item 5) use
`input_tokens` and `output_tokens`, which do not depend on caching; the cache counters only
feed the cost.

### Cost per case

Prices live in `config/v2/pricing.yaml` (Sonnet 4.6: 3 USD/MTok input, 15 USD/MTok output,
cache write 1.25x (5m) or 2x (1h), cache read 0.1x). `reporting/cost.py` prices a run:

```bash
uv run python -m agent_v2.reporting.cost experiments/v2/runs/<run_id> [--json]
```

cost = (input - writes - reads) x p_in + writes x p_in x m_write + reads x p_in x 0.1 +
output x p_out; `usd_no_cache` prices the same tokens with no caching (the cost of the same
run with caching off).

## Reporting (RDS-070)

`reporting/macros.py` turns run directories into LaTeX macros and a booktabs table, with no
LLM, API or KG access:

```bash
uv run python -m agent_v2.reporting.macros experiments/v2/runs/<run_a> experiments/v2/runs/<run_b> \
    --out ../docs-r3l1nd4/generated/results_macros.tex \
    --table-out ../docs-r3l1nd4/generated/results_table.tex
```

- Names: `res-<split>-<arm>-<model>[-p<level>]-<metric>-<dataset>-<system>`, e.g.
  `\NUM{res-test-a2-gptoss120b-ac1-re2-ob}`. Metrics: `n`, `nreps`, `ac1`, `ac3`, `avg5`
  (non-scored outcomes count as misses), `ans-n`, `ans-ac1`, `ans-ac3`, `ans-avg5`
  (answered view), `nscored`, `nff`, `nerr`, `nabst`, `nnoinc`, `tokin`, `tokout`, `tok`,
  `wall` (per case). The `res-` prefix keeps them apart from the baseline macros of the docs
  repo (`generated/macros.tex`); both files load in either order after `shared/todo.tex`.
- Every value is preceded by `% <path> | <key> | <commit> | sha256:<hash>` lines (hash of
  the LF-normalized file, equal to the committed blob).
- Unit of analysis is the case: repetitions of a case are averaged first; each model is a
  separate group (factor), never a replicate.
- Refused: test split without `--allow-test`; runs of one arm with different config hashes;
  cases outside the declared split; unbalanced repetitions; sources not committed without
  `--allow-dirty`; overwriting a file this tool did not write.

## Statistics (RCE-050)

`stats/compare.py` computes the statistics of spec 008 §4 / plan §4 / preregistration §6 from
run directories, with no LLM, API or KG access. Loading and validation are those of
`reporting/macros.py` (same split guard, configuration check, balanced repetitions and
per-case averaging, `case_hit_table`); `stats/methods.py` holds the pure functions (exact
McNemar, Holm, stratified cluster bootstrap, TOST, rank-1 agreement).

```bash
uv run python -m agent_v2.stats.compare experiments/v2/runs/<A2 run> experiments/v2/runs/<A4 run> [...] \
    --out experiments/v2/results/<name>.json --md-out experiments/v2/results/<name>.md \
    [--pair A2:A4 ...] [--primary A2:A4] [--seed 20261216] [--resamples 10000] \
    [--alpha 0.05] [--alternative two-sided|greater] [--tost-margin M] [--allow-test]
```

- Unit = case: repetitions of a case are averaged first; arms are paired only within one
  model (model = factor). Pairs are `FIRST:SECOND` (difference = first minus second); an
  arm may carry a perturbation condition, `A2:A2@neutral`. Default pairs (those present):
  `A2:A4` (primary, H1), `A1:A3` (fallback rule), `A2:A1`, `A4:A3` (H7), `A2:A7` (H6),
  `A9t-A2:A9t-A4` (H4).
- Refused: test split without `--allow-test`; paired arms whose case sets differ (pairing
  error); paired arms with different numbers of repetitions; unbalanced repetitions inside
  an arm; an explicit pair whose other arm has no runs for a model; sources not committed
  without `--allow-dirty`; overwriting a file this tool did not write.
- Open points of the preregistration are parameters, not decisions, and are listed in the
  output (`open_points`): alpha and seed (OPEN-7), H1 direction (OPEN-3), McNemar on
  averaged repetitions (OPEN-12), bootstrap scheme (OPEN-13), TOST margin (OPEN-15), Holm
  on sensitivity blocks (OPEN-2/4). The cross-model logistic regression / GEE (OPEN-16) is
  not implemented.

Results JSON, schema `rce050-stats/1` (sorted keys, floats rounded to 6 decimals, no
timestamps; identical inputs and parameters give an identical file):

| Key | Content |
|---|---|
| `schema`, `generator`, `commit` | schema id, `agent_v2.stats.compare`, short HEAD (`+dirty` / `nogit` with `--allow-dirty`) |
| `split`, `status`, `allow_test`, `warnings` | split of the runs; `development: ... NOT evaluation results` for dev; dirty-source note |
| `parameters` | unit and model rules, view and subset definitions, `bootstrap` {`resamples`, `seed`, `rng`, `ci_level`, `ci_method`, `cluster`, `strata`}, `alpha`, `primary_pair`, `primary_alternative`, `mcnemar_binarize_threshold`, `tost_margin_ac1`, `noise_rule_ac1` |
| `open_points` | OPEN-n of the preregistration that the values above stand in for |
| `inputs` | `registry` {`path`, `sha256`}; `runs[]` {`path`, `arm`, `model`, `condition`, `split`, `records`, `run_json_sha256`, `cases_jsonl_sha256`}; `code_sha256` {path: sha256} of the analysis code (all sha256 of the LF-normalized file) |
| `arms[]` | `arm`, `condition`, `model`, `reps`, `runs`, `n_cases`, `results`, `per_case_primary` {case_id: [hit@1..hit@5] averaged over repetitions} |
| `comparisons[]` | `first`, `second`, `model`, `role` (`primary` / `secondary`), `reps`, `n_cases`, `results` |
| `multiplicity` | `block` (the block whose p-values enter Holm), `confirmatory` and `secondary` {`method`, `alternative`, `alpha`, `tests[]` {`test`, `p`, `p_holm`, `reject_at_alpha`}} |
| `nondeterminism[]` | arms with >= 2 repetitions: `arm`, `model`, `runs`, `n_cases`, `reps`, `all_agree`, `modal_share_counts`, `pairwise[]`, `mean_pairwise_agreement` |

`results` is `[view][subset][scope]`: view `primary` (non-scored = miss) or `answered`
(scored records only; pairs use cases answered by both arms), subset `all` or `quality_ok`,
scope `pooled` or `<dataset>-<system>`. A block is `null` when it has no case. An arm block
holds `n`, `n_clusters`, `n_strata`, `singleton_strata` and `metrics` {`AC@1`, `AC@3`,
`Avg@5`: {`estimate`, `ci`}}. A comparison block holds the same design counts, `first` and
`second` (metric means), `difference` {metric: {`estimate`, `ci`}}, `mcnemar_ac1` {`b` (first
hits, second misses), `c`, `n_discordant`, `p_two_sided`, `p_greater`, `p_less`,
`binarize`, `ties_at_threshold`}, `within_run_noise_ac1` (single repetition and |dAC@1| <
0.1, preregistration §6.6) and, with `--tost-margin`, `tost_ac1` {`margin`, `alpha`,
`ci_level`, `ci`, `equivalence_shown`, `wording`}. The wording is "not shown to be
equivalent" unless the (1 - 2 alpha) interval lies inside the margin.

Bootstrap: clusters (dataset, system, service, fault) are drawn with replacement inside
each (dataset, system, fault) stratum, as many as the stratum has; the statistic is the mean
over the drawn cases; one `PCG64(seed)` generator per call, strata and clusters in sorted
order, so every arm and pair with the same case layout uses the same resamples. On the dev
split (RE2-OB rep 1) each cluster is a single case.

Rules: downloaded data is untrusted (scripts run with `python -I`, nothing from `data/` is imported
or executed); the case registry is read by scoring code only, never by prompt-building code.

Tests: `uv run python -m unittest discover -s tests/v2 -t .` (offline, synthetic fixtures).
