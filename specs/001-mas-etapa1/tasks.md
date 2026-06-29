# Tasks — 001 · MAS-KG Etapa 1

> **Fuente de verdad** de las tareas de ingeniería de la Etapa 1. Jira la **espeja**
> (no al revés). Marca `[x]` al cerrar cada tarea y referencia el commit. ID = `MAS-NNN`.
> Cada tarea lleva su **Done** (criterio verificable). Gobernado por `spec.md` / `plan.md`.

**Leyenda de estado:** `[ ]` pendiente · `[~]` en progreso · `[x]` hecho · `[!]` bloqueada.

---

## M0 — Setup ✅

- [x] **MAS-001** Crear rama `feat/mas-core` desde `dev` actualizado (no `main`: `dev`
  tenía lo último y `main` estaba atrás).
  **Done:** rama `feat/mas-core` creada y activa.
- [x] **MAS-002** `uv add langgraph` y pinear versión.
  **Done:** `langgraph==1.2.4` en `pyproject.toml`/`uv.lock`; import ok bajo `uv run`.
- [x] **MAS-003** Esqueleto `agent/mas/` (`__init__.py` que expone `KGTools`/`ToolResult`).
  **Done:** `uv run python -c "import sys; sys.path.insert(0,'agent'); import mas"` sin error.
  *(Nota: se importa `mas`, no `agent.mas` — `agent/` es la raíz de sys.path, sin `__init__`.)*

## M1 — Capa 0: herramientas deterministas ✅

- [x] **MAS-010** `kg_tools.py`: `list_services`, `find_callers`, `find_callees`,
  `get_rpc_methods`, `trace_path`, `blast_radius`, `get_databases`, `schema_of`. Cada una
  reusa `KGClient` y devuelve `ToolResult{tool, data, cypher, params}` (cita la consulta).
  **Done:** smoke en verde — `blast_radius("PaymentService") ⊇ {CheckoutService, Frontend}`;
  `trace_path("Frontend","PaymentService")` = `[Frontend, CheckoutService, PaymentService]`;
  `get_databases("CartService")` engine=Redis. *Cypher grounded en el esquema real
  introspeccionado (label `Database` con `{name, engine}`; CALLS con `method`/`k8s_port`).*
- [x] **MAS-011** `log_tools.py`: `get_scenario_logs(sid)` + `list_scenarios()` desde `FAULT_SCENARIOS`.
  **Done:** devuelve los 7 `observable_logs` de S4 sin reformatear.
- [x] **MAS-012** Smoke `agent/mas_smoke.py` (entry en `agent/` para que resuelvan los imports).
  **Done:** `uv run python agent/mas_smoke.py` → 8/8 ALL GREEN.

## M2 — Capa 1: KG-navigator (single agent) → **CA1** ✅

- [x] **MAS-020** `state.py`: `Finding{agent, claim, edges_cited, confidence}` +
  `MasDiagnosisResult` (schema-compatible con el baseline).
  **Done:** ambos serializan a dict (`as_dict`/`to_dict`).
- [x] **MAS-021** `navigator.py`: agente ReAct (`create_react_agent`) con las 9 tools de
  Capa 0, system prompt con tarjeta de esquema del KG + reglas anti-alucinación,
  `recursion_limit=25`. `load_llm_config()` → Sonnet 4.6, T=0. Tools adaptadas en
  `tools.py` con ledger de evidencia (registra el Cypher fuera del presupuesto de tokens).
  **Done:** verificado vía el E2E de S4 (navigator opera con tool-calls trazados). El
  spot-check de Q1/Q4/Q5 se absorbe en la corrida de 12 preguntas de M3 (MAS-035).
