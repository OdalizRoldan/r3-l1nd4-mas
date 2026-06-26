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

## M4 — Capa 3: contrafactual + ablations + runner → **CA3, CA4**

- [ ] **MAS-040** `counterfactual.py` — `simulate_failure(svc)` determinista +
  autoverificación contra logs.
  **Done:** rechaza ≥1 hipótesis falsa en un escenario de prueba; cuenta hipótesis rechazadas.
- [ ] **MAS-041** Flags de ablation `--single-agent`, `--no-counterfactual`, `--no-memory`.
  **Done:** **CA3** — los 3 producen corridas válidas.
- [ ] **MAS-042** `mas_eval_runner.py` parametrizando el harness del baseline.
  **Done:** **CA4** — emite `experiments/mas_results.json` con el mismo esquema que
  `rag_baseline_results.json`.
- [ ] **MAS-043** Hardening: `recursion_limit`, manejo de errores de tool, logging JSONL,
  seed fija, fail-fast si el KG está vacío. **+ resiliencia de red** (lección de MAS-035:
  una caída de red colgó el SDK de Anthropic ~645s en una llamada): poner `timeout` +
  `max_retries` acotado al cliente LLM, y hacer el runner **reanudable** (guardar
  resultados parciales) para no perder corridas largas (clave para el eval 12×3 de M4).
  **Done:** corrida de ensayo 12×1 con juez sin sorpresas.
- [ ] **MAS-044** *(fairness, abierta desde M2)* Resolver cómo accede cada sistema a los
  logs de escenario. Hoy el MAS recibe `scenario_id` y llama `get_fault_logs(sid)`
  (acceso determinista por clave); el baseline recibe el mismo `scenario_id` pero accede
  a los logs por *retrieval* difuso. Ambos "tienen" los logs (fairness #2), pero la
  asimetría de *acceso* debe quedar explícita y justificada en la evaluación, o
  igualarse. **Done:** decisión documentada en `constitution.md`/`alcance` + reflejada en
  el runner.

## M5 — Congelamiento → handoff a O4

- [ ] **MAS-050** Tag `mas-v1.0`; a partir de aquí solo se evalúa.
  **Done:** tag en git + nota en bitácora.
- [ ] **MAS-051** Pista de redacción: diagrama del grafo LangGraph + flujo de un
  diagnóstico (S4) paso a paso → sección de Diseño del TFG.
  **Done:** ≥2 diagramas en borrador.

---

*Las tareas de evaluación comparativa (O4: estadística, ablations, figuras) viven en una
spec posterior `002-evaluacion`, no aquí.*
