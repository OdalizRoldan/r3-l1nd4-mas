# Model admission gate (spec 007 RDS-011)

Threshold 90% on each check; 10 tool-calling and 10 schema prompts (`agent_v2/providers/admission.py`, prompts sha256 `41eccb3e0d97`). Schema = strict (no code fence); the lenient rate removes one code fence and is reported for RDS-050 only.

| Model | Served as | Tool calling | Schema (strict) | Schema (lenient) | Status match | Admitted |
|---|---|---|---|---|---|---|
| mistral-small-4 | mistralai/Mistral-Small-4-119B-2603 | 100% | 100% | 100% | 9/10 | yes |
| gpt-oss-120b | openai/gpt-oss-120b | 100% | 100% | 100% | 10/10 | yes |
| qwen3.8-27b | Qwen/Qwen3.8-27B | 100% | 100% | 100% | 10/10 | yes |
| apertus-70b | RedHatAI/Apertus-70B-Instruct-2509-quantized.w4a16 | 0% | 0% | 100% | 9/10 | no |
| sonnet-4.6 | - | - | - | - | - | not run: Anthropic calls are billed; run after the author approves |

vLLM version, quantization and tool parser are not exposed by the proxy unless noted (`unknown`); the endpoint operator must fill them in. The endpoint URL is ephemeral and is not recorded.

## Notes (2026-12-11)

- apertus-70b (candidate): every tool-calling prompt got HTTP 400 from the server: "auto" tool
  choice requires `--enable-auto-tool-choice` and `--tool-call-parser`, i.e. the vLLM instance
  serving Apertus has tool calling disabled. This is an endpoint configuration, not a model
  result; it can be re-gated if the operator enables a tool parser. Its schema replies were
  valid JSON wrapped in a code fence (strict 0%, lenient 100%). Served as a w4a16 quantization.
- Status match (reported, not required; the gate checks format, not diagnosis): mistral-small-4
  and apertus-70b missed one expected status each.
- These notes are hand-written; re-running the gate regenerates the table above them only if
  this section is re-added.
- sonnet-4.6: not run (billed); run with `--models sonnet-4.6` after approval.
