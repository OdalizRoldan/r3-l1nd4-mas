# Replanificación Realista — TFG hacia deadline 19 julio 2026

> **Tema:** Diseño de un Sistema Multi-agente con contexto topológico basado en Grafos de Conocimiento para el diagnóstico de fallos en Sistemas Distribuidos.
> **Estudiante:** Odaliz Nicol Rojas Roldán — **Tutora:** Ph.D. Agatha Clarice Da Silva Ovando — UPB.
> **Fecha de replanificación:** 2026-06-01.

---

## 0. Decisiones estratégicas (tomadas el 2026-06-01)

| Decisión | Elección | Implicación |
|---|---|---|
| Alcance del aporte | **Core MAS-KG defendible + sync incremental CI/CD como _stretch_** | El sync incremental (la "brecha identificada" del perfil) solo se implementa si sobra tiempo tras asegurar la evaluación comparativa. Minimiza riesgo de no llegar. |
| Rigor de evaluación | **Publicable** | 12 preguntas × 3 repeticiones, T=0, significancia estadística (Wilcoxon/bootstrap), intervalos de confianza, ablations. |
| Difusión | **arXiv + workshop SE+IA** | Draft IMRaD en paralelo, preprint al cierre, envío a workshop NIER/AIware/LLM4Code. |

**Tesis de la "estrategia de dos pistas":** existe un **núcleo mínimo defendible** (lo que garantiza el grado y un empírico publicable) y una **capa ambiciosa** (lo que lo vuelve un paper notable). Si el cronograma se desvía, se recorta de la capa ambiciosa hacia adentro, **nunca** del núcleo.

---

## 1. Situación real vs. planificación inicial

La planificación inicial del perfil contemplaba **20 semanas de trabajo continuo**. Hoy quedan **~7 semanas** (1 jun → 19 jul, con buffer hasta 26 jul). La compresión es viable **solo porque los Objetivos 1 y 2 ya están muy avanzados**.

| Objetivo específico (perfil) | Fase repo | Estado real (2026-06-01) | Restante |
|---|---|---|---|
| **O1.** Topología y dependencias en grafo base (KG) | Fase 1 | ✅ **Completo** — proto/manifest/db extractors, Memgraph poblado y benchmarkeado | Solo documentar |
| **O2.** Diagnosticar vulnerabilidades del baseline RAG | Fase 2 | 🟡 **~70%** — corpus 63 chunks (KPI 60-100 ✓), agente migrado a Claude Sonnet 4.6, smoke OK | Etapa 2.3 (eval runner + judge + detector alucinación) y 2.4 (análisis) |
| **O3.** Diseñar arquitectura multi-agente (SPADE + memoria por agente + híbrido nube-local) | Fase 3-4 | 🔴 **No iniciado** | Todo el MAS-KG |
| **O4.** Evaluar (precisión, latencia, tokens, falsos positivos) | Fase 5 | 🔴 **No iniciado** | Evaluación comparativa completa |
| **Documento TFG** (34 pp.) | — | 🟡 Intro/estado del arte/problema redactados en el perfil | Marco teórico ampliado, metodología, resultados, discusión, conclusiones |

**Cuello de botella crítico:** O3 (construir el MAS) y O4 (evaluarlo) son el grueso del trabajo restante y aún no empiezan. Toda holgura debe protegerlos.

---

## 2. Restricciones y supuestos

- **Capacidad:** 7 h/día, lunes a domingo = **49 h/semana** base. Disposición a subir a 9-10 h/día en semanas pico (semanas 3-5).
- **Deadline objetivo:** 2026-07-19 (domingo). **Deadline duro:** 2026-07-26.
- **Buffer:** la semana 20-26 jul queda reservada para revisiones de tutora y contingencia. **No se planifica trabajo nuevo ahí.**
- **Infra:** Memgraph in-memory (Bolt :7687), uv como gestor de entorno, `config/llm.yaml` multi-provider (activo Claude Sonnet 4.6, T=0), Ollama `nomic-embed-text` para embeddings, ChromaDB para el baseline.
- **Reglas de fairness (invariantes del experimento):** mismo LLM (Claude Sonnet 4.6, T=0) en ambos sistemas; mismos artefactos fuente; baseline no amputado (mejor prompt posible + retrieval afinado); sin topología estructurada en texto plano al RAG; mismas 12 preguntas; reproducibilidad (snapshot, seed fija, 3 repeticiones).

---

## 3. Cronograma maestro (7 semanas + buffer)

Las semanas son lunes→domingo (1 jun 2026 es lunes).

