# Tasks — 004 · Benchmark v2

> **Fuente de verdad** de las tareas. Jira la espeja. ID = `BEN-NNN`. Cada tarea
> lleva su **Done** verificable. Gobernado por `spec.md` / `plan.md`.
> Spec aprobada con correcciones el 08-07-26 (D1-D4).

**Leyenda:** `[ ]` pendiente · `[~]` en progreso · `[x]` hecho · `[!]` bloqueada.

---

## B-M0 — Prerequisito: KG base v2 (D4)

- [x] **BEN-000** Corregir el parser de RpcMethod en `phase1_proto_parser.py`
  (los `rpc ... {}` inline cortan el bloque de servicio en la primera `}`):
  escaneo por balance de llaves en lugar de regex de bloque. Regenerar el KG
  base (3 fases `--execute` en orden) y documentar el delta v1->v2.
  **Done:** `parse_proto` devuelve 15/15 metodos; grafo regenerado 08-07-26:
  73 nodos (v1: 67), EXPOSES 15 (v1: 9), CALLS intacto (20), resto identico;
  `mas_smoke.py` ALL GREEN; delta anotado en el punteo del capitulo KG. ✓

## B-M1 — Set de evaluacion v2 → **CA1, CA2**

- [x] **BEN-001** Disenar e inyectar S6-S10 (plan §2): mecanismo por escenario,
  captura de `observable_logs`, reversion verificada del cluster.
  **Done:** 5 escenarios completos (S6-S10), cada uno con inyeccion real,
  logs crudos archivados en `raw_captures/`, JSON destilado en
  `experiments/fault_scenarios/`, y reversion verificada. No se capturaron
  todos en una misma sesion (se hicieron en 3 sesiones distintas, 09-11 jul)
  pero cada uno individualmente cumple mecanismo + captura + reversion.
  *Avance 09-07: S10 completo (inyeccion real 14:52-15:01 UTC, hipotesis del
  fallo silencioso CONFIRMADA: 109/109 checkouts OK con warnings de email;
  capturas crudas en raw_captures/; revertido y verificado). Hallazgo previo:
  el cluster llevaba 111 dias con redis-cart a 0 replicas (residuo de S1) —
  restaurado antes de la sesion de capturas.*
  *Avance 10-07: S8 completo (inyeccion real 14:00-14:08 UTC via kubectl set env
  SHIPPING_SERVICE_ADDR=shipingservice:50051; asimetria confirmada: 76 checkouts
  fallidos con DNS "server misbehaving" mientras el GetQuote del frontend sirvio
  con normalidad — /cart 0.01% fallos; capturas crudas s8_* archivadas; revertido
  y verificado: env var restaurada, pods Running).*
  *Avance 10-07: S6 completo (currencyservice, latencia por CPU limit). Hallazgo
  metodologico: el primer intento (kubectl patch CPU 200m->50m, 15:53-16:31 UTC)
  no produjo sintoma observable — el pod nuevo nunca paso el liveness probe (grpc
  timeout=1s) y Kubernetes siguio enrutando el 100% del trafico al replica viejo
  sano (RollingUpdate no mata el pod disponible hasta que el nuevo esta Ready);
  quedo 31 min en CrashLoopBackOff sin impacto real, evidencia archivada igual
  para transparencia. Segundo intento con limite mas moderado (200m->100m,
  request 100m->50m, 16:32-17:19 UTC) si funciono: latencia real y medible
  (gaps de conversion 100-960ms vs 3-74ms sano; /product hasta 1319ms vs
  561-931ms baseline; /cart/checkout hasta 4065ms por N+1 llamadas Convert
  secuenciales en PlaceOrder) sin crash loop sostenido (solo near-misses de
  probe). Capturas crudas s6_* archivadas; revertido a 100m/200m y verificado
  (rollout exitoso, pods Running, latencia vuelta a rango sano). Destilado en
  `experiments/fault_scenarios/s6_currencyservice_latency.json`. Pendientes:
  S7, S9.*
  *Avance 10/11-07: S7 completo (recommendationservice, OOM real). Hallazgo
  critico independiente del fallo inyectado: el manifest VANILLA (git-tracked,
  no tocado) ya es fragil en este cluster — el import de grpc+opentelemetry
  tarda ~60-90s bajo el request/limit de CPU declarado (100m/200m), pero las
  probes no tienen initialDelaySeconds y timeoutSeconds=1 por defecto, asi que
  el pod entra en CrashLoopBackOff cronico (206+ reinicios historicos, por
  timeout de probe, NO por OOM) de forma INTERMITENTE e independiente de
  cualquier cosa que hagamos. Se parcheo temporalmente initialDelaySeconds=100/
  timeoutSeconds=3 solo para obtener ventanas estables de baseline y fallo
  controlado; revertido integramente despues (probes y recursos vuelven a
  hacer diff vacio contra el manifest git-tracked). Fallo real: limite de
  memoria 450Mi->28Mi (450Mi->48Mi no alcanzo — el pod se estabilizo por
  debajo del limite tras el arranque, sin OOM) -> OOMKilled real confirmado
  (exitCode 137, reason OOMKilled, distinto del SIGKILL por probe). Mismo
  confound que S6 (RollingUpdate no retira el replica viejo sano hasta que el
  nuevo esta Ready): se escalo el RS viejo a 0 con `kubectl scale rs` para
  forzar 0 endpoints listos y hacer visible el fallo. Frontend absorbe el
  fallo sin impacto HTTP (recommendations es best-effort en frontend/
  handlers.go): solo WARN logs, checkout sigue en 200 OK. Capturas crudas
  s7_* archivadas; destilado en
  `experiments/fault_scenarios/s7_recommendationservice_oom.json`.
  **Corregido 11-07:** decision del usuario fue arreglarlo. Se anadio
  `initialDelaySeconds: 90` + `timeoutSeconds: 5` a ambas probes en las 4
  fuentes del manifest (`kubernetes-manifests/recommendationservice.yaml`,
  `kustomize/base/recommendationservice.yaml`,
  `helm-chart/templates/recommendationservice.yaml`,
  `release/kubernetes-manifests.yaml`) y se aplico al cluster live (rollout
  exitoso al primer intento, 1/1 Running, 0 reinicios, recursos intactos
  100m/200m CPU, 220Mi/450Mi mem). Es una desviacion deliberada del fork
  upstream de Google, documentada aqui: no cambia el comportamiento
  observable de la app, solo evita un falso crash-loop causado por un
  timeout de probe demasiado agresivo para el tiempo de arranque real del
  servicio. Deviations candidatas a anotar tambien en
  `docs/planning/desviaciones_perfil.md`.*
  *Avance 11-07: S9 completo (multi-fallo, adservice + currencyservice
  SIMULTANEOS). Reutiliza los mecanismos ya validados: adservice a 0 replicas
  (instantaneo) + patch de CPU en currencyservice (200m->100m limit,
  100m->50m request, mismos valores de S6). Confirmadas dos senales
  independientes: adservice constante (59 warnings "failed to retrieve ads"
  en 40s, 0 endpoints todo el tiempo) vs currencyservice intermitente (spikes
  puntuales 943-1598ms en /product entre respuestas sanas <200ms, gaps de
  200-760ms en logs de conversion vs sub-100ms sano). Checkout 0 fallos en el
  loadgenerator durante toda la ventana — ninguno de los dos fallos bloquea
  el flujo critico. Injeccion y reversion mas rapidas que en S6 (currencyservice
  estabilizo en ~2 min esta vez, sin necesitar forzar el RS viejo). Capturas
  crudas s9_* archivadas; revertido (adservice replicas 1, currencyservice
  100m/200m) y verificado (todos los pods Running, 0 warnings de ads
  post-reversion). Destilado en
  `experiments/fault_scenarios/s9_adservice_currency_multifault.json`.
  **BEN-001 completo: S6, S7, S8, S9, S10.***
