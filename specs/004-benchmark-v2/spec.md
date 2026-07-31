# Spec — 004 · Benchmark v2: evaluacion expandida, multi-modelo y prueba de contaminacion

> **QUE** y **POR QUE** — sin el COMO (`plan.md`). Gobernado por
> `specs/constitution.md`. Fundamentado en `docs/tfg/estado_del_arte_jul2026.md`
> §6 (ideas 6.1-6.8). No toca `mas-v1.0` ni los resultados v1 congelados.
> Estado: **aprobado con correcciones (08-07-26)** — D1-D4 confirmadas.

## Proposito (POR QUE)

La evaluacion v1 (spec 002) demostro el efecto direccional con n=12 queries y un
solo modelo. Sus tres debilidades frente al estado del arte 2026: (a) N por debajo
de la norma del campo (50-100 casos en benchmarks agenticos: AIOpsLab 48,
ITBench-AA 59, CUJBench 87) y del umbral pedido por el tutor (>50); (b) un solo
modelo — no se puede afirmar que el efecto es de la arquitectura y no del modelo;
(c) riesgo de contaminacion — Online Boutique esta en el training data de los
modelos: un agente podria "acertar" recitando topologia memorizada en vez de
razonar sobre el KG.

El benchmark v2 ataca las tres: **N≈54 con poder estadistico**, **grid factorial
arquitectura × modelo**, y **prueba de contaminacion por perturbacion de
topologia** — que ningun benchmark del estado del arte hace y mide directamente
la hipotesis central (grounding real vs memoria parametrica).

## Decisiones de diseno (confirmadas 08-07-26)

- **D1 — Composicion mixta con 5 escenarios nuevos.** Razon: para el reclamo de
  RCA, la unidad de evidencia es la **instancia de fallo independiente**, no la
  query (AIOpsLab 48 = 48 fallos inyectados distintos). Sin escenarios nuevos,
  las ~10 queries de RCA provendrian de los mismos 5 fallos de ~2 clases; con
  S6-S10 se pasa a **10 instancias / 7 clases de fallo**. Ademas, las metricas
  RCA se reportan con la instancia de fallo como unidad y asi se declara.
- **D2 — Grid incremental, Sonnet primero.** Las celdas Sonnet (RAG y MAS) son
  obligatorias y corren de inmediato. Las celdas de modelos abiertos se anaden
  cuando haya proveedor disponible: el endpoint local (caido al 08-07, sin fecha
  de retorno) o el fallback hosted ya configurado en `config/llm.yaml` (Groq
  llama-3.3-70b, Gemini 2.0-flash; costo por celda trivial). Sin modelos
  abiertos, el reclamo "arquitectura, no modelo" se reformula como trabajo
  futuro con smoke validado (03-07). Perturbacion: Sonnet ahora + el mejor
  modelo abierto disponible al momento de F4 (si ninguno, solo Sonnet y se
  declara).
- **D3 — v2 complementa a v1** (decision sobre el DOCUMENTO, no sobre el KG —
  ver D4): v1 (12 queries, Sonnet, `resultados.md`) queda como estudio
  principal; v2 es el estudio de robustez y generalizacion. Nada de v1 se
  reescribe ni se recongela.
- **D4 — KG base v2 corregido.** El subconteo de nodos RpcMethod (bug del
  parser: los `rpc ... {}` inline cortan el bloque en la primera `}`; 9 de 15
  metodos) se corrige ANTES de construir el set v2 y se regenera el grafo.
  Delta esperado y documentado: +6 RpcMethod / +6 EXPOSES; CALLS intacto. v1 NO
  se re-corre (constitution §3.6: sus resultados estan congelados y sus
  verdicts almacenados no se recomputan; impacto acotado documentado en
  `docs/tfg/punteo_cap_kg.md` N.10).

## Capacidad (QUE)

Un conjunto de evaluacion v2 congelado (~54 queries etiquetadas con ground truth),
5 escenarios de fallo nuevos con sus logs, un corpus RAG v2 recongelado, las
corridas del grid factorial 2×4, la condicion perturbada, y el analisis
estadistico + figuras + borrador de la seccion de robustez.

## Requisitos funcionales

- **RF1 — Set de evaluacion v2 (~54 queries)**, compuesto por:
  1. ~25 preguntas por **plantilla sobre el KG** con ground truth derivado
     automaticamente por Cypher (blast radius por servicio, caminos, fan-in,
     propiedad y esquema de DBs, dominios de fallo) — patron de generacion por
     plantilla de OpenRCA; cubre y amplia las 7 categorias v1.
  2. Las **10 preguntas de los escenarios S1-S5** (las 5 en uso + las 5 segundas
     `evaluation_questions` ya curadas, con referencias nuevas por pregunta).
  3. **15 preguntas sobre 5 escenarios de fallo nuevos** (S6-S10, RF2), 3 por
     escenario (causa raiz, blast radius, mecanismo).
  4. **4 controles sin fallo** (S0a-S0d): sistema sano, la respuesta correcta es
     "no hay evidencia de fallo" — mide falsos positivos (AIOpsLab no-op; alli
     solo GPT-4 los paso).
  Cada query lleva etiquetas: nivel de tarea (deteccion / localizacion / RCA —
  AIOpsLab), tipo de fallo (red / recurso / codigo / multi / ninguno — taxonomia
  RCAEval), y fuente del ground truth (auto-Cypher / curado / escenario).
- **RF2 — 5 escenarios de fallo nuevos (S6-S10)** sobre el cluster, cubriendo la
  taxonomia que S1-S5 no cubre: red (latencia), recurso (OOM/CPU), codigo/config
  (env var rota), **multi-fallo simultaneo** (OpenRCA) y **fallo parcial
  silencioso**. Por escenario: mecanismo de inyeccion documentado, captura de
  `observable_logs`, ground truth (RCA + blast radius) curado. Diseno fino por
  escenario en `plan.md` §2. Invariante: los fallos son **operativos, no
  estructurales** — no alteran artefactos estaticos, el KG base sigue valido.
