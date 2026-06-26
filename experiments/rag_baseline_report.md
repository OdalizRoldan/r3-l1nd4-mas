# RAG Baseline — Evaluation Report (Etapa 2.3, Objetivo 2)

> Generado: 2026-06-02 09:37:21  
> Sistema evaluado: `claude-sonnet-4-6` (provider `anthropic`) · top-k=5 · reps=3 · T=0  
> Juez independiente: `deepseek-chat` (provider `deepseek`)  
> Corpus: `63` chunks · KG: `bolt://localhost:7687`

## Resumen global

| Métrica | Valor |
|---|---|
| Preguntas evaluadas | 12 |
| Preguntas con ≥1 alucinación | 3/12 |
| Alucinación estructural — macro (media de tasas por pregunta) | 7.50% |
| Alucinación estructural — micro (aristas falsas / afirmadas) | 4.57% |
| Blast-radius F1 (subconjunto válido, n=7) | 0.630 ± 0.326 |
| Blast-radius F1 (todas las preguntas, contaminado) | 0.395 |
| Score juez (media ± σ entre preguntas) | 0.611 ± 0.374 |
| Score σ media entre repeticiones (inestabilidad a T=0) | 0.100 |
| Acierto causa raíz | 63.89% |
| Latencia media (ms) | 16124 ± 2660 |
| Tokens de salida (media) | 722 ± 174 |

## Por pregunta

| ID | Tipo | Halluc | Blast F1 | Score | Score σ | Causa raíz | Lat (ms) | Tok |
|---|---|---|---|---|---|---|---|---|
| Q1 | benchmark | 0.3 | 0.93 | 1.00 | 0.00 | ✓ | 15996 | 660 |
| Q2 | benchmark | 0.0 | 0.00\* | 0.60 | 0.28 | ✗ | 17677 | 838 |
| Q3 | benchmark | 0.3 | 0.17\* | 0.07 | 0.09 | ✗ | 12528 | 497 |
| Q4 | benchmark | 0.0 | 0.00 | 0.47 | 0.09 | ✓ | 18933 | 813 |
| Q5 | benchmark | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 12817 | 478 |
| Q6 | benchmark | 0.0 | 0.00\* | 1.00 | 0.00 | ✓ | 12536 | 517 |
| Q7 | benchmark | 2.0 | 0.17\* | 0.20 | 0.08 | ✗ | 14372 | 619 |
| S1 | scenario | 0.0 | 1.00 | 1.00 | 0.00 | ✓ | 18503 | 936 |
| S2 | scenario | 0.0 | 0.67 | 0.87 | 0.12 | ✓ | 16068 | 737 |
| S3 | scenario | 0.0 | 0.70 | 0.83 | 0.09 | ✓ | 19103 | 900 |
| S4 | scenario | 0.0 | 0.78 | 0.30 | 0.42 | ✗ | 20354 | 1024 |
| S5 | scenario | 0.0 | 0.33 | 1.00 | 0.00 | ✓ | 14597 | 641 |

> \* Blast-F1 no está semánticamente definido para esta pregunta (la consulta no pide un conjunto de impacto); se excluye de la media del subconjunto válido. Macro vs micro de alucinación y este caveat se explican en `docs/experiments/experiment_iteration_1_rag_baseline_analysis.md` §3/§5.

## Alucinaciones estructurales detectadas

_(aristas afirmadas que no existen en el KG, sobre todas las repeticiones)_

- **Q1** (rep 2): afirma `CartService --affects--> emailservice` → no existe en el KG.
- **Q3** (rep 3): afirma `ShippingService --depends_on--> ProductCatalogService` → no existe en el KG.
- **Q7** (rep 2): afirma `AdService --depends_on--> CurrencyService` → no existe en el KG.
- **Q7** (rep 2): afirma `AdService --depends_on--> ShippingService` → no existe en el KG.
- **Q7** (rep 2): afirma `AdService --depends_on--> CartService` → no existe en el KG.
- **Q7** (rep 2): afirma `AdService --depends_on--> ProductCatalogService` → no existe en el KG.
- **Q7** (rep 3): afirma `AdService --depends_on--> CurrencyService` → no existe en el KG.
- **Q7** (rep 3): afirma `AdService --depends_on--> ShippingService` → no existe en el KG.
