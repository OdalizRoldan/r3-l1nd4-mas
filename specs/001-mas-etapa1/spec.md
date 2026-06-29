# Spec — 001 · MAS-KG Etapa 1 (Objetivo 3)

> **QUÉ** se construye y **POR QUÉ** — sin el CÓMO (eso está en `plan.md`). Gobernado por
> `specs/constitution.md`. Estado: activo. Última actualización: 2026-06-24.

## Propósito (POR QUÉ)

Construir el **sistema propuesto (MAS-KG)**: el grupo experimental que se compara contra
el baseline RAG (grupo de control, ya congelado en la Etapa 2 del trabajo). Cierra el
**Objetivo 3** y habilita el **Objetivo 4** (evaluación comparativa).

## Capacidad de cara al usuario (QUÉ)

Un **orquestador conversacional ("System Agent")** recibe una pregunta sobre un fallo
específico del clúster y devuelve un **RCA** que identifica la **causa raíz**, el **blast
radius** y el **mecanismo** del fallo, **citando las aristas del KG** que sustentan cada
afirmación (trazabilidad verificable contra el grafo).

## Requisitos funcionales

- **RF1** — Razonar sobre el System KG (no sobre chunks de texto).
- **RF2** — Capa de herramientas deterministas de navegación del grafo (Cypher fijo, sin LLM).
- **RF3** — Especialistas por **modalidad de señal**: Topología, Logs, Estado-persistencia.
- **RF4** — Orquestador que enruta según el tipo de pregunta, agrega hallazgos y redacta
  el RCA **citando aristas**.
- **RF5 — Memoria de trabajo por agente** (working memory): persistencia de *hallazgos
  estructurados* entre pasos de un mismo diagnóstico — `Finding{agent, claim,
  edges_cited, confidence}`. Cuaderno efímero por consulta, **no** un almacén vectorial
  ni una fuente de conocimiento; solo contiene lo derivado del System KG. Se vuelca a
  JSONL para reproducibilidad. (Ver RNF2 y `constitution.md` §3.)
- **RF6** — **Validación contrafactual determinista**: simular la caída de un servicio
  sobre el grafo y autoverificar la hipótesis contra los logs observados.
- **RF7** — Responder las **12 consultas de evaluación** (7 benchmark KG + 5 escenarios
  de fallo).
- **RF8** — **Flags de ablation** cableados desde el inicio: `--single-agent`,
  `--no-counterfactual`, `--no-memory`.
- **RF9** — Runner que emite JSON con **esquema idéntico** al del baseline.

## Requisitos no funcionales / invariantes

- **RNF1 — Comparación equitativa (fairness).** El MAS y el baseline difieren *solo* en
  el sustrato de memoria (KG vs vector); todos los demás factores se mantienen idénticos
  según `constitution.md` §3 (mismo LLM a T=0, mismos artefactos fuente, mismas 12
  preguntas, mismo juez, **baseline no amputado**). Protege la validez interna del
  experimento: hace que cualquier diferencia medida sea atribuible al KG y no a un confound.
- **RNF2** — **MAS KG-puro**: sin retrieval vectorial; el vector es exclusivamente el baseline.
- **RNF3** — Determinismo en la capa de tools y en el contrafactual (cero LLM ahí).
- **RNF4** — Reproducibilidad: seed fija, 3 repeticiones, snapshot (constitución §7).
- **RNF5** — Captura por diagnóstico: tokens agregados, latencia total, nº de tool-calls,
  nº de hipótesis rechazadas por el contrafactual.

## Criterios de aceptación (medibles)

- **CA1** — El **MAS-single** resuelve el escenario **S4** (entity-blindness) citando la
  ruta `Frontend → CheckoutService → PaymentService`, con **0 alucinación estructural**
  en ese escenario — donde el baseline culpó a `redis-cart` en 2/3 reps.
- **CA2** — El MAS resuelve **12/12** consultas E2E sin intervención manual.
- **CA3** — Los **3 flags de ablation** producen corridas válidas.
- **CA4** — El runner emite `experiments/mas_results.json` con el **mismo esquema** que
  `experiments/rag_baseline_results.json`.
- **CA5** *(meta de O4, se mide en evaluación, no es cierre de O3)* — El MAS reduce la
  tasa de **alucinación estructural** frente al baseline con significancia estadística.

## Fuera de alcance (→ Etapa 2 / futuro)

Federación de KGs por repositorio · extracción SPADE/RIG desde build systems (código) ·
sincronización incremental del KG en CI/CD · razonamiento cross-repo a nivel de código ·
brazo GraphRAG híbrido (vector dentro del MAS) · híbrido nube-local (opcional; primer
recorte si reaparece presión). Detalle: `docs/planning/alcance_y_delimitacion.md`.

## Dependencias

- KG poblado (fases 1-3) en Memgraph (persistente vía snapshots).
- Reusables sin modificar: `rag_agent.{kg_client, config, llm, evaluation}`.
- Conjunto de preguntas: `BENCHMARKS` (`kg_pipeline.phase4_benchmark_runner`) +
  `FAULT_SCENARIOS` (`rag_corpus.scenarios`).