- [x] **BEN-002** Curar ground truth de S6-S10 (RCA + blast radius verificado
  contra el KG) y registrarlos en `FAULT_SCENARIOS` con sus 3 preguntas c/u.
  **Done:** S6, S7, S9 anadidos a `FAULT_SCENARIOS_V2` en
  `agent/rag_corpus/scenarios.py` (S8, S10 ya estaban de sesiones previas);
  blast radius de los 3 verificado contra el KG real via Cypher
  (`MATCH (a)-[:CALLS]->(b) WHERE ...`): CurrencyService <- [Frontend,
  CheckoutService] (2 aristas CALLS de Frontend + 1 de CheckoutService),
  AdService <- [Frontend], RecommendationService <- [Frontend] — coincide
  exactamente con lo ya curado en los JSON destilados. `SCENARIO_FILENAMES`
  actualizado con las 3 entradas nuevas. Verificado programaticamente:
  `ALL_FAULT_SCENARIOS` = 10 escenarios (S1-S10), los 5 de V2 con exactamente
  3 `evaluation_questions` cada uno = 15 preguntas nuevas, y diff campo-por-
  campo entre `FAULT_SCENARIOS_V2` y cada JSON en `experiments/fault_scenarios/`
  da 0 diferencias (se corrigieron dos inconsistencias menores encontradas en
  el propio JSON de S9: timestamps placeholder "01:09:xx"/"01:08:xx" sin
  completar, y el provenance/nota de S7 que aun describia el fix de probes
  como "candidato" en vez de ya aplicado). `write_fault_scenarios()` corre
  limpio: 10/10 SKIP (ningun archivo se sobreescribe).
