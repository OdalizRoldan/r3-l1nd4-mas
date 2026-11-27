# Tasks — 006 · Charla AWS: MAS-KG sobre Amazon Bedrock

> Provider portability and the deferred live Bedrock smoke test are summarized in `docs/provider-portability.md`. Historical talk results do not constitute an OpenTelemetry MAS-vs-RAG evaluation.

> **Fuente de verdad** de las tareas del feature. ID = `AWS-NNN`.
> Cada tarea lleva su **Done** verificable. Gobernado por `spec.md` / `plan.md`.

**Leyenda:** `[ ]` pendiente · `[~]` en progreso · `[x]` hecho · `[!]` bloqueada.

---

## A-M1 — Versionado

- [x] **AWS-001** Rama `feat/aws-bedrock-talk` creada desde `feat/otel-demo-profile`.
  **Done:** `git branch --show-current` -> `feat/aws-bedrock-talk` (10-10-26).
- [x] **AWS-002** Congelar el codigo de la charla en el tag `v1.1-aws-talk`.
  **Done:** tag anotado `aff405c` -> commit `aec7282`, empujado a `origin`
  (14-10-26); `v1.0-online-boutique` sin cambios.

## A-M2 — Provider Bedrock → **RF1, CA1**

- [x] **AWS-003** `langchain-aws` en las dependencias.
  **Done:** `langchain-aws 1.8.1`, `boto3 1.43.109` instalados con `uv add`.
  Efecto lateral: `langchain-core` 1.4.0 -> 1.6.7; ruta Anthropic re-verificada
  con la mini-replica (AWS-008).
- [x] **AWS-004** Provider `bedrock` en `config.py` / `llm.py` y bloque en
  `config/llm.yaml`; provider activo se mantiene en `anthropic`.
  **Done:** el cliente `ChatBedrockConverse` se construye y llega a Bedrock (la
  respuesta es un error de cuota de la cuenta, no del codigo).
- [x] **AWS-005** Formulario de caso de uso de Anthropic en Bedrock.
  **Done:** el error `Model use case details have not been submitted` desaparecio
  (10-10-26).
- [!] **AWS-006** Smoke test real sobre Bedrock (una consulta de fallo + un control).
  **Bloqueada:** todas las cuotas de inferencia de la cuenta en 0 (Service Quotas,
  10-10-26); `ThrottlingException` en 16 modelos y 4 regiones. Requiere caso de
  AWS Support. Al desbloquearse:
  `uv run python agent/talk_subset_runner.py --provider bedrock --model us.amazon.nova-pro-v1:0`.

## A-M3 — Mini-replica → **RF2, CA2**

- [x] **AWS-007** `agent/talk_subset_runner.py` (5 consultas x 1, modelo por CLI,
  CSV + JSON en `experiments/talk_subset/`).
  **Done:** smoke con `openai/gpt-oss-120b` sobre S4 -> CSV/JSON escritos.
- [x] **AWS-008** Correr la mini-replica con Sonnet 4.6 (Anthropic),
  `openai/gpt-oss-120b` y `Qwen/Qwen3.8-27B` (vLLM).
  **Done:** 3 CSV en `experiments/talk_subset/` (10-10-26), juez DeepSeek
  (`deepseek-chat` -> `deepseek-flash`). Observacion n=5 x 1:

  | Modelo | RCA fallos (4) | Control sano | Aristas alucinadas | Latencia media | Tokens in/out |
  |---|---|---|---|---|---|
  | Sonnet 4.6 | 4/4 | FP | 0/28 | 61.1 s | 100.6k / 22.1k |
  | Qwen3.8-27B | 3/4 (falla S8) | FP | 0/22 | 63.0 s | 66.8k / 19.4k |
  | gpt-oss-120b | 2/4 (falla S8, S9) | FP | 0/17 | 29.2 s | 65.6k / 16.7k |
- [x] **AWS-009** Tabla de la slide "que pasa al cambiar de modelo" a partir de los CSV.
  **Done:** tabla en AWS-008 y en `docs/charla_aws/guia_demo.md` §3.

## A-M4 — Demo → **RF3, CA3**

- [x] **AWS-010** `agent/talk_layer3_demo.py` (veredictos sin LLM).
  **Done:** S4 -> `redis-cart` REJECTED, `CartService` REJECTED, `PaymentService`
  CONFIRMED (10-10-26).
- [x] **AWS-011** Guia de la demo con comandos, guion y plan B.
  **Done:** `docs/charla_aws/guia_demo.md`; flujo probado el 10-10-26 (S4 en vivo
  51 s y CONFIRMED; Capa 3; UI grabada, escenario D: RAG 0/3, MAS-KG 3/3).
- [ ] **AWS-012** Checklist del dia: Memgraph v1 arriba (73/85), `.env` con
  `ANTHROPIC_API_KEY` y `DEEPSEEK_API_KEY`, URL vLLM vigente, HDMI.

## A-M5 — Charla

- [x] **AWS-013** Slides (estructura y cifras en `plan.md` §7; solo cifras del repo).
  **Done:** charla dada el sabado 10-10-26 en la UPB.
- [ ] **AWS-014** Dos ensayos cronometrados (<= 38 min).
- [x] **AWS-015** Teardown: sin recursos AWS facturables activos.
  **Done:** no se crearon recursos (Bedrock nunca llego a invocarse; sin Neptune).

## Fuera del dia de la charla

- [ ] **AWS-016** Seguridad de la cuenta: desactivar las access keys de mas de 3
  anos de `Admin` y `Administrador`; eliminar `my_test_user2`.
- [ ] **AWS-017** (Opcional) Spike de Neptune Analytics portando `blast_radius`.
