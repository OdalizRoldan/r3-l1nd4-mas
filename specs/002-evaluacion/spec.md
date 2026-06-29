# Spec — 002 · Evaluación comparativa MAS-KG vs RAG (Objetivo 4)

> **QUÉ** se mide y **POR QUÉ** — sin el CÓMO (`plan.md`). Gobernado por
> `specs/constitution.md`. Depende del MAS congelado (`mas-v1.0`, spec 001) y del baseline
> congelado (`experiments/rag_baseline_results.json`). Estado: activo.

## Propósito (POR QUÉ)

Producir **la evidencia** del TFG: comparar el sistema propuesto (MAS-KG) contra la línea
base RAG bajo fairness, con **rigor estadístico publicable**, y aislar mediante *ablations*
qué componente aporta. Cierra el **Objetivo 4**.

## Capacidad (QUÉ)

A partir de los resultados crudos de ambos sistemas (mismo esquema JSON), generar: una
**tabla maestra comparativa** con tests de significancia e intervalos de confianza, un
**análisis de ablations**, y un **conjunto de figuras publicables**, interpretados con
honestidad (incluidos los casos donde el MAS no gane).

## Requisitos funcionales

- **RF1** — Correr el **MAS full** (MoE + contrafactual + memoria) sobre las 12 consultas ×
  **3 reps**, T=0 → `experiments/mas_results.json`.
- **RF2** — Correr las **3 ablations** (`--single-agent`, `--no-counterfactual`,
  `--no-memory`), 12×3 cada una → `experiments/mas_results_<tag>.json`.
- **RF3** — Módulo de **comparación estadística** MAS vs baseline, emparejado por pregunta:
  diferencia en **alucinación estructural** (métrica estrella), **acierto causa raíz**,
  **blast-radius F1**, **falsos positivos**, **latencia** y **tokens**.
- **RF4** — **Significancia**: Wilcoxon signed-rank (pareado por pregunta) + **bootstrap**
  para IC de la diferencia; **tamaño de efecto** (rank-biserial / Cliff's δ); McNemar para
  el acierto de causa raíz (binario pareado).
- **RF5** — **Análisis de ablations**: contribución aislada de MoE, contrafactual y memoria
  (full vs cada ablation).
- **RF6** — **Figuras** publicables (≥4): barras comparativas, matriz de aciertos por
  escenario, distribución de alucinación, distribución de tokens.
- **RF7** — **Capítulo de resultados** (borrador) que vuelca e interpreta lo anterior.

## Requisitos no funcionales / invariantes

- **RNF1** — Fairness intacto (constitution §3): mismo LLM/T, mismos artefactos, mismas
  preguntas, mismo juez; el baseline y `mas-v1.0` **no se tocan**.
- **RNF2** — **Reproducibilidad**: datos crudos versionados; un comando regenera tablas y
  figuras desde los JSON congelados, **sin** re-llamar a la API (patrón `--from-json`).
- **RNF3** — Honestidad: reportar varianza, inestabilidad a T=0 y casos desfavorables.

## Criterios de aceptación

- **CA-E1** — `mas_results.json` (full, 12×3) + los 3 `mas_results_<tag>.json` congelados.
- **CA-E2** — Tabla maestra MAS vs baseline con Wilcoxon/bootstrap (IC) y tamaño de efecto
  en las métricas cabecera.
- **CA-E3** — ≥4 figuras publicables generadas desde los JSON.
- **CA-E4** — Borrador del capítulo de resultados con interpretación honesta.

## Fuera de alcance (→ Etapa 2 / futuro)

Cualquier cosa de Etapa 2 (poly-repo, federación, sync incremental); re-entrenar modelos;
cambiar el baseline o la lógica del MAS (ambos congelados).

## Dependencias

- `mas-v1.0` (spec 001) congelado; `agent/mas_eval_runner.py` (reanudable).
- Baseline congelado: `experiments/rag_baseline_results.json` + `rag_baseline_figures.py`.
- Juez/detectores compartidos: `rag_agent.evaluation`.