| Semana | Fechas | Foco principal | Objetivo | Entregable que cierra la semana |
|---|---|---|---|---|
| **S1** | 1–7 jun | Cerrar baseline RAG (eval runner + análisis) | O2 | Resultados baseline congelados + caracterización de alucinación estructural |
| **S2** | 8–14 jun | Núcleo MAS: extracción determinista + herramientas de navegación sobre KG | O3 | Agente único KG-navigator funcional (1 escenario E2E) |
| **S3** | 15–21 jun | MAS multi-agente (MoE: métricas/logs/topología) + memoria por agente | O3 | MAS orquestado resolviendo los 5 escenarios |
| **S4** | 22–28 jun | Validación contrafactual + híbrido nube-local + hardening | O3 | MAS completo, congelado para evaluación |
| **S5** | 29 jun–5 jul | **Evaluación comparativa** MAS vs RAG (métricas + estadística + ablations) | O4 | Tablas/figuras de resultados finales + tests de significancia |
| **S6** | 6–12 jul | Redacción documento TFG (cap. 3-7) + figuras | Doc | Borrador completo del documento (v1) |
| **S7** | 13–19 jul | Pulido, draft de paper, paquete de reproducibilidad, prep defensa | Doc/Paper | **Documento v-final + preprint draft** |
| **Buffer** | 20–26 jul | Revisiones tutora + contingencia | — | Versión entregable definitiva |

> La escritura **no** se concentra solo en S6: corre una **pista paralela de redacción** (~1 h/día) desde S1 para no acumular deuda documental (ver §5).

---

## 4. Detalle semana a semana

### S1 — Cerrar el baseline RAG (1–7 jun) · Objetivo 2

**Meta:** congelar los resultados del grupo de control. Aquí nace el primer resultado publicable: la **caracterización empírica de la ceguera a dependencias / alucinación estructural** del RAG vectorial.

- **D1-2:** `agent/rag_eval_runner.py` — runner de las 12 consultas (7 benchmark KG + 5 escenarios de fallo), 3 repeticiones, T=0, captura de tokens/latencia.
- **D2-3:** `judge_rca()` — comparación de la respuesta contra ground truth (rúbrica: servicio raíz correcto, blast radius, mecanismo). Considerar LLM-as-judge con rúbrica + verificación manual de un subconjunto.
- **D3-4:** `detect_hallucination()` — extrae servicios/relaciones afirmados en la respuesta y los **verifica contra Memgraph** (`MATCH (a)-[:CALLS]->(b)`); marca relaciones inexistentes como alucinación estructural.
- **D5:** reporte JSON + Markdown; congelar `experiments/rag_baseline_results.json`.
- **D6-7:** análisis (Etapa 2.4) + redactar la sección de resultados-baseline. Documentar el hallazgo S4 (entity-blindness) formalmente.

**Exit criteria:** baseline reproducible (3 corridas estables) + tabla de métricas + ≥1 figura de alucinación estructural. **Snapshot del corpus y del KG etiquetado con seed.**

---

### S2 — Núcleo del MAS: navegación sobre KG (8–14 jun) · Objetivo 3

**Meta:** un agente que **razona sobre el KG** (no sobre chunks), con herramientas deterministas de navegación. Es el corazón de la contribución.

- **D1-2:** capa de herramientas sobre Memgraph: `find_callers(svc)`, `find_callees(svc)`, `trace_path(a,b)`, `blast_radius(svc)`, `owns_db(svc)`, `schema_of(db)`. Cada una = consulta Cypher determinista.
- **D3-4:** agente KG-navigator (LangGraph) que decide qué herramientas invocar para diagnosticar un fallo. Mismo LLM/fairness que el baseline.
- **D5-6:** loop de razonamiento multi-salto + ensamblado de la respuesta de RCA con citación de aristas del grafo (trazabilidad).
- **D7:** E2E sobre 1 escenario (p.ej. S4 PaymentService, donde el baseline falla). Demostrar que el MAS sí llega.

**Exit criteria:** MAS-single resuelve correctamente ≥1 escenario donde el baseline alucina, con traza de grafo verificable.

---

### S3 — MAS multi-agente MoE + memoria (15–21 jun) · Objetivo 3 _(semana pico, 9-10 h/día)_

**Meta:** la arquitectura multi-agente especializada (inspirada en TrioXpert/MoE) con memoria por agente.