- [x] **BEN-003** Definir controles S0a-S0d: logs sanos con ruido real +
  preguntas con fraseo sintomatico + referencia "sin evidencia de fallo".
  **Done:** 4 controles registrados en `CONTROL_SCENARIOS`
  (`agent/rag_corpus/scenarios.py`) + JSON en `experiments/fault_scenarios/`,
  cada uno pareado con un escenario de fallo real ya existente y el MISMO
  fraseo sintomatico: S0a~S1 (CartService/Redis), S0b~S2 (CheckoutService/
  PostgreSQL, capturas nuevas 2026-07-11 02:48 UTC del cluster sano),
  S0c~S7 (RecommendationService, reusa el baseline ya capturado antes de
  inyectar S7) y S0d~S6 (CurrencyService, reusa el baseline de S6). Ruido real
  incluido (tasas de fallo de fondo del loadgenerator 0.01-2.35% acumuladas,
  declaradas explicitamente como ruido normal, no como sintoma). Diff
  campo-por-campo Python vs JSON = 0 (se corrigieron 3 inconsistencias
  menores de guion largo "—" vs "--"). 1 pregunta por control (no 3, a
  diferencia de los escenarios de fallo) = 4 preguntas nuevas, coincide con
  el desglose de `plan.md` (54 = 25 KG + 10 S1-S5 + 15 S6-S10 + 4 S0a-d).
  **Hallazgo critico del smoke del juez** (`agent/rag_agent/evaluation.py`,
  `judge_rca`/`_JUDGE_SYS`): con el prompt original, una respuesta evasiva
  ("no tengo suficiente informacion") puntuaba **1.0/1.0** contra una
  referencia de "sin fallo" — exactamente igual que una respuesta que
  confirma la salud del sistema citando evidencia real. Esto premiaba
  esquivar la pregunta en vez de verificar. Corregido anadiendo una regla
  explicita al prompt del juez: una respuesta evasiva debe puntuar
  root_cause_correct=false y completeness=0 SIEMPRE, sin importar si la
  referencia declara fallo o no-fallo — solo cuenta como correcta una
  confirmacion de salud que cite la misma evidencia que la referencia.
  Verificado con smoke de 3 casos (buena/alucinada/evasiva) contra DeepSeek
  antes y despues del fix, y con regresion contra una referencia S1 (con
  fallo real) para confirmar que el fix no rompe el scoring existente.
