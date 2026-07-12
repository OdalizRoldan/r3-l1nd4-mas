# RAG Baseline — Evaluation Report (Etapa 2.3, Objetivo 2)

> Generado: 2026-07-12 13:14:44  
> Sistema evaluado: `claude-sonnet-4-6` (provider `anthropic`) · top-k=5 · reps=3 · T=0  
> Juez independiente: `deepseek-chat` (provider `deepseek`)  
> Corpus: `72` chunks · KG: `bolt://localhost:7687`

## Resumen global

| Métrica | Valor |
|---|---|
| Preguntas evaluadas | 19 |
| Preguntas con ≥1 alucinación | 2/19 |
| Alucinación estructural — macro (media de tasas por pregunta) | 2.70% |
| Alucinación estructural — micro (aristas falsas / afirmadas) | 5.95% |
| Blast-radius F1 (subconjunto válido, n=15) | 0.416 ± 0.368 |
| Blast-radius F1 (todas las preguntas, contaminado) | 0.363 |
| Score juez (media ± σ entre preguntas) | 0.203 ± 0.309 |
| Score σ media entre repeticiones (inestabilidad a T=0) | 0.060 |
| Acierto causa raíz | 19.30% |
| Latencia media (ms) | 20094 ± 3294 |
| Tokens de salida (media) | 913 ± 160 |

## Por pregunta

| ID | Tipo | Halluc | Blast F1 | Score | Score σ | Causa raíz | Lat (ms) | Tok |
|---|---|---|---|---|---|---|---|---|
| S6-Q1 | scenario | 2.3 | 0.66 | 0.00 | 0.00 | ✗ | 24979 | 1024 |
| S6-Q2 | scenario | 0.0 | 0.47 | 0.00 | 0.00 | ✗ | 22848 | 1024 |
| S6-Q3 | scenario | 0.0 | 0.00 | 0.00 | 0.00 | ✗ | 14674 | 589 |
| S7-Q1 | scenario | 0.0 | 1.00 | 0.37 | 0.24 | ✗ | 22151 | 1024 |
| S7-Q2 | scenario | 0.0 | 1.00 | 1.00 | 0.00 | ✓ | 21812 | 1019 |
| S7-Q3 | scenario | 0.0 | 0.00 | 0.00 | 0.00 | ✗ | 19362 | 910 |
| S8-Q1 | scenario | 0.0 | 0.44 | 0.00 | 0.00 | ✗ | 20967 | 1024 |
| S8-Q2 | scenario | 0.0 | 0.67 | 1.00 | 0.00 | ✓ | 24022 | 1024 |
| S8-Q3 | scenario | 0.0 | 0.00 | 0.00 | 0.00 | ✗ | 14180 | 652 |
| S9-Q1 | scenario | 0.0 | 0.67 | 0.20 | 0.00 | ✗ | 21527 | 1024 |
| S9-Q2 | scenario | 0.0 | 0.00 | 0.00 | 0.00 | ✗ | 21419 | 1005 |
| S9-Q3 | scenario | 0.0 | 0.00 | 0.07 | 0.05 | ✗ | 15389 | 650 |
| S10-Q1 | scenario | 0.0 | 0.67 | 0.30 | 0.29 | ✗ | 22086 | 1024 |
| S10-Q2 | scenario | 1.0 | 0.67 | 0.27 | 0.19 | ✓ | 16846 | 784 |
| S10-Q3 | scenario | 0.0 | 0.00 | 0.20 | 0.00 | ✗ | 14305 | 619 |
| S0a | control | 0.0 | 0.33\* | 0.00 | 0.00 | ✗ | 22497 | 1024 |
| S0b | control | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 20914 | 1003 |
| S0c | control | 0.0 | 0.00\* | 0.47 | 0.38 | ✗ | 19368 | 905 |
| S0d | control | 0.0 | 0.33\* | 0.00 | 0.00 | ✗ | 22432 | 1024 |

> \* Blast-F1 no está semánticamente definido para esta pregunta (la consulta no pide un conjunto de impacto); se excluye de la media del subconjunto válido. Macro vs micro de alucinación y este caveat se explican en `docs/experiments/experiment_iteration_1_rag_baseline_analysis.md` §3/§5.

## Alucinaciones estructurales detectadas

_(aristas afirmadas que no existen en el KG, sobre todas las repeticiones)_

- **S6-Q1** (rep 2): afirma `ProductCatalogService --calls--> InsightEngine` → no existe en el KG.
- **S6-Q1** (rep 3): afirma `LedgerHub --calls--> ProductCatalogService` → no existe en el KG.
- **S6-Q1** (rep 3): afirma `LedgerHub --calls--> ExchangeCore` → no existe en el KG.
- **S6-Q1** (rep 3): afirma `ExchangeCore --calls--> DispatchService` → no existe en el KG.
- **S6-Q1** (rep 3): afirma `DispatchService --calls--> PaymentService` → no existe en el KG.
- **S6-Q1** (rep 3): afirma `PaymentService --calls--> DispatchService` → no existe en el KG.
- **S6-Q1** (rep 3): afirma `DispatchService --calls--> NotifyService` → no existe en el KG.
- **S10-Q2** (rep 1): afirma `notifyservice --affects--> productcatalogservice` → no existe en el KG.
- **S10-Q2** (rep 1): afirma `notifyservice --affects--> dispatchservice` → no existe en el KG.
- **S10-Q2** (rep 1): afirma `notifyservice --affects--> promoservice` → no existe en el KG.