- **D1-3:** agentes especializados — **Topología** (navega KG), **Logs** (analiza fault logs sintéticos), **Métricas/Estado** (estado de servicios/DB). Orquestador que enruta y agrega.
- **D4-5:** memoria por agente (persistencia de hallazgos entre pasos; "code digital twin" ligero — notas de diseño/decisiones).
- **D6-7:** correr el MAS completo sobre los **5 escenarios** + las 7 preguntas benchmark.

**Exit criteria:** MAS orquestado produce RCA para las 12 consultas, end-to-end, sin intervención manual.

---

### S4 — Validación contrafactual + híbrido + hardening (22–28 jun) · Objetivo 3 _(semana pico)_

**Meta:** elevar la calidad del MAS a nivel de aporte y **congelarlo** para evaluación.

- **D1-2:** **validación contrafactual** (inspirada en LIDL): el agente usa el grafo para simular "¿y si este servicio cae?" y autoverifica su hipótesis → reduce falsos positivos (métrica de O4).
- **D3-4:** procesamiento **híbrido nube-local**: decidir qué pasos van a Claude (razonamiento) vs. local/Ollama (extracción/embeddings); medir ahorro de tokens.
- **D5-6:** hardening, manejo de errores, logging reproducible, seed fija, snapshot del MAS.
- **D7:** **congelamiento de código** del MAS. A partir de aquí, solo se evalúa; no se cambia lógica (para no "afinar al test").

**Exit criteria:** MAS v1.0 etiquetado en git, determinista bajo seed, listo para evaluación ciega.

> **Punto de recorte #1:** si al final de S4 el MAS no está congelado, se **descarta** el módulo híbrido nube-local (queda como trabajo futuro) y se mantiene contrafactual + MoE. El sync incremental CI/CD (_stretch_) **no** se intenta.

---

### S5 — Evaluación comparativa (29 jun–5 jul) · Objetivo 4 _(semana pico)_

**Meta:** la evidencia. Comparación MAS-KG vs. RAG-baseline bajo fairness, con rigor estadístico.

- **D1-2:** correr ambos sistemas, 12 consultas × 3 reps, capturar **precisión diagnóstica, latencia, tokens, tasa de falsos positivos, tasa de alucinación estructural**.
- **D3:** estadística — Wilcoxon signed-rank / bootstrap para diferencias, intervalos de confianza, tamaño de efecto.
- **D4:** **ablations** — MAS sin contrafactual; MAS sin MoE (agente único); baseline con top-k variado. Aísla qué componente aporta.
- **D5:** figuras finales (barras comparativas, matriz de aciertos por escenario, distribución de tokens).
- **D6-7:** redactar capítulo de resultados + discusión. Interpretar honestamente (incluidos casos donde el MAS no gane).

**Exit criteria:** tabla maestra de resultados + tests de significancia + ≥4 figuras publicables. Datos crudos versionados.

---

### S6 — Documento TFG (6–12 jul) · Documento

**Meta:** borrador completo del documento de grado (estructura del perfil, 34 pp.).

- **D1:** Cap. 3 Marco referencial (ampliar conceptual/teórico — RIG, SPADE, LogicLens, TrioXpert, CDT, MoE).
- **D2:** Cap. 4 Metodología (enfoque cuantitativo, diseño experimental, fairness, métricas).
- **D3-4:** Cap. 5 Resultados (volcar S5) + análisis.
- **D5:** Discusión + Cap. de Conclusiones y trabajo futuro (aquí entra el sync incremental como futuro si no se hizo).
- **D6:** Resumen ejecutivo, abstract, ajustar intro/estado del arte (ya redactados) a hallazgos.
- **D7:** revisión integral de coherencia + referencias (BibTeX).

**Exit criteria:** documento v1 completo enviado a tutora para revisión.

---

### S7 — Pulido + paper + reproducibilidad (13–19 jul) · Documento/Paper

- **D1-2:** incorporar feedback de tutora; pulir figuras y redacción.
- **D3-4:** **draft de paper** IMRaD (4-8 pp. formato workshop) reutilizando resultados; abstract para arXiv.
- **D5:** **paquete de reproducibilidad** — README, `requirements`/`uv.lock`, seeds, scripts de un comando, snapshot de datos, instrucciones Memgraph.
- **D6:** preparación de defensa (slides, demo en vivo del MAS sobre S4).
- **D7:** **versión final del documento** + preprint draft listo.

**Exit criteria (Definition of Done del 19 jul):**
- ✅ Documento TFG completo y revisado.
- ✅ MAS-KG funcional + evaluación comparativa con significancia estadística.
- ✅ Repo reproducible (un comando regenera resultados).
- ✅ Draft de paper + abstract arXiv.
- 🟡 (stretch) sync incremental CI/CD si hubo holgura.

