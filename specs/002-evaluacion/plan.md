# Plan técnico — 002 · Evaluación comparativa (Objetivo 4)

> **CÓMO** se implementa `spec.md`. Gobernado por `specs/constitution.md`. Secuenciado por
> hitos. Reusa al máximo lo ya construido (runner del MAS, baseline congelado, primitivas de
> evaluación).

## Estructura de archivos

```
agent/
  mas_vs_baseline.py     # módulo de comparación + estadística (lee ambos JSON)
experiments/
  mas_results.json              # MAS full 12×3 (RF1)
  mas_results_single-agent.json # ablation sin MoE (RF2)
  mas_results_no-counterfactual.json
  mas_results_no-memory.json
  comparison.json               # tabla maestra + tests (salida de mas_vs_baseline)
  comparison_report.md          # markdown legible
  figures/                      # figuras comparativas (RF6)
docs/tfg/
  resultados.md          # borrador del capítulo de resultados (RF7)
```

## Corridas (RF1, RF2)

Con el runner ya **reanudable** (MAS-043), las corridas largas son seguras:

```bash
uv run python agent/mas_eval_runner.py                      # full, 12×3  (~2.5 h estim.)
uv run python agent/mas_eval_runner.py --single-agent
uv run python agent/mas_eval_runner.py --no-counterfactual
uv run python agent/mas_eval_runner.py --no-memory
```

Lanzar en background; si se cae la red, re-correr el MISMO comando retoma. Coste: estimar y
registrar (T=0 + una sola corrida congelada por config).

## Estadística (RF3, RF4) — `mas_vs_baseline.py`

Lee `rag_baseline_results.json` y `mas_results.json`, **empareja por `id` de pregunta** y,
por cada métrica, opera sobre la media por pregunta (sobre las 3 reps):

- **Alucinación estructural (estrella):** diferencia de tasa por pregunta → **Wilcoxon
  signed-rank** (pareado) + **bootstrap** (IC 95% de la diferencia de la tasa *micro*
  agrupada) + tamaño de efecto (**Cliff's δ** / rank-biserial).
- **Blast-radius F1** y **score del juez:** mismo procedimiento pareado (Wilcoxon + IC
  bootstrap + δ), sobre el subconjunto válido de blast (constitution / análisis iter-1).
- **Acierto causa raíz** (binario pareado): **McNemar**.
- **Latencia y tokens:** medias ± IC bootstrap (descriptivo; el MAS será más caro — es
  resultado reportable, la hipótesis es precisión, no economía).

Salida: `comparison.json` (todas las cifras) + `comparison_report.md` (tabla maestra).
**Patrón `--from-json`:** regenera todo desde los JSON congelados, sin API.

## Ablations (RF5)

`mas_vs_baseline.py --ablations` compara *full* contra cada ablation sobre las mismas
métricas, aislando la contribución de **MoE** (full vs single-agent), **contrafactual**
(full vs no-counterfactual) y **memoria** (full vs no-memory). Reportar honestamente: si una
ablation no degrada, es un hallazgo (p. ej. `--no-memory` tiene huella conductual pequeña en
este diseño, ya anticipado).

## Figuras (RF6) — generalizar `rag_baseline_figures.py`

1. **Barras comparativas** MAS vs baseline: alucinación (macro+micro), acierto causa raíz,
   blast-F1, tokens.
2. **Matriz de aciertos por escenario** (S1-S5, Q1-Q7): MAS vs baseline lado a lado.
3. **Distribución de alucinación estructural** (aristas fabricadas por sistema).
4. **Distribución de tokens / latencia**.
5. (Opcional) **Contribución por ablation** (barras delta).

## Capítulo de resultados (RF7)

`docs/tfg/resultados.md`: vuelca la tabla maestra + figuras + interpretación. Conecta con la
hipótesis (KG ancla el razonamiento → menos alucinación estructural) y reconoce límites
(coste en tokens, inestabilidad a T=0, casos sin ganancia).

## Hitos (DoD)

| Hito | Contenido | DoD |
|---|---|---|
| **E-M1** | Correr full + 3 ablations (12×3) | **CA-E1** (4 JSON congelados) |
| **E-M2** | `mas_vs_baseline.py` (stats) | **CA-E2** (tabla + tests + IC + δ) |
| **E-M3** | Figuras desde JSON | **CA-E3** (≥4) |
| **E-M4** | Borrador capítulo de resultados | **CA-E4** |

## Riesgos

- **Costo/tiempo** de 4 corridas × 12×3: mitigado por reanudabilidad; lanzar de a una.
- **Resultados ruidosos / no significativos:** más reps en preguntas inestables; reportar el
  *cuándo* falla cada sistema sigue siendo resultado válido (replanificación §7).
- **n pequeño (12 preguntas):** Wilcoxon/bootstrap son apropiados para n bajo; reportar IC y
  no solo p-valores; el hallazgo cualitativo (alucinación estructural) no depende de n grande.
