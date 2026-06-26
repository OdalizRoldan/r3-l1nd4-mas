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

## M3 — Capa 2: MoE por modalidad + orquestador + memoria → **CA2**

- [ ] **MAS-030** `specialists.py` — agente **Topología** (refactor del navigator).
  **Done:** responde preguntas de topología en aislamiento.
- [ ] **MAS-031** `specialists.py` — agente **Logs** (cadena de errores de los logs).
  **Done:** extrae la secuencia causal de S1-S5.
- [ ] **MAS-032** `specialists.py` — agente **Estado/Persistencia** (OWNS_DB/USES_DB +
  esquemas + `certainty`).
  **Done:** responde preguntas de persistencia en aislamiento.
- [ ] **MAS-033** `orchestrator.py` — supervisor que enruta por tipo de pregunta y agrega
  `Finding`s; redacta RCA **solo con aristas citadas**.
  **Done:** un diagnóstico end-to-end pasa por ≥2 especialistas y agrega.
- [ ] **MAS-034** `memory.py` — store de `Finding` + volcado JSONL por corrida.
  **Done:** el JSONL refleja qué agente aportó qué.
- [ ] **MAS-035** Corrida E2E de las **12 consultas** (1 rep, sin juez).
  **Done:** **CA2** — 12/12 producen RCA sin intervención manual.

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
  seed fija, fail-fast si el KG está vacío.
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