---

### Buffer — 20–26 jul

Revisiones finales de tutora, correcciones de formato UPB, ensayo de defensa, envío del preprint. **Sin trabajo de implementación nuevo.**

---

## 5. Pista paralela de redacción (corre desde S1)

Para no llegar a S6 con el documento en blanco, **~1 h/día** se dedica a escribir lo recién hecho mientras está fresco:

- S1 → sección de resultados-baseline + metodología de evaluación.
- S2-S4 → sección de diseño/arquitectura del MAS (diagramas a medida que se construyen).
- S5 → resultados comparativos.

Esto convierte S6 en **integración y pulido**, no en redacción desde cero — clave para que el plazo sea realista.

---

## 6. Lo que vuelve esto un "paper notable" (capa ambiciosa)

El empírico básico (MAS-KG > RAG en RCA) es esperable y poco novedoso por sí solo. Los diferenciadores que persigo, en orden de prioridad:

1. **Caracterización cuantitativa de la "alucinación estructural"** con una métrica verificable contra el KG (no solo "el MAS acierta más", sino *cuántas relaciones inexistentes inventa cada sistema*). Métrica clara, reproducible, citable.
2. **Validación contrafactual sobre el grafo** para reducir falsos positivos — aporte de diseño concreto y medible vía ablation.
3. **Banco de fallos heterogéneo reproducible** (Redis/PostgreSQL/JSON + 5 escenarios) sobre Online Boutique — artefacto reutilizable por la comunidad.
4. **(Stretch) Sincronización incremental del KG en CI/CD** — la brecha del estado del arte (LogicLens/TrioXpert operan sobre snapshots). Si se logra aunque sea un prototipo medible, es el aporte de mayor impacto.

> **Honestidad de alcance:** #4 es alto riesgo en 7 semanas. Se intenta **solo** si S5 cierra antes de tiempo. El paper se sostiene con #1-#3.

---

## 7. Gestión de riesgos y puntos de recorte

| Riesgo | Probabilidad | Mitigación / recorte |
|---|---|---|
| MAS tarda más de lo previsto (S2-S4) | Alta | Recorte #1 (§S4): soltar híbrido nube-local y dejar MoE+contrafactual. |
| Evaluación con resultados ruidosos/no significativos | Media | Más repeticiones en preguntas inestables; reportar honestamente; el hallazgo de *cuándo* falla cada sistema sigue siendo resultado válido. |
| Memgraph in-memory se pierde (reinicio) | Media | Script idempotente que repuebla las 3 fases en orden; snapshot Cypher versionado. |
| Revisiones de tutora piden cambios de fondo | Media | Hito de revisión temprano (fin S1 y fin S5, no solo S6); buffer 20-26 jul. |
| Costo de API (Claude) en evaluación masiva | Baja-Media | T=0 + caché de respuestas + correr eval completa una sola vez congelada. |
| Sobre-ingeniería del stretch sync incremental | Media | Regla dura: no se toca hasta DoD del 19 jul cumplido. |

**Orden de recorte si hay atraso (de fuera hacia adentro):**
`sync incremental` → `híbrido nube-local` → `ablations extra` → `MoE (degradar a agente único)`. **Nunca se recorta:** baseline congelado, ≥1 comparación MAS-vs-RAG con estadística, documento completo.

---

## 8. Hitos de revisión con tutora (Ph.D. Da Silva Ovando)

| Fecha aprox. | Hito | Qué se muestra |
|---|---|---|
| ~7 jun (fin S1) | Resultados baseline + plan | Caracterización de alucinación + esta replanificación |
| ~21 jun (fin S3) | MAS funcional | Demo del MAS resolviendo escenarios |
| ~5 jul (fin S5) | Evaluación completa | Tablas/figuras de resultados comparativos |
| ~12 jul (fin S6) | Borrador documento v1 | Documento completo para revisión de fondo |
| ~19 jul | Versión final | Documento + defensa |

---

## 9. Mapa objetivo → capítulo del documento

| Objetivo | Evidencia técnica | Capítulo/sección TFG |
|---|---|---|
| O1 (KG base) | Fase 1 (ya hecho) | Metodología + Resultados (topología) |
| O2 (diagnóstico baseline) | `rag_eval_runner` + análisis | Resultados (baseline) |
| O3 (diseño MAS) | MAS-KG, MoE, contrafactual | Diseño de la solución (Metodología) |
| O4 (evaluación) | Comparación + estadística | Resultados + Discusión |

---

_Replanificación generada el 2026-06-01. Sujeta a ajuste tras cada hito de revisión._