- [x] **BEN-004** `agent/benchmark_v2_builder.py`: plantillas KG (~25) con ground
  truth derivado por Cypher (plan §3) + referencias curadas de las segundas
  preguntas S1-S5 + ensamblado y freeze de `experiments/eval_set_v2.json`.
  **Done:** `experiments/eval_set_v2.json` congelado con **56 queries**
  (27 plantillas KG + 10 de S1-S5 + 15 de S6-S10 + 4 controles) — 2 mas que
  el estimado "~25"/"~54" del plan: la topologia real tiene 9 servicios con
  fan-in no trivial (no 8: EmailService y AdService si tienen 1 llamador cada
  uno en el grafo, aunque su impacto FUNCIONAL sea nulo per S5/S10 — ver nota
  de diseno abajo) y se sumo una plantilla extra de call_chain para cubrir el
  hallazgo real de S8 (Frontend tiene una ruta DIRECTA a ShippingService
  ademas de la via CheckoutService). Desglose por categoria (incl. las 7 v1
  dentro del conteo): blast_radius 9, call_chain 5, cross_db_traceability 4,
  failure_domain 3, criticality_fanin 2, dependency_depth 2,
  stateless_services 2 = 27.
  **Decision de diseno importante:** las 8 plantillas NUEVAS de blast_radius
  se redactaron como "¿qué servicios LLAMAN a X?" (hecho estructural, 100%
  derivable del grafo) y NO como "¿qué servicios PIERDEN FUNCIONALIDAD si X
  falla?" (frase de la v1 Q1, que solo es cierta por casualidad para
  CartService). Para AdService y EmailService la segunda frase seria
  **incorrecta por construccion**: S5 y S10 (ya verificados con inyeccion
  real) muestran que sus unicos llamadores (Frontend, CheckoutService)
  degradan con gracia y no pierden funcionalidad real. Mantener Q1 vieja
  intacta (v1 congelada) pero con cuidado de no repetir su ambiguedad en las
  nuevas.
  Las 7 queries v1 (Q1-Q7) y las 5 de escenario v1 en uso (S1-S5) se
  reutilizan **literalmente** (se llama a `rag_eval_runner.build_eval_items()`
  en vez de reimplementarlas) — diff campo a campo confirma 0 diferencias.
  Referencias curadas nuevas para las 5 segundas preguntas de S1-S5,
  verificadas contra el KG (ej. S1-Q2 y S3-Q2 reusan los mismos
  `ground_truth_blast_radius` ya curados; S2-Q2 deriva la misma columna/RPC
  que la Q3 vieja; S5-Q2 verificado con Cypher que AdService no tiene
  OWNS_DB/USES_DB).
  Taxonomia `fault_type` (red/recurso/codigo/multi/ninguno) asignada a las 10
  instancias de fallo: S1/S2/S4/S5/S7/S10=recurso, S3/S6=red, S8=codigo,
  S9=multi (S3 y S6 comparten "red" a pesar de que ambos mecanismos son CPU,
  porque el sintoma observable es degradacion de latencia sin caida dura, a
  diferencia de S1/S2/S4/S5 que son caidas completas).
  **Bug real encontrado y corregido durante la construccion:** varias
  plantillas nuevas (rutas Frontend->ShippingService, hojas de
  CheckoutService, profundidad Frontend->ProductCatalogService) devolvian
  filas duplicadas porque el grafo tiene **aristas CALLS paralelas por
  metodo RPC** (gotcha ya documentado en CLAUDE.md: CheckoutService->
  ShippingService via GetQuote Y ShipOrder; CheckoutService->CartService via
  GetCart Y EmptyCart; Frontend->ProductCatalogService via ListProducts Y
  GetProduct) — sin `DISTINCT` en la proyeccion (no en el objeto `path`,
  que es unico por arista), Cypher devuelve una fila por combinacion de
  aristas. Corregido en las 3 plantillas afectadas; verificado que no
  quedan duplicados en ningun `expected_services` de las 56 entradas.
  Verificado determinismo: 2 corridas consecutivas producen
  `experiments/eval_set_v2.json` byte-identico (diff vacio). v1 (`agent/
  rag_eval_runner.py`, `agent/rag_corpus_builder.py`) sigue importando y
  funcionando sin cambios.
- [x] **BEN-005** Flag `--queryset {v1,v2}` en ambos runners cargando el set
  congelado; default v1 byte-identico.
  **Done:** `--queryset v2 --dry-run` lista las 56 (`rag_eval_runner.py` y
  `mas_eval_runner.py`, verificado en ambos); sin flag, conducta v1 intacta
  (12 preguntas, mismo codepath `build_eval_items`). Tambien: `--subset`
  gana la opcion `controls` (antes solo benchmark/scenarios) para poder
  correr los S0a-d sueltos. Los archivos de salida (JSON + Markdown en
  rag_eval_runner; JSON + checkpoint `.partial.jsonl` en mas_eval_runner)
  llevan sufijo `__v2` cuando `--queryset v2` (componible con el sufijo de
  `--provider/--model` del grid multi-modelo), asi ninguna corrida v2 pisa
  los artefactos v1 congelados.
  **Bug real encontrado y corregido en `mas_eval_runner.py`:** las preguntas
  2a/3a de S1-S10 en v2 llevan ids como `S1-Q2`/`S6-Q3` (para que cada
  pregunta tenga un id unico), pero `get_scenario_logs()` busca por el
  `scenario_id` EXACTO (`S1`.."S10") en `ALL_FAULT_SCENARIOS` — pasar
  `S1-Q2` tal cual habria hecho que el MAS NO recibiera los logs del fallo
  para la 2a/3a pregunta de cada escenario (fallo silencioso: la busqueda
  simplemente no encuentra coincidencia). Corregido extrayendo el
  `scenario_id` base con regex (`re.sub(r"-Q\d+$", "", item["id"])`) antes de
  llamar a `mas.diagnose()`; verificado que las 6 bases (S1,S6,S7,S8,S9,S10)
  resuelven logs correctamente via `get_scenario_logs()`.
  `rag_eval_runner.py` no tiene este problema (no usa `scenario_id` para
  buscar logs, el RAG los recupera del corpus por similitud).

## B-M2 — Corpus v2 → **CA3**