- [x] **MAS-022** `agent.py`: fachada `MasAgent.diagnose()` → `MasDiagnosisResult` con
  **tokens agregados** de todas las llamadas del loop (fairness #5) + ledger de evidencia.
  **Done:** corrida S4 = 5883/1075 tokens agregados, 5 tool-calls.
- [x] **MAS-023** E2E sobre **S4** (entity-blindness), `agent/mas_s4_e2e.py`.
  **Done:** **CA1 GREEN** — nombra a PaymentService (OOMKilled) citando
  `Frontend→CheckoutService→PaymentService`; NO culpa a redis/cart; aristas citadas
  reales en el KG. (El baseline había culpado a redis-cart en 2/3 reps.)

## M3 — Capa 2: MoE por modalidad + orquestador + memoria → **CA2** ✅

Patrón: **specialists-as-tools**. El orquestador (`orchestrator.py`) es un ReAct cuyas
tools consultan los 3 especialistas (`specialists.py`); cada consulta deja un `Finding`
en la working memory + suma sus tokens (agregación fairness #5). Tools por modalidad vía
`build_tools(..., only=...)`. Validado E2E sobre S4 en `agent/mas_moe_e2e.py` (GREEN: 3
especialistas consultados, nombra PaymentService, no culpa redis/cart, cita la ruta).

- [x] **MAS-030** `specialists.py` — agente **Topología** (navigator acotado a tools de
  topología vía `TOPOLOGY_TOOLS`).
  **Done:** en la corrida S4 trazó el grafo completo (11 tool-calls), sin inventar aristas.
- [x] **MAS-031** `specialists.py` — agente **Logs** (`get_fault_logs` + cadena causal).
  **Done:** en S4 extrajo el origen (paymentservice OOMKilled) y la propagación.
- [x] **MAS-032** `specialists.py` — agente **Estado/Persistencia** (`get_databases` /
  `schema_of` + `certainty`).
  **Done:** en S4 reportó "sin BD" como resultado *live*, sin inventar.
- [x] **MAS-033** `orchestrator.py` — supervisor que enruta y agrega `Finding`s; redacta
  RCA solo con lo reportado por los especialistas.
  **Done:** en S4 consultó **3** especialistas (≥2) y agregó → RCA correcto.
- [x] **MAS-034** `memory.py` — store de `Finding` + volcado JSONL (`experiments/mas_findings.jsonl`).
  **Done:** el JSONL tiene 1 línea por especialista con agente/claim/nº-aristas.
- [x] **MAS-035** Corrida E2E de las **12 consultas** (1 rep, sin juez) —
  `agent/mas_12q_smoke.py` (acepta subset `benchmarks`/`scenarios`).
  **Done: CA2 GREEN** — **12/12** producen RCA sin intervención manual (7/7 benchmarks +
  5/5 escenarios; los escenarios se re-corrieron tras una caída de red que cortó la 1ª
  pasada). Todos los escenarios consultaron ≥2 especialistas.

## M4 — Capa 3: contrafactual + ablations + runner → **CA3, CA4** ✅

- [x] **MAS-040** `counterfactual.py` — `simulate_failure(svc)` determinista (sin LLM) +
  `verify_hypothesis` que contrasta el set predicho de fallos vs. la salud observada en los
  logs. Test `agent/mas_counterfactual_test.py`.
  **Done: GREEN** — confirma las 5 causas raíz reales y **rechaza 3/3 hipótesis falsas**,
  incl. **S4·CartService** ("no explica el fallo de PaymentService") = el error del baseline.
- [x] **MAS-041** Flags de ablation + integración del contrafactual. El contrafactual se
  cableó como **tool `verify_root_cause`** del orquestador (el LLM la llama antes de
  responder; si REJECTED, reconsidera). Flags en `MasAgent`: `single_agent`,
  `counterfactual`, `memory`. Smoke `agent/mas_ablation_smoke.py` (4 configs sobre S4).
  **Done: CA3 GREEN** — las 4 configs producen corridas válidas y el contrafactual aparece
  solo donde corresponde (full/no-memory sí; single/no-cf no). Respuestas guardadas en
  `experiments/mas_ablation_s4.json`.
- [x] **MAS-042** `mas_eval_runner.py` — reusa `build_eval_items`/`_aggregate`/
  `overall_summary` del baseline + el mismo juez/detectores; flags de ablation; salida por
  config (`mas_results.json` / `mas_results_<tag>.json`).
  **Done: CA4 GREEN** — smoke (S1, 1 rep) emite `experiments/mas_results.json` con esquema
  idéntico al baseline. Preview S1: 0/5 alucinación, blast-F1=1.0, score juez=1.0,
  cf=confirmed, 3 especialistas. *(Nota: ~84s y 28 tool-calls/pregunta → el eval completo
  12×3 es largo/caro; ver MAS-043 resiliencia+reanudable antes de lanzarlo.)*
- [x] **MAS-043** Hardening + resiliencia de red.
  **Done:** (1) **Resiliencia**: `timeout=60` + `max_retries=2` *opt-in* en `llm.py`
  (leídos de cfg; el baseline nunca los setea → byte-identical) + inyectados por `MasAgent`
  y por el juez del runner — acota el cuelgue de ~645s visto en MAS-035. (2) **Runner
  reanudable**: checkpoint JSONL por pregunta (`<out>.partial.jsonl`) + `--fresh`;
  re-correr el mismo comando **retoma** lo no hecho (validado: 2ª pasada saltó las cacheadas
  sin re-llamar al LLM). (3) **Hardening**: fail-fast si el KG está vacío, guard de errores
  en cada tool (devuelve error como dato en vez de crashear), `try/except` por ítem (un
  fallo no mata la corrida, se reintenta en el resume). *Nota: "seed fija" no aplica al SDK
  de Anthropic; T=0 es el control de determinismo (con la inestabilidad ya documentada).*
- [x] **MAS-044** *(fairness, acceso a logs)* **Resuelto y documentado** como invariante #8
  en `constitution.md` §3. Decisión: la asimetría de acceso (baseline=retrieval vectorial
  difuso vs. MAS=`get_fault_logs` determinista) **es la variable independiente**, no una
  ventaja: ambos tienen los MISMOS logs como artefacto fuente — **verificado** que el corpus
  del baseline indexa los chunks `fault_log` de los 5 escenarios
  (`rag_corpus_builder.py:54`). El id de escenario es contexto realista de SRE y el baseline
  también lo recibe. **Done.**

## M5 — Congelamiento → handoff a O4

- [~] **MAS-050** Tag `mas-v1.0`; a partir de aquí solo se evalúa (no se cambia lógica).
  Bitácora día 6 escrita (`docs/bitacora/6_viernes_26-06-26.md`). **Pendiente del tag por la
  usuaria:** `git tag mas-v1.0` (Claude no ejecuta git en este repo).
- [x] **MAS-051** Pista de redacción: sección de Diseño del MAS en
  `docs/tfg/diseno_mas_moe.md` con **2 figuras Mermaid** (arquitectura + secuencia de un
  diagnóstico S4) + el ejemplo trabajado paso a paso con datos reales.
  **Done:** ≥2 diagramas en borrador.

---

*Las tareas de evaluación comparativa (O4: estadística, ablations, figuras) viven en una
spec posterior `002-evaluacion`, no aquí.*
