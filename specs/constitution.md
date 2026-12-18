# Constitución del proyecto — TFG MAS-KG

> Principios e invariantes que **toda spec, plan y tarea de este repositorio deben
> respetar**. Si una decisión de implementación contradice la constitución, se cambia la
> decisión —no la constitución— salvo *enmienda* explícita y fechada al pie. Metodología
> de trabajo: **Spec-Driven Development (SDD) ligero**.

## 1. Tesis e hipótesis (el norte)

> Secciones 1, 3 y 7: rigen para v1 (`v1.0-online-boutique`). Para v2 las reemplazan las
> enmiendas del 2026-11-27 y del 2026-12-17 al pie; se conservan como historia.

- **Hipótesis:** un sustrato de memoria basado en Grafo de Conocimiento (KG) supera al
  vectorial (RAG) en razonamiento multi-salto y diagnóstico de causa raíz (RCA) en
  sistemas de microservicios.
- **Aporte (Etapa 1):** *un sistema multi-agente que razona sobre un KG determinista de
  la topología de servicios para RCA de fallos en microservicios, eliminando la
  alucinación estructural que sufre el RAG vectorial.*
- **Variable independiente única:** el sustrato de memoria (KG estructurado vs chunks
  vectoriales). Todo lo demás se mantiene constante o se aísla por *ablation*.

## 2. Encuadre (consultar con tutor)

- Online Boutique es un sistema distribuido **en runtime**, pero **monorepo** (no
  poly-repo). El KG es de **topología de servicios en runtime**, no de dependencias de
  código. El experimento es **RCA en runtime**.
- **Etapa 1** = microservicios/monorepo (núcleo del TFG). **Etapa 2** (futuro) = sistema
  poly-repo real (federación + sync incremental CI/CD).
- Detalle: `docs/planning/alcance_y_delimitacion.md`.

## 3. Invariantes de fairness del experimento (sagrados)

1. **Mismo LLM** en ambos sistemas: `config/llm.yaml` (anthropic / Claude Sonnet 4.6,
   T=0). Ningún sistema hardcodea modelo.
2. **Mismos artefactos fuente:** el MAS ve el KG + los mismos `observable_logs` que el
   corpus RAG indexó. Nada más.
3. **Mismas 12 consultas:** importadas de `BENCHMARKS` + `FAULT_SCENARIOS` (fuente única
   compartida con el runner del baseline).
4. **Mismo juez:** DeepSeek (`judge_rca`), mismo extractor de claims, mismo
   `detect_hallucination` contra el mismo snapshot del KG.
5. **Tokens comparados con honestidad:** el MAS reporta el **total agregado por
   diagnóstico** (todas las llamadas del loop), no la última.
6. **El KG no se toca** durante la evaluación (si se corrige, se re-corre también el
   baseline, que lo usa como oráculo).
7. **La memoria del MAS es *working memory*, no un canal de retrieval:** los agentes solo
   persisten hallazgos estructurados derivados del System KG dentro de un mismo
   diagnóstico — no hay almacén vectorial ni conocimiento externo recuperado. Así el MAS
   no gana un canal de información que el baseline no tiene.
8. **Acceso a logs — asimetría inherente, no ventaja (MAS-044):** ambos sistemas tienen los
   MISMOS logs de escenario como artefacto fuente — *verificado*: el corpus del baseline
   indexa los chunks `fault_log` de los 5 escenarios (`build_fault_log_chunks`), y el MAS
   usa los mismos `observable_logs`. El baseline los accede por **recuperación vectorial**
   (difusa, puede no recuperarlos); el MAS por **herramienta determinista**
   (`get_fault_logs`). Esa diferencia de *acceso* es precisamente la variable independiente
   (sustrato difuso vs. determinista), no un canal de información extra; el id de escenario
   es contexto realista de SRE (entrada de incidente), y el baseline también lo recibe.

## 4. Invariantes técnicos del KG (gotchas)

- **No existe label `:Service`**: cada servicio es un nodo cuyo label es su nombre
  PascalCase y que lleva propiedad `name`. Se matchea por `name`, no por `:Service`.
- `CALLS` es **una arista por método RPC** (puede haber aristas paralelas entre el mismo
  par de servicios).
- Las respuestas refieren servicios en minúscula k8s (`checkoutservice`); normalizar
  mayúsculas al matchear (reusar `build_service_vocab`).
- Cypher generado: **statements autónomos**, sin compartir variables; quitar líneas `//`
  antes de ejecutar. (Detalle completo en `CLAUDE.md`.)

## 5. Disciplina de alcance

