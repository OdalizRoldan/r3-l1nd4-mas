# Model admission gate (spec 007 RDS-011)

Threshold 90% on each check; 10 tool-calling and 10 schema prompts (`agent_v2/providers/admission.py`, prompts sha256 `41eccb3e0d97`). Admission uses the runner's envelope rule (`closed_set.extract_reply_json`, author's decisions 2026-12-28/29): one code fence and/or text before a JSON object that ends the reply are removed before parsing, for every model; the strict rate (bare JSON only) is reported only.

| Model | Served as | Tool calling | Schema (strict) | Schema (runner rule) | Status match | Admitted |
|---|---|---|---|---|---|---|
| mistral-small-4 | mistralai/Mistral-Small-4-119B-2603 | 100% | 100% | 100% | 9/10 | yes |
| gpt-oss-120b | openai/gpt-oss-120b | 100% | 100% | 100% | 10/10 | yes |
| qwen3.8-27b | Qwen/Qwen3.8-27B | 100% | 100% | 100% | 10/10 | yes |
| apertus-70b | RedHatAI/Apertus-70B-Instruct-2509-quantized.w4a16 | 0% | 0% | 100% | 9/10 | no |
| sonnet-4.6 | claude-sonnet-4-6 | 100% | 60% | 100% | 10/10 | yes |

vLLM version, quantization and tool parser are not exposed by the proxy unless noted (`unknown`); the endpoint operator must fill them in. The endpoint URL is ephemeral and is not recorded.

## Notes (2026-12-11)

- apertus-70b (candidate): every tool-calling prompt got HTTP 400 from the server: "auto" tool
  choice requires `--enable-auto-tool-choice` and `--tool-call-parser`, i.e. the vLLM instance
  serving Apertus has tool calling disabled. This is an endpoint configuration, not a model
  result; it can be re-gated if the operator enables a tool parser. Its schema replies were
  valid JSON wrapped in a code fence (strict 0%, lenient 100%). Served as a w4a16 quantization.
- Status match (reported, not required; the gate checks format, not diagnosis): mistral-small-4
  and apertus-70b missed one expected status each.
- sonnet-4.6: not run then (billed); run on 2026-12-28, see below.

## Notes (2026-12-28)

- sonnet-4.6 (claude-sonnet-4-6, Anthropic API): tool calling 10/10. Schema: 6/10 replies were
  a bare JSON object; the other 4 (gate-05, 06, 09, 10) were the same valid JSON wrapped in a
  ```` ```json ```` fence. Under the strict rule (no fence) it was not admitted (60% < 90%).
- Author's decision (2026-12-28), preregistered before the freeze: the runner and the gate
  remove one code fence that wraps the whole reply before parsing
  (`agent_v2.scoring.closed_set.strip_one_fence`), for every model and arm; nothing else is
  repaired. The open models were already 100% strict, so their admission does not change;
  sonnet-4.6 is admitted under this rule. Runs record `counters.envelope`.
- Extended (author's decision 2026-12-29): text before a JSON object that ends the reply is
  also removed (`closed_set.extract_reply_json`), after a Sonnet 4.6 smoke run whose final
  replies were reasoning followed by valid JSON. Same code path for every model; in 698
  final replies of the existing gpt-oss-120b dev runs it changes no outcome. The admission
  table above is unchanged by the extension (no gate reply had text before its JSON).
