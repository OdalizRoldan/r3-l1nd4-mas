# Tasks — 002 · Evaluación comparativa (Objetivo 4)

> **Fuente de verdad** de las tareas de la evaluación. Jira la espeja. ID = `EVAL-NNN`.
> Cada tarea lleva su **Done** verificable. Gobernado por `spec.md` / `plan.md`.
> Requiere `mas-v1.0` y el baseline congelados.

**Leyenda:** `[ ]` pendiente · `[~]` en progreso · `[x]` hecho · `[!]` bloqueada.

---

## E-M1 — Corridas crudas → **CA-E1**

- [x] **EVAL-001** Correr el **MAS full** (MoE+contrafactual+memoria), 12×3, T=0.
  `uv run python agent/mas_eval_runner.py` (background, reanudable).
  **Done:** `experiments/mas_results.json` con 12 preguntas × 3 reps, juez DeepSeek. ✓
- [x] **EVAL-002** Correr las **3 ablations**, 12×3 cada una:
  `--single-agent`, `--no-counterfactual`, `--no-memory`.
  **Done:** los 3 `experiments/mas_results_<tag>.json` completos. ✓
- [x] **EVAL-003** Registrar **coste y tiempo** de cada corrida (tokens totales, duración).
  **Done:** tabla en `docs/bitacora/7_domingo_28-06-26.md` §3 + campo `meta` en cada JSON. ✓

## E-M2 — Estadística → **CA-E2**

- [x] **EVAL-010** `agent/mas_vs_baseline.py`: empareja por `id`, calcula diferencias por
  pregunta (alucinación / blast-F1 / score / causa raíz / latencia / tokens). **Done:**
  `comparison.json` + `comparison_report.md` generados sobre datos reales (12 ítems, blast
  subset n=7). ✓
- [x] **EVAL-011** Tests de significancia: **Wilcoxon** + **bootstrap IC95%** + **Cliff's δ**
  (continuas, scipy) + **McNemar** (causa raíz). Selftest GREEN (7/7). **Done:**
  `comparison.json`/`comparison_report.md` + `comparison_ablations.{json,md}` con datos
  reales. *(Añadida dependencia `scipy`.)* ✓
- [x] **EVAL-012** Offline puro: el módulo solo lee JSON congelados (cero API) y es
  reproducible (bootstrap con seed fija). **Done** — requisito `--from-json` cubierto por
  diseño; `--selftest` valida la matemática sin datos.

## E-M3 — Figuras → **CA-E3**

- [x] **EVAL-020** Nuevo módulo `experiments/mas_vs_baseline_figures.py` (puro post-procesado,
  sin API) que superpone MAS vs baseline (+ ablations).
  **Done:** 5 figuras en `experiments/figures/`: `fig1_headline_quality`, `fig2_cost_latency_tokens`,
  `fig3_hallucination_per_question`, `fig5_ablations` (+ fig4). ✓
- [x] **EVAL-021** Matriz de aciertos por pregunta (Q1-Q7, S1-S5) × 5 sistemas
  (baseline, full, 3 ablations).
  **Done:** `fig4_rootcause_matrix.png` (heatmap RdYlGn, fracción de reps por celda). ✓

## E-M4 — Capítulo de resultados → **CA-E4**

- [x] **EVAL-030** `docs/tfg/resultados.md`: vuelca tabla maestra (Y.1) + 5 figuras +
  análisis de ablations (Y.6), interpretado honestamente (regresión Q2/Q3, blast-F1 a la
  baja, costo 2.7×/9.9×, MoE sin ganancia neta). **Done:** borrador del capítulo escrito
  (§Y.1–Y.9). ✓
- [x] **EVAL-031** Nota de reproducibilidad (§Y.8): qué se versiona (JSON crudos, seed del
  bootstrap RNG=0, snapshot KG/corpus, scripts) vs qué se regenera (comparison_*, figuras),
  con comando único offline. **Done:** sección escrita. ✓

---

*Stretch (capa ambiciosa, replanificación §6): la caracterización cuantitativa de la
alucinación estructural es el diferenciador #1 y vive en EVAL-011/020. El sync incremental
CI/CD (Etapa 2) NO entra aquí.*