- El **riesgo nº1 es el scope creep.** Nada de la Etapa 2 entra en la Etapa 1.
- "Sólido" = **una contribución nítida y aislada**, no un sistema con muchas piezas.
  Cada componente debe producir una métrica, una figura o una celda de tabla de
  resultados; si no, no se construye.

## 6. Flujo SDD

- **Spec antes que código.** Cada feature vive en `specs/NNN-nombre/{spec,plan,tasks}.md`.
  `spec.md` = QUÉ y POR QUÉ + criterios de aceptación; `plan.md` = CÓMO; `tasks.md` =
  tareas ordenadas y verificables.
- **`tasks.md` es la fuente de verdad de tareas.** Jira la **espeja** (no al revés).
- Commits siguen **Conventional Commits**.

## 7. Reproducibilidad

- T=0, **seed fija, 3 repeticiones**, snapshot del KG y del corpus versionados como
  evidencia. Un comando regenera resultados (meta de la fase de evaluación).

---

### Enmiendas
- **2026-06-24** — Constitución inicial (SDD ligero adoptado; `tasks.md` como fuente).
- **2026-11-27** — Enmienda v2 (spec `007-redesign-v2`, tarea RDS-001; aprobada por la
  autora). Responde a la revisión 1 (C1, C2, C4, C6, C10). Para todo trabajo v2 rige lo
  siguiente; las secciones 1, 3 y 7 quedan como historia de v1:
  - **§1 Variable independiente:** la fuente de conocimiento detrás de una interfaz de
    herramientas fija (KG, RAG, KG como texto, ninguna). Arquitectura, evidencia de
    telemetría y modelo se mantienen constantes dentro de cada comparación pareada.
  - **§3.1 Modelo:** el mismo modelo dentro de cada comparación pareada; el modelo es un
    factor experimental, nunca una réplica.
  - **§3.2-3.3 Artefactos y consultas:** los mismos casos de RCAEval, la misma caché de
    evidencia L0 y la misma ventana temporal para todos los brazos.
  - **§3.4 Juez:** ningún LLM en la cadena de puntuación. Métricas deterministas (AC@k,
    Avg@5 contra la etiqueta de inyección de RCAEval; salida estructurada verificable).
  - **§3.6 KG como oráculo:** el KG nunca puntúa respuestas. Se valida contra una
    referencia independiente (trazas del período normal + anotación manual adjudicada).
  - **§3.7 Memoria de trabajo:** se elimina junto con el agente de persistencia.
  - **§7 Reproducibilidad:** repeticiones solo en un subconjunto pre-declarado,
    promediadas por caso; unidad de análisis = caso de inyección; bootstrap por grupos.
    *(Reemplazado por la enmienda del 2026-12-17.)*
  - Los artefactos de v1 no se modifican; sus correcciones van a `experiments/v1_errata/`.
- **2026-12-17** — Ajuste de la enmienda v2 a las decisiones de la autora del 2026-12-16
  (spec 008, RCE-011/RCE-013; `experiments/v2/preregistration.md` §4.1, §6.6 y bloque
  "Resolved on 2026-12-16"; OPEN-23). Responde a C4. Para todo trabajo v2:
  - **§3.2-3.3 Entrada de caso (opción C):** todo brazo con LLM recibe la misma entrada
    de caso reducida (id de caso, tiempo 0 = inyección, ventanas, candidatos, servicio de
    entrada, entidades con su tipo y marca de candidato, disponibilidad de cada señal),
    sin ítems de evidencia, sin lista de entidades anómalas, sin onsets y sin
    pre-ranking. La evidencia solo se alcanza por las herramientas de cada arquitectura;
    el pre-ranking solo existe como brazos sin LLM (A8, A8b). "La misma ventana" se
    entiende por variante de caché: análisis principal a 600/600 s; controles sanos y su
    comparación (`control360`, `case360`) a 360/360 s.
  - **§7 Reproducibilidad (reemplaza el punto §7 de la enmienda del 2026-11-27):** T=0 y
    semillas fijas declaradas en el preregistro. Los brazos principales corren **3
    repeticiones por caso** (preregistro §4.2: A2, A4 y B2); las repeticiones se promedian
    por caso antes de cualquier prueba; unidad de análisis = caso de inyección;
    remuestreo por grupos (sistema, servicio, fallo). Si A1, A3 y los brazos adicionales
    también llevan 3 repeticiones, y si sigue existiendo el subconjunto de no determinismo
    (20 casos x 3), queda abierto (OPEN-10) y se fija en el preregistro antes del tag
    `v2.0-redesign-prereg`.