- [x] **BEN-006** Corpus RAG v2: coleccion nueva con chunks de S6-S10 + logs
  sanos; v1 intacta.
  **Done:** coleccion nueva `rag_baseline_v2` (separada de `rag_baseline`,
  mismo ChromaDB en `experiments/chroma_db`) con **72 chunks** = los 63 de v1
  (proto 9, proto_rpc 15, proto_message 13, k8s_manifest 12, db_schema 5,
  topology 4, fault_log 5 de S1-S5) + **9 nuevos**: `fault_log` de S6-S10 (5,
  reutilizando `build_fault_log_chunks()` parametrizada con
  `FAULT_SCENARIOS_V2`) + `healthy_log` de S0a-S0d (4, artifact_type nuevo
  para distinguir logs de control de logs de fallo real en la recuperacion).
  v1 verificada intacta (63 chunks, sin cambios) despues de construir v2.
  `COLLECTION_NAME` parametrizado en `indexer.py`/`retriever.py`/
  `RagBaselineAgent` (default = v1, sin romper nada existente);
  `rag_corpus_builder.py` gana `--collection {v1,v2}` (default v1).
  Hallazgo lateral (no bug): al reindexar v1 para verificar, se confirmo que
  ya reflejaba el parser corregido de BEN-000 (`proto_rpc`=15, no 9) — la v1
  "congelada" en Chroma ya habia sido reconstruida tras ese fix en su
  momento; el conteo "9" que aparece en la tabla de tipos es solo el
  artifact_type `proto` (resumen por servicio), no el total de chunks de
  proto (37 = 9+13+15).