- **RF3 — Corpus RAG v2 recongelado**: mismos artefactos v1 + chunks de logs de
  S6-S10 y de estado sano (controles). Coleccion Chroma nueva y versionada; el
  corpus v1 queda intacto (D3).
- **RF4 — Grid incremental (D2)**: {RAG, MAS-full} × {Sonnet 4.6 obligatorio;
  modelos abiertos segun disponibilidad: endpoint local (gpt-oss-120b,
  Mistral-4-119B, Mistral-3.2-24B) o fallback hosted (Groq/Gemini)} × ~54
  queries × 3 reps, T=0, juez DeepSeek unico. Las celdas son archivos
  independientes sufijados — anadir un modelo despues no toca lo corrido.
  Runners existentes (MAS reanudable); smoke de tool calls por modelo antes de
  cada celda nueva.
- **RF5 — Condicion perturbada (prueba de contaminacion)**: mundo renombrado con
  un unico `rename_map` aplicado consistentemente a: KG (spec 003), logs de
  escenario, texto de las queries, referencias del ground truth y corpus RAG. Se
  re-corren las queries de escenario y controles (~19) con los modelos de D2
  (Sonnet + el mejor abierto disponible) en ambas arquitecturas; el
  detector de alucinacion corre contra el KG perturbado. **Metrica primaria: la
  degradacion base→perturbado por sistema** — un sistema genuinamente grounded
  rinde igual (Δ≈0); uno que recita memoria colapsa.
- **RF6 — Metricas** (ademas de las v1): `ungrounded_rate` (macro/micro),
  Majority@3 y Pass@3 (EoG), tasa de falsos positivos en controles, tasa de
  error de tool calls por modelo, pasos/latencia/tokens por episodio; cortes por
  nivel de tarea y tipo de fallo.
- **RF7 — Estadistica**: pareada por query dentro de cada modelo (Wilcoxon +
  bootstrap IC95% seed-fijo + Cliff's δ; McNemar exacto para hit binario);
  **forest plot de δ por modelo** (si todos los IC excluyen 0 y se solapan, el
  efecto es de la arquitectura); comparacion pareada base-vs-perturbado (RF5).
  Todo post-procesamiento offline sobre JSON congelados (patron v1).
- **RF8 — Reporte**: figuras nuevas (forest plot, FP en controles, base-vs-
  perturbado, Majority@3) + borrador de la seccion/capitulo de robustez que
  complementa `resultados.md` (D3).

## Requisitos no funcionales / invariantes

- **RNF1 — Fairness v2** (constitution §3 aplicado a v2): en cada celda del grid
  ambos sistemas usan el MISMO modelo/T; mismos artefactos v2 congelados (KG base
  + corpus v2 + mismos logs); mismas queries; mismo juez DeepSeek; tokens
  agregados por diagnostico.
- **RNF2 — `mas-v1.0` congelado**: cero cambios en `agent/mas/` (L0-L3). Solo se
  toca harness (query set, runners), corpus y tooling de perturbacion.
- **RNF3 — v1 intacto**: ni los JSON v1, ni el corpus v1, ni `resultados.md` se
  modifican. El KG base en Memgraph solo se repuebla para la fase perturbada y se
  restaura despues (procedimiento en `plan.md` §5, con snapshot previo).
- **RNF4 — Reproducibilidad**: query set v2, ground truth, logs y rename_map
  versionados; corridas crudas versionadas; analisis regenerable offline con
  seeds fijas; el paquete completo constituye un snapshot deterministico
  publicable (Cloud-OpsBench State Snapshot Paradigm, para citar).
- **RNF5 — Presupuesto**: costo de API acotado a Sonnet + juez; estimacion y
  tope en `plan.md` §7. Los modelos locales corren en el endpoint propio.

## Criterios de aceptacion

- **CA1** — Query set v2 congelado y versionado: ~54 queries con etiquetas y
  ground truth; las derivadas de plantilla verificadas contra el KG por
  construccion; revision manual de las curadas.
- **CA2** — S6-S10 documentados (mecanismo, logs capturados, ground truth) y
  controles S0a-S0d definidos; smoke del harness sobre 1 escenario nuevo.
- **CA3** — Corpus v2 congelado con los chunks nuevos; v1 intacto (hash o conteo
  documentado de ambos).
- **CA4** — 8 celdas del grid completas (2 arquitecturas × 4 modelos, ~54×3),
  JSON crudos versionados con sufijo por modelo.
- **CA5** — Condicion perturbada corrida segun D2 con Δ base→perturbado
  reportado por sistema y arquitectura.
- **CA6** — `comparison_v2` (stats pareadas + forest plot) + figuras + borrador
  de seccion de robustez.

## Fuera de alcance (→ trabajo futuro)

Nivel de mitigacion (AIOpsLab L4); memoria cross-incidente; segundo sistema real
(DeathStarBench); grid perturbado completo (extension opcional de D2); cambios de
arquitectura del MAS; re-evaluacion v1.

## Dependencias

- Spec 003 implementada (perfil + `rename_map`) — hecha.
- Multi-provider en ambos runners (02/03-07) — hecho; smoke de modelos — hecho.
- Metrica `ungrounded_rate` (02-07) — hecha.
- **BEN-000 (D4)**: fix del parser de RpcMethod + regeneracion del KG base —
  prerequisito de BEN-004 (las plantillas derivan del grafo corregido).
- Cluster Online Boutique arriba para capturar S6-S10. Endpoint local: NO
  bloqueante (D2 incremental).
