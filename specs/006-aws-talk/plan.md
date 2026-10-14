# Plan — 006 · Charla AWS: MAS-KG sobre Amazon Bedrock

> **COMO**. Gobernado por `spec.md`. Rama `feat/aws-bedrock-talk` (desde
> `feat/otel-demo-profile`); congelamiento en el tag `v1.1-aws-talk`.

## 1. Estado real del sistema (verificado contra el repo, no contra el paper)

| Componente | Valor real | Lo que decia el borrador de la charla |
|---|---|---|
| Runtime | Python >= 3.13, LangGraph 1.2.4 | Python 3.11, LangGraph 0.2.2 |
| Grafo | Memgraph 3.10.1 (MAGE), 73 nodos / 85 aristas | Memgraph 2.18 |
| LLM del sistema | `claude-sonnet-4-6`, T=0, sin seed | Claude 3.5 Sonnet, seed 42 |
| Baseline | ChromaDB + `nomic-embed-text` (Ollama) | `text-embedding-3-small`; Qdrant |
| Juez | DeepSeek (`deepseek-chat`) | — |
| Capa 0 | 8 tools Cypher (`list_services`, `find_callers`, `find_callees`, `get_rpc_methods`, `trace_path`, `blast_radius`, `get_databases`, `schema_of`) + logs | 4 plantillas |
| Capa 3 | `blast_radius` (alcanzabilidad upstream `CALLS*1..10`) contra la salud observada en logs: REJECTED si deja fallos sin explicar o predice caido un servicio sano | ShortestPath + DB_Lock/Schema_Mismatch |
| Categorias de fallo | `recurso`, `red`, `codigo`, `multi`, `ninguno` | Network/Resource/DB Locks/Schema |
| Escenarios | curados (no inyectados en vivo) | 5 inyecciones en vivo |

## 2. Migracion a Bedrock (RF1)

Todos los agentes construyen su modelo en un unico punto,
`agent/rag_agent/llm.py::create_llm_from_config`. La migracion se reduce a:

| Archivo | Cambio |
|---|---|
| `pyproject.toml`, `uv.lock` | `langchain-aws` 1.8.1 (arrastra `boto3`; `langchain-core` sube 1.4.0 -> 1.6.7) |
| `agent/rag_agent/config.py` | provider `bedrock`: sin API key (cadena de credenciales de AWS); region desde `AWS_REGION` o el YAML |
| `agent/rag_agent/llm.py` | rama `ChatBedrockConverse(model, temperature, max_tokens, region_name, config=botocore.Config(read_timeout, retries))` |
| `config/llm.yaml` | bloque `bedrock` (region, modelId por defecto `us.anthropic.claude-sonnet-4-6`) |

**Donde se cambia el proveedor** (para explicarlo en la charla):

1. `config/llm.yaml` -> `llm.provider: bedrock` mueve TODO el sistema (MAS y RAG).
2. O por CLI, sin tocar el YAML: `--provider bedrock --model <modelId>` en
   `mas_eval_runner.py`, `rag_baseline_agent.py` y `talk_subset_runner.py`.
3. Cambiar de modelo = cambiar solo el `modelId`. El grafo LangGraph, las tools,
   la Capa 3 y el conteo de tokens (`usage_metadata`) no cambian.

El provider activo queda en `anthropic` mientras la cuenta AWS tenga la cuota de
inferencia en 0 (ver §5).

## 3. Mini-replica (RF2) — `agent/talk_subset_runner.py`

- Subconjunto fijo del benchmark v2: `S4` (recurso), `S6-Q1` (red), `S8-Q1`
  (codigo), `S9-Q1` (multi), `S0a` (control sano). 1 rep.
- Scoring identico al de la tesis: reutiliza `mas_eval_item`.
- Salida: `experiments/talk_subset/subset__<provider>-<model>.{csv,json}`.
- Columnas: `rca_correct`, `control_fp`, `n_claims`, `n_hallucinated`,
  `n_unknown_entity`, `blast_f1`, `cf_verdict`, `specialists`, `n_tool_calls`,
  `latency_s`, `input_tokens`, `output_tokens`, `judge_score`.
- Modelos: Sonnet 4.6 (API de Anthropic), `openai/gpt-oss-120b` y
  `Qwen/Qwen3.8-27B` (endpoint vLLM, provider `local`). Bedrock en cuanto se
  levante la cuota (`us.amazon.nova-pro-v1:0`, `global.anthropic.claude-sonnet-4-6`).

## 4. Demo de la Capa 3 (RF3) — `agent/talk_layer3_demo.py`

Llama a `verify_hypothesis` (la funcion detras de la tool `verify_root_cause`)
sin LLM. Veredictos verificados el 10-10-26:

| Escenario | Hipotesis | Veredicto | Motivo |
|---|---|---|---|
| S4 | `redis-cart` (el falso positivo del RAG) | REJECTED | no explica la caida de CheckoutService, Frontend, PaymentService |
| S4 | `CartService` | REJECTED | no explica la caida de PaymentService |
| S4 | `PaymentService` | CONFIRMED | explica los tres fallos observados |
| S7 | `RecommendationService` (causa real, OOM silencioso) | REJECTED | los logs lo muestran "sano": limite conocido |
| S7 | `Frontend` | CONFIRMED | — |
| S9 | `CurrencyService` | REJECTED | no explica AdService: el verificador asume una sola causa |

S7 y S9 se muestran como limites honestos (coinciden con las criticas C7 y 7.1
de la revision).

## 5. Lecciones de la migracion (material para la slide)

1. **Un solo punto de construccion del LLM** hizo que la migracion fueran 4
   archivos y cero cambios de logica.
2. **Bedrock exige el formulario de caso de uso de Anthropic** antes de invocar
   Claude (`ResourceNotFoundException: Model use case details have not been
   submitted`). Una vez por cuenta.
3. **Cuotas de inferencia en 0 a nivel de cuenta.** En una cuenta personal con
   poco historial, todas las cuotas de inferencia (Claude, Nova, gpt-oss, Llama,
   Qwen, DeepSeek, Mistral, en todas las regiones probadas) aparecian con valor
   aplicado 0 frente a defaults de millones, incluidas las marcadas *not
   adjustable*. Sintoma: `ThrottlingException: Too many tokens per day` en la
   primera llamada. Solo se resuelve con un caso de AWS Support; hay que
   tramitarlo dias antes.
4. **Los modelos recientes se invocan por inference profile** (`us.` / `global.`),
   no por el ID base; el perfil `global.` es ~10% mas barato que `us.`.
5. **Claude en Bedrock se factura via AWS Marketplace**: los creditos
   promocionales pueden no cubrirlo.
6. **IAM:** basta con un usuario con `AmazonBedrockFullAccess`; el rol que ofrece
   la consola nueva no es necesario para la API Converse.

## 6. Neptune Analytics (mapeo; spike solo si sobra tiempo)

- La tool a portar es `blast_radius` (la que usa la Capa 3), no `get_shortest_path`.
- `trace_path` usa `*BFS`, sintaxis propia de Memgraph; en openCypher estandar
  hay que reescribirla (a verificar en el spike).
- Carga por CSV desde S3; borrar el grafo al terminar (cobra por hora).

## 7. Cifras para la charla (solo del repo)

Benchmark v2, 56 consultas x 3 reps, Sonnet 4.6, juez DeepSeek
(`experiments/comparison_v2.md`):

| Metrica | RAG | MAS-KG | Nota |
|---|---|---|---|
| Acierto segun referencia (por mayoria) | 23/56 | 47/56 | McNemar p < 0.001 |
| Score del juez | 0.451 | 0.825 | Wilcoxon p < 0.001 |
| Blast-radius F1 (n=37) | 0.497 | 0.679 | p = 0.015 |
| Tasa sin grounding (micro) | 8.80% | 3.65% | 2.4x menor; macro p = 0.145, no significativa |
| Alucinacion estructural (micro) | 0.83% | 0.84% | sin diferencia en v2 |
| Controles sanos (declara "sin fallo") | 0/12 | 0/12 | ambos fallan |
| Latencia media | 17.0 s | 43.2 s | 2.54x |
| Tokens totales | 1 | 8.96x | |

Piloto de 12 consultas (`experiments/comparison_report.md`): alucinacion
estructural micro 4.57% -> 0.57% (el "8x" viene de aqui, no de v2). Ablaciones del
piloto (`comparison_ablations.md`): el agente unico (11/12) no pierde frente al MAS
completo (10/12).

La mini-replica (n=5 x 1) se presenta en una slide aparte con el rotulo
"observacion, no evidencia estadistica".

## 8. Riesgos

| Riesgo | Mitigacion |
|---|---|
| Cuota de Bedrock en 0 | Caso de soporte abierto; demo con API de Anthropic (mismo modelo) |
| Control sano falla en vivo | Mostrarlo como limite conocido, no esconderlo |
| Endpoint vLLM (ngrok) cambia de URL o cae | URL en `config/llm.yaml`; la comparativa ya corrida queda en CSV |
| `deepseek-chat` hoy es un alias que resuelve a `deepseek-flash` (V4.1) | Juez distinto al de los resultados congelados: declararlo; la mini-replica no se compara con v2 |
| Red del evento | Video de respaldo; la demo de la Capa 3 corre sin red |