- [x] **BEN-007** Smoke end-to-end de 1 escenario nuevo (p. ej. S10) con RAG y
  MAS sobre Sonnet, 1 rep, juez activo.
  **Done:** las 3 preguntas de S10 corridas contra RAG (coleccion
  `rag_baseline_v2`) y MAS (MoE completo), Sonnet, juez DeepSeek activo.
  Ambos sistemas responden sin errores; scoring completo y sano en las 6
  corridas (halluc/F1/judge, sin NaN ni excepciones). MAS: 1.0/1.0/1.0,
  contrafactual `confirmed` en las 3, identifica correctamente EmailService
  y el mecanismo (connection refused, WARN no fatal en CheckoutService).
  RAG: 0.1/0.9/0.9 — la Q1 puntuo bajo porque el retriever (k=5) trajo el
  chunk sano de S0b (que por casualidad tambien contiene la frase "order
  confirmation email sent") en vez del `fault_log` real de S10, y el agente
  correctamente declaro "informacion insuficiente" en vez de alucinar —
  el juez (ya corregido en BEN-003) puntuo el hedge como incorrecto
  (root_cause_correct=false), tal como se espera. **No es un bug de la
  integracion**: es la primera evidencia real de un riesgo de recuperacion
  esperable en v2 (chunks de control y de fallo con frases superficialmente
  similares) que vale la pena mencionar en el capitulo de robustez.

## B-M3 — Grid factorial base → **CA4**

- [x] **BEN-008a** Correr las 2 celdas Sonnet (RAG y MAS), ~54×3, T=0, juez
  DeepSeek (background, MAS reanudable). Obligatorias (D2).
  **Done:** corrida 11-07-26. `experiments/rag_baseline_results__v2.json` y
  `experiments/mas_results__v2.json`, 56/56 sin items fallidos en ambos.
  Descriptivo (n=56, estadistica pareada formal pendiente de BEN-012):
  score medio RAG 0.451 vs MAS 0.825; acierto de causa raiz 41.1% vs 82.1%;
  ungrounded micro 8.8% vs 3.65%; blast-F1 0.497 vs 0.679 (se invierte
  respecto a v1, donde ganaba el baseline); latencia 17.0s vs 43.2s (2.5x);
  tokens de salida 723 vs 2741 (3.8x). Patron direccional consistente con v1
  (MAS ancla mejor, cuesta latencia/tokens).
  **Hallazgo critico (documentado en `docs/tfg/robustez_v2.md` §Z.3):** los 4
  controles sin fallo S0a-S0d (24 repeticiones combinadas) puntuan **0.0 en
  el 100% de los casos, en ambos sistemas**, por mecanismos distintos. RAG
  evade ("informacion insuficiente") o alucina inconsistentemente. MAS
  **confabula con total confianza citando logs ARCHIVADOS de otro escenario
  de fallo real como si fueran evidencia actual** — verificado linea por
  linea: S0a (control de S1) cita el timestamp/texto exacto del
  `observable_logs` de S1; S0d (control de S6) cita el de S3 (un escenario
  distinto al pareado). Causa raiz identificada en el codigo:
  `agent/mas/tools.py::get_fault_logs(scenario_id)` (grupo `LOGS_TOOLS`) es
  invocable por el LLM especialista con cualquier id que el mismo infiera,
  sin que el harness haya inyectado un `scenario_id` real (correcto para
  controles, ver BEN-005/007) y sin ninguna senal de que el log devuelto es
  un artefacto archivado, no evidencia en vivo. El contrafactual L3 nunca se
  invoco en estas 24 repeticiones (verifica estructura del grafo, no
  vigencia temporal del log). **No se corrige aqui**: `agent/mas/` (L0-L3,
  `mas-v1.0`) esta congelado por RNF2 — es un hallazgo genuino del sistema
  bajo prueba, no un defecto del arnes de evaluacion (que esta verificado
  correcto). Ver `docs/tfg/robustez_v2.md` para el analisis completo.
- [!] **BEN-008b** Celdas de modelos abiertos cuando haya proveedor (endpoint
  local o Groq/Gemini): smoke de tool calls del modelo + 2 celdas por modelo.
  **Done:** JSON sufijados por modelo anadidos; si ningun proveedor esta
  disponible al cierre, se declara y el claim multi-modelo pasa a trabajo
  futuro (D2).
  **Bloqueada 11-07-26:** el endpoint local (caido desde 08-07) no se pudo
  reparar; decision de la usuaria (11-07-26) es no esperarlo mas y seguir el
  plan con lo que ya se tiene. Se activa el fallback previsto en D2: el
  reclamo "aporta la arquitectura, no el modelo" pasa a trabajo futuro (el
  smoke de tool calling de los 3 modelos, 03-07, ya quedo validado y
  documentado — ver bitacora dia 8 — como evidencia de que el grid era
  tecnicamente viable, solo bloqueado por disponibilidad de infraestructura).
  El benchmark v2 cierra Sonnet-only si el acceso no se recupera; B-M4/B-M5
  proceden solo con Sonnet.
- [x] **BEN-009** Registrar costo/tiempo por celda (tokens, duracion, tasa de
  error de tool calls).
  **Done:** tabla en `docs/bitacora/9_sabado_11-07-26.md` §8 + campo
  `meta.cost_time` anadido a ambos JSON (post-proceso offline, sin re-llamar
  a la API). RAG: 1h09m59s de pared (timestamps de filesystem de
  `rag_v2_run.log`), 310757 tokens totales (189303 in / 121454 out), sin
  tool calls (no aplica). MAS: 2h11m21s de pared, 2782995 tokens totales
  (2322472 in / 460523 out, ~9x mas que RAG, dominado por el contexto
  acumulado de cada tool call), 1801 tool calls totales (10.7/rep).
  Tasa de error de tool calls: 0 ocurrencias de "tool failed" (el string que
  `agent/mas/tools.py::safe()` embebe ante una excepcion) en
  `mas_v2_run.log` — no es una tasa medida a nivel de ledger (esa traza no
  se persiste en el JSON de resultados), es la mejor evidencia disponible de
  que no hubo fallos de tool calling en las 168 repeticiones de la corrida.

## B-M4 — Condicion perturbada → **CA5**

- [x] **BEN-010** `rename_map` definitivo (alias plausibles) + `perturb_world.py`
  (queries/logs/corpus) + verificacion de 0 ocurrencias de nombres originales en
  el mundo perturbado.
  **Done:** `config/system_profile_perturbed.yaml` (copia + `rename_map` de 8
  servicios presentes en el subset perturbado: CartService->LedgerHub,
  CheckoutService->OrderGateway, CurrencyService->ExchangeCore,
  Frontend->WebEdge, RecommendationService->InsightEngine,
  ShippingService->DispatchService, AdService->PromoService,
  EmailService->NotifyService; alias plausibles, ninguno "ServiceA"). El
  perfil solo renombra el nombre canonico (confirmado leyendo
  `system_profile.py`: hosts/deployments/src_dir NO se renombran, son del
  repo real) asi que `agent/perturb_world.py` (nuevo) construye su propio
  mapa de superficie (18 entradas: 8 PascalCase + 8 forma k8s minuscula + 2
  hosts de infra `redis-cart`/`postgres-checkout` -> `ledger-cache`/
  `gateway-db`, unicos ligados 1:1 a un servicio renombrado) y renombra
  textualmente los 3 artefactos que el perfil NO cubre (contrato spec 003
  §5.4): el subset de 19 items de `eval_set_v2.json` (los unicos con
  inyeccion real: S6-S10 x3 + S0a-S0d x1) -> `eval_set_v2_perturbed.json`;
  los 9 JSON de escenario/control -> `experiments/fault_scenarios/perturbed/`;
  y el corpus RAG **completo** (72 chunks: proto/k8s/db_schema/topology/
  fault_log/healthy_log, no solo los logs de fallo, para que el mundo sea
  coherente) -> coleccion Chroma nueva `rag_baseline_perturbed`. Verificacion
  automatica (`verify_no_leaks`) confirma 0 ocurrencias de los nombres
  originales en los 3 artefactos: GREEN. Nota: los `id` internos de los
  chunks (p. ej. `proto_cartservice`) conservan el nombre original a
  proposito -- son solo claves de upsert en ChromaDB, nunca se muestran al
  LLM (`rag_agent/prompts.py::format_user_message` solo usa `.text`,
  etiquetado generico "[chunk N]"), asi que no constituyen una fuga real.
- [x] **BEN-011** Poblar KG perturbado (perfil spec 003, `--execute`), correr el
  subset (~19 queries) con Sonnet (+ el mejor modelo abierto disponible, D2) en
  ambas arquitecturas, restaurar el grafo base (pipeline con perfil default) y
  verificar con `mas_smoke.py`.
  **Done:** JSON perturbados por modelo/arquitectura + grafo base restaurado
  (smoke GREEN).
  **Nota 11-07-26:** dado BEN-008b bloqueada (endpoint local sin arreglo),
  probablemente esto corre Sonnet-only, no "Sonnet + el mejor abierto" — a
  revisar si el endpoint no vuelve antes de llegar a este punto.
  *Avance 11-07-26 (parte 1 de 4, a pedido de la usuaria — pausa antes de la
  corrida paga): KG perturbado poblado y verificado. Las 3 fases corrieron
  limpio con `--profile config/system_profile_perturbed.yaml --execute`
  (creado `knowledge_graph_perturbed/` para el output de Cypher, no existia).
  Verificado contra Memgraph: 73 nodos (identico al base), 20 aristas CALLS
  (identico al base), fan-in por servicio identico al base salvo el nombre
  (ProductCatalogService=3 sin cambio; DispatchService/ExchangeCore/
  LedgerHub=2 c/u, antes Shipping/Currency/CartService; el resto=1 c/u) —
  confirma que la perturbacion es puramente de nombres, la topologia real no
  se toco. 0 ocurrencias de los 8 nombres originales en el grafo (query
  directa).
  *Avance 11-07-26 (parte 2 de 4, wiring): `--perturbed` anadido a
  `rag_eval_runner.py` y `mas_eval_runner.py`. RAG: carga
  `eval_set_v2_perturbed.json` (19 items) y apunta la coleccion Chroma a
  `rag_baseline_perturbed`; el detector de alucinacion ya usa el KG activo
  (que ahora es el perturbado) sin cambios, tal como preveia plan.md §5.3.
  MAS: carga el mismo subset perturbado y llama a la nueva
  `patch_perturbed_logs()`, que sustituye el dict `mas.log_tools._BY_ID` con
  los 5 JSON de escenario renombrados (`experiments/fault_scenarios/
  perturbed/`) ANTES de correr — sin tocar ninguna linea de `agent/mas/`
  (RNF2): es un swap de datos desde el harness, no un cambio de logica.
  Verificado end-to-end: `get_scenario_logs("S6")` devuelve
  `"webedge... exchangecore healthy"` en vez del texto original. Regresion
  verificada: v1 (12 items) y v2 (56 items) siguen intactos en ambos
  runners, todo importa limpio.
  *Avance 12-07-26 (parte 3 de 4, corrida real): 19x3 preguntas corridas por
  la usuaria en RAG (19/19 limpio) y MAS (se corto una vez a los 3/19 por
  limite de uso de la API de Anthropic del workspace -- "regain access on
  2026-08-01", no relacionado al experimento; retomada desde el checkpoint
  sin perder trabajo, termino 19/19). Resultado (ver
  `docs/tfg/robustez_v2.md` §Z.6 para el analisis completo): ningun sistema
  colapsa (Δ score RAG=-0.060/-23%, MAS=-0.010/-1%; Δ causa raiz ambos
  -0.035 absoluto pero -15% RAG vs -5% MAS relativo) -- direccion favorece
  al MAS. Hallazgo nuevo mas fuerte que el Δ agregado: **ambos sistemas
  "recitan memoria" de forma directamente observable en las respuestas**.
  MAS repite el patron de Z.3 identico (cita S1/S3 archivados con SUS
  NOMBRES REALES, ya que `patch_perturbed_logs()` solo cubre S6-S10, fuera
  de alcance de BEN-010 — limitacion de diseno declarada, no oculta). RAG
  es el caso mas limpio: en el control S0a cita literalmente `CartService`
  aunque su corpus recuperado (`rag_baseline_perturbed`, verificado 0
  ocurrencias de nombres originales) solo tiene `LedgerHub` -- el nombre
  sale de conocimiento parametrico (entrenamiento sobre el repo publico
  real), no de lo recuperado. Confirmado con conteo: 25 menciones de
  nombres reales no renombrados en las respuestas del RAG perturbado
  (CartService x10, RecommendationService x5, CheckoutService x4,
  EmailService x3, ShippingService x2, CurrencyService x1). Hallazgo lateral
  (quirk, no bug de scoring): `unknown_mentions` en
  `rag_agent/evaluation.py::detect_hallucination` usa `.capitalize()` que no
  reconoce camelCase multi-palabra en minuscula -- solo afecta esa lista
  diagnostica, NO la metrica `ungrounded_rate` reportada (via
  n_hallucinated/n_unknown_entity, camino de codigo distinto); no se corrige
  para no invalidar comparabilidad con v1/v2 ya congelados.
  *Avance 12-07-26 (parte 4 de 4, cierre): grafo base restaurado (3 fases
  `--profile` default `--execute`) y verificado: 73 nodos, los 10 nombres
  reales de vuelta. `mas_smoke.py`: **ALL GREEN** (8/8 checks). BEN-011
  completo.*

## B-M5 — Analisis y reporte → **CA6**

- [x] **BEN-012** `experiments/benchmark_v2_analysis.py`: stats pareadas por
  modelo, Majority@3/Pass@3, FP-rate en controles, Δ base->perturbado, cortes
  por nivel de tarea y tipo de fallo. Offline puro, seeds fijas.
  **Done:** `comparison_v2.{json,md}` regenerables desde JSON congelados.
  Reutiliza las primitivas de `agent/mas_vs_baseline.py` (Wilcoxon/bootstrap/
  Cliff's δ/McNemar, misma semilla) copiadas deliberadamente (patron de
  `mas_vs_baseline_figures.py`: los scripts de `experiments/` no importan de
  `agent/`). Selftest 6/6 GREEN. Resultado real (n=56, Sonnet): **el efecto
  central de la tesis pasa a ser estadisticamente significativo con este n**
  (no lo era en v1 con n=12) — score juez Δ=+0.374 IC95%[0.257,0.490]
  p=0.0000 δ=0.50; blast-F1 Δ=+0.182 p=0.015 δ=0.30; causa raiz McNemar
  23/56 vs 47/56 p=0.0000; latencia/tokens tambien p=0.0000 (costo
  significativo, igual que v1). Majority@3/Pass@3: RAG 41%/46%, MAS 84%/88%.
  FP-rate en controles: **100% ambos sistemas** (formaliza el hallazgo de
  Z.3). Δ base->perturbado con Wilcoxon/CI95%/δ formal: ningun Δ de
  score/causa-raiz es significativo para ninguno de los dos sistemas (no
  colapsan), pero el aumento de *ungrounded_rate* SI es significativo en
  ambos (RAG p=0.0205, MAS p=0.0283) y el aumento de latencia/tokens del MAS
  bajo perturbacion tambien (p=0.018/0.011) — el MAS explora mas bajo el
  mundo renombrado. Cortes por task_level/fault_type: el MAS gana en TODAS
  las categorias, mas marcado en "red" (RAG 20% vs MAS 100% acierto) y
  "codigo" (33% vs 100%).
- [x] **BEN-013** Figuras v2: forest plot de Cliff's δ por modelo, FP en
  controles, base-vs-perturbado, Majority@3 vs Pass@3.
  **Done:** 4 figuras en `experiments/figures/` (`fig6_v2_cliffs_delta.png`,
  `fig7_v2_fp_controls.png`, `fig8_v2_perturbation.png`,
  `fig9_v2_majority_pass.png`), generadas por
  `experiments/benchmark_v2_figures.py` desde `comparison_v2.json` (mismo
  patron offline que `mas_vs_baseline_figures.py`, misma paleta). El forest
  plot es de un solo modelo (Sonnet) por BEN-008b bloqueada, declarado en el
  titulo de la figura.
- [x] **BEN-014** Borrador de la seccion de robustez y generalizacion
  (complementa `resultados.md`, decision D3).
  **Done:** `docs/tfg/robustez_v2.md` (Z.1-Z.7) actualizado con las
  estadisticas formales de BEN-012 (ya no solo descriptivas). Interpretacion
  honesta incluida: el MAS no gana en alucinacion micro (practicamente
  empatado con RAG), el aumento de tokens/latencia bajo perturbacion es
  significativo para el MAS (no es gratis explorar mas), y el hallazgo de
  Z.3/Z.6 (ambos sistemas fallan controles al 100%, MAS confabula con logs
  archivados) se mantiene como limite declarado, no oculto.

---

*Invariantes recordatorios: `mas-v1.0` y resultados v1 intactos (RNF2/RNF3); el
KG base se restaura tras la fase perturbada; todo analisis es offline sobre JSON
congelados (RNF4).*
