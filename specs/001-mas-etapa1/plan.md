# Plan técnico — 001 · MAS-KG Etapa 1

> **CÓMO** se implementa `spec.md`. Gobernado por `specs/constitution.md`. Secuenciado
> **por hitos y dependencias, no por fechas** (el deadline dejó de ser la restricción
> dura — ver `alcance_y_delimitacion.md` §5).
>
> **Supersede** el calendario de `docs/planning/fase3_mas_plan_implementacion.md`
> (que era dirigido por deadline); la arquitectura de aquel documento se mantiene y se
> condensa aquí.

## Framework

**LangGraph** (decisión de implementación libre — el "SPADE" del perfil es el motor de
ingesta determinista, ya implementado en `agent/kg_pipeline/`). Patrón supervisor +
subgrafos con estado; tracing LangSmith. Ref: `desviaciones_perfil.md` §C.

## Arquitectura (figura oficial del diseño — Etapa 1)

```
                          ┌──────────────────────────────┐     Respuesta final
   User Query ──────────▶ │  System Agent (orquestador)   │ ──▶ (RCA + aristas ──▶ User
                          └───────────────┬──────────────┘      citadas)
                                          │ enruta + agrega Findings
                                          │ ── antes de responder ──▶ Validación contrafactual
                          ┌───────────────┼───────────────┐         (Capa 3, determinista):
                          ▼               ▼               ▼          simulate_failure sobre el KG
                    Persistency         Logs          Topology       + compara síntomas predichos
                      Agent            Agent            Agent         vs logs observados → confirma
                          │               │               │          o rechaza la hipótesis
                          │               ▼               │
                          │        Logs observables       │      ← MoE por modalidad (TrioXpert)
                          │        (escenarios S1-S5)      │
                          └──────┐                  ┌──────┘
                                 ▼                  ▼
                  Capa 0 — herramientas deterministas (Cypher fijo, sin LLM)
                                        │
                                        ▼
                                   System KG  ◀── Repo Online Boutique (fases 1-3)

   Todos los agentes (orquestador + 3 especialistas) usan el MISMO LLM:
        Anthropic · claude-sonnet-4-6 · T=0   (fairness #1, constitution §3)
```

**División de trabajo (núcleo del aporte).** Las piezas deterministas (Capa 0 + Capa 3)
producen los **hechos verificados**; el **LLM** hace el **razonamiento** que no es un
cálculo fijo: entiende la pregunta en lenguaje natural, planifica qué herramientas llamar
y con qué argumentos, interpreta y **fusiona** la evidencia de las tres modalidades, forma
la hipótesis de causa raíz, y redacta el RCA. El LLM **no puede inventar topología** —toda
afirmación estructural viene de una tool—, y por eso queda *anclado*: ahí muere la
alucinación estructural que sufre el RAG. La comparación es justa porque **ambos sistemas
usan el mismo LLM para razonar**; lo que cambia es *cómo le llegan los hechos* (chunks
vectoriales difusos vs. herramientas deterministas sobre el grafo) — esa es la variable
independiente.

## Estructura de archivos

```
agent/mas/
  __init__.py
  kg_tools.py        # Capa 0 — herramientas Cypher deterministas (sin LLM)
  log_tools.py       # Capa 0 — acceso a observable_logs de los escenarios
  state.py           # Esquema de estado LangGraph + dataclass Finding
  navigator.py       # Capa 1 — agente único KG-navigator (ReAct)
  specialists.py     # Capa 2 — Topología / Logs / Estado
  orchestrator.py    # Capa 2 — supervisor + agregación
  memory.py          # Capa 2 — memoria de hallazgos por agente
  counterfactual.py  # Capa 3 — simulate_failure + autoverificación
  agent.py           # Fachada MasAgent.diagnose() -> DiagnosisResult
agent/mas_eval_runner.py   # harness parametrizado (mismo esquema que el baseline)
```

## Capa 0 — Herramientas deterministas

Cada tool = una consulta Cypher fija parametrizada; **cero LLM**. Devuelven
`{data, cypher, params}` para que la respuesta final **cite las aristas** usadas.

| Tool | Esencia Cypher | Para qué |
|---|---|---|
| `list_services()` | `KGClient.service_names()` | anclar entidades; evitar servicios fantasma |
| `find_callers(svc)` | `(a)-[:CALLS]->(svc)` | quién depende de mí |
| `find_callees(svc)` | `(svc)-[:CALLS]->(b)` | de quién dependo |
| `get_rpc_methods(a,b)` | prop. `method` de aristas paralelas | mecanismo del fallo |
| `trace_path(a,b)` | shortest path dirigido sobre `CALLS` | rutas Frontend→X |
| `blast_radius(svc)` | ancestros transitivos `(x)-[:CALLS*]->(svc)` | impacto en cascada |
| `get_databases(svc)` | `OWNS_DB` / `USES_DB` | persistencia heterogénea |
| `schema_of(db)` | `HAS_TABLE/HAS_COLUMN/HAS_SCHEMA` + `certainty` | hipótesis sobre datos |
| `get_scenario_logs(sid)` | (JSON) `observable_logs` del escenario | fairness: mismos artefactos |

## Capa 1 — KG-navigator (agente único)

ReAct sobre LangGraph con las tools de Capa 0, system prompt con la *tarjeta de esquema*
del grafo (taxonomía + gotchas de la constitución §4) y `recursion_limit` duro. Mismo
`load_llm_config()` → Sonnet 4.6, T=0. **Este agente ES la ablation `--single-agent`** —
se conserva intacto.

## Capa 2 — MoE por modalidad + orquestador + memoria

- **Topología** (= navigator): navega CALLS/EXPOSES.
- **Logs**: consume `observable_logs`, extrae la cadena de errores (timestamps, códigos gRPC).
- **Estado/Persistencia**: OWNS_DB/USES_DB + esquemas + `certainty`.
- **Orquestador** (supervisor): enruta por tipo de pregunta, agrega `Finding`s y redacta
  el RCA **solo con aristas citadas por los especialistas**.
- **Memoria** (`memory.py`): store de `Finding{agent, claim, edges_cited, confidence}`
  que persiste entre pasos y se vuelca a JSONL por corrida.

## Capa 3 — Validación contrafactual

`simulate_failure(svc)` **determinista, sin LLM**: quita el nodo del subgrafo en memoria
y recomputa alcanzabilidad → conjunto predicho de servicios rotos. Autoverificación:
*síntomas predichos* vs *logs observados* → `predicción ⊄ observado ⇒ hipótesis
rechazada ⇒ el orquestador revisa`. Medible por `--no-counterfactual`.

## Integración con la evaluación (habilita O4)

`mas_eval_runner.py` reusa el harness del baseline **parametrizando la fábrica del
agente**: 12 preguntas × N reps → hallucination + judge + blast-F1 → JSON + Markdown.
Salida `experiments/mas_results.json` con **el mismo esquema** que el baseline, para que
las figuras y la estadística se generalicen en vez de reescribirse. **Las 3 ablations
salen como flags** (no se retro-instalan).

## Hitos (DoD por hito)

| Hito | Contenido | Definition of Done |
|---|---|---|
| **M0** | Setup: rama, `uv add langgraph`, esqueleto `agent/mas/` | importa sin error |
| **M1** | Capa 0 (tools) + smoke contra Memgraph | asserts pasan (ver `tasks.md`) |
| **M2** | KG-navigator single + fachada + E2E sobre S4 | **CA1** |
| **M3** | MoE: especialistas + orquestador + memoria | **CA2** (12/12 E2E) |
| **M4** | Contrafactual + flags ablation + hardening + runner | **CA3, CA4** |
| **M5** | Congelamiento `mas-v1.0` → handoff a evaluación (O4) | tag + corrida de ensayo estable |

## Riesgos (señal temprana → respuesta)

- **Loop ReAct desbocado** → `recursion_limit` duro + "mejor respuesta hasta ahora".
- **Tokens del MAS ≫ baseline** → presupuesto por diagnóstico; es resultado reportable
  (la hipótesis es precisión, no economía).
- **No-determinismo a T=0** (ya visto en baseline) → 3 reps + reporte de varianza; el
  contrafactual determinista amortigua la varianza del veredicto.
- **MoE no supera al single-agent** → hallazgo honesto y publicable (la ablation lo aísla).
- **Memgraph vacío a mitad de corrida** → `list_services()` fail-fast al arrancar.
