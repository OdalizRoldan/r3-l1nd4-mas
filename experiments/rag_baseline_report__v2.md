# RAG Baseline — Evaluation Report (Etapa 2.3, Objetivo 2)

> Generado: 2026-07-11 19:05:27  
> Sistema evaluado: `claude-sonnet-4-6` (provider `anthropic`) · top-k=5 · reps=3 · T=0  
> Juez independiente: `deepseek-chat` (provider `deepseek`)  
> Corpus: `72` chunks · KG: `bolt://localhost:7687`

## Resumen global

| Métrica | Valor |
|---|---|
| Preguntas evaluadas | 56 |
| Preguntas con ≥1 alucinación | 2/56 |
| Alucinación estructural — macro (media de tasas por pregunta) | 0.27% |
| Alucinación estructural — micro (aristas falsas / afirmadas) | 0.76% |
| Blast-radius F1 (subconjunto válido, n=37) | 0.497 ± 0.330 |
| Blast-radius F1 (todas las preguntas, contaminado) | 0.331 |
| Score juez (media ± σ entre preguntas) | 0.451 ± 0.412 |
| Score σ media entre repeticiones (inestabilidad a T=0) | 0.061 |
| Acierto causa raíz | 41.07% |
| Latencia media (ms) | 17022 ± 4295 |
| Tokens de salida (media) | 723 ± 229 |

## Por pregunta

| ID | Tipo | Halluc | Blast F1 | Score | Score σ | Causa raíz | Lat (ms) | Tok |
|---|---|---|---|---|---|---|---|---|
| Q1 | benchmark | 0.0 | 1.00 | 1.00 | 0.00 | ✓ | 15394 | 631 |
| Q2 | benchmark | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 18534 | 863 |
| Q3 | benchmark | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 12795 | 525 |
| Q4 | benchmark | 0.0 | 0.00 | 0.53 | 0.09 | ✓ | 19094 | 879 |
| Q5 | benchmark | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 11790 | 465 |
| Q6 | benchmark | 0.0 | 0.00\* | 1.00 | 0.00 | ✓ | 12740 | 620 |
| Q7 | benchmark | 0.0 | 0.00\* | 0.29 | 0.00 | ✗ | 13322 | 554 |
| KG-BR-ProductCatalogService | benchmark | 0.0 | 0.53 | 0.53 | 0.02 | ✗ | 11907 | 511 |
| KG-BR-CurrencyService | benchmark | 0.0 | 0.22 | 0.30 | 0.00 | ✗ | 11513 | 491 |
| KG-BR-ShippingService | benchmark | 0.0 | 0.22 | 0.37 | 0.05 | ✗ | 10539 | 399 |
| KG-BR-AdService | benchmark | 0.0 | 1.00 | 1.00 | 0.00 | ✓ | 13433 | 478 |
| KG-BR-CheckoutService | benchmark | 0.0 | 0.67 | 1.00 | 0.00 | ✓ | 11526 | 421 |
| KG-BR-EmailService | benchmark | 0.0 | 0.00 | 0.37 | 0.39 | ✗ | 11559 | 409 |
| KG-BR-PaymentService | benchmark | 0.0 | 0.00 | 0.00 | 0.00 | ✗ | 11328 | 387 |
| KG-BR-RecommendationService | benchmark | 0.0 | 0.33 | 1.00 | 0.00 | ✓ | 11371 | 452 |
| KG-CC-Frontend-PaymentService | benchmark | 0.0 | 0.00\* | 0.07 | 0.09 | ✗ | 11682 | 493 |
| KG-CC-Frontend-EmailService | benchmark | 0.0 | 0.00\* | 0.13 | 0.09 | ✗ | 11772 | 470 |
| KG-CC-Frontend-ShippingService-allpaths | benchmark | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 15169 | 497 |
| KG-CC-CheckoutService-leaves | benchmark | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 13330 | 500 |
| KG-DB-product_id-crossdb | benchmark | 0.0 | 0.17\* | 0.23 | 0.05 | ✗ | 13855 | 554 |
| KG-DB-postgres-tables | benchmark | 0.0 | 0.00\* | 0.31 | 0.08 | ✗ | 11027 | 501 |
| KG-DB-redis-cart-fields | benchmark | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 10976 | 393 |
| KG-FD-postgresql | benchmark | 0.7 | 0.22 | 1.00 | 0.00 | ✓ | 20597 | 935 |
| KG-FD-json | benchmark | 0.0 | 0.86 | 1.00 | 0.00 | ✓ | 18296 | 808 |
| KG-CF-second-place-tie | benchmark | 0.0 | 0.00\* | 0.67 | 0.47 | ✓ | 12093 | 448 |
| KG-DD-Frontend-ProductCatalogService | benchmark | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 16491 | 695 |
| KG-ST-AdService | benchmark | 0.0 | 0.00\* | 1.00 | 0.00 | ✓ | 15645 | 630 |
| S1 | scenario | 0.0 | 1.00 | 1.00 | 0.00 | ✓ | 22021 | 949 |
| S2 | scenario | 0.0 | 0.67 | 1.00 | 0.00 | ✓ | 15816 | 715 |
| S3 | scenario | 0.0 | 0.76 | 0.00 | 0.00 | ✗ | 21840 | 1024 |
| S4 | scenario | 0.0 | 0.78 | 0.73 | 0.38 | ✓ | 20709 | 1024 |
| S5 | scenario | 0.0 | 0.67 | 1.00 | 0.00 | ✓ | 13864 | 518 |
| S1-Q2 | scenario | 0.0 | 0.67 | 0.90 | 0.08 | ✓ | 16620 | 681 |
| S2-Q2 | scenario | 0.0 | 0.44 | 0.97 | 0.05 | ✓ | 18338 | 775 |
| S3-Q2 | scenario | 0.7 | 0.81 | 0.83 | 0.24 | ✓ | 20762 | 843 |
| S4-Q2 | scenario | 0.0 | 0.22 | 1.00 | 0.00 | ✓ | 16352 | 574 |
| S5-Q2 | scenario | 0.0 | 1.00 | 1.00 | 0.00 | ✓ | 17458 | 553 |
| S6-Q1 | scenario | 0.0 | 0.80 | 0.00 | 0.00 | ✗ | 25510 | 1024 |
| S6-Q2 | scenario | 0.0 | 0.00 | 0.20 | 0.00 | ✗ | 25443 | 1023 |
| S6-Q3 | scenario | 0.0 | 0.22 | 0.00 | 0.00 | ✗ | 17752 | 537 |
| S7-Q1 | scenario | 0.0 | 0.67 | 0.33 | 0.19 | ✗ | 22672 | 1024 |
| S7-Q2 | scenario | 0.0 | 0.67 | 0.20 | 0.00 | ✗ | 17380 | 758 |
| S7-Q3 | scenario | 0.0 | 0.67 | 0.00 | 0.00 | ✗ | 21365 | 1024 |
| S8-Q1 | scenario | 0.0 | 0.50 | 0.00 | 0.00 | ✗ | 21810 | 1020 |
| S8-Q2 | scenario | 0.0 | 0.67 | 1.00 | 0.00 | ✓ | 21618 | 1024 |
| S8-Q3 | scenario | 0.0 | 0.67 | 0.00 | 0.00 | ✗ | 17453 | 822 |
| S9-Q1 | scenario | 0.0 | 0.80 | 0.13 | 0.09 | ✗ | 22232 | 1024 |
| S9-Q2 | scenario | 0.0 | 0.00 | 0.40 | 0.37 | ✗ | 18135 | 829 |
| S9-Q3 | scenario | 0.0 | 0.33 | 0.93 | 0.05 | ✓ | 22311 | 1024 |
| S10-Q1 | scenario | 0.0 | 0.33 | 0.20 | 0.00 | ✗ | 19358 | 767 |
| S10-Q2 | scenario | 0.0 | 0.00 | 0.73 | 0.12 | ✓ | 21788 | 1022 |
| S10-Q3 | scenario | 0.0 | 0.00 | 0.67 | 0.33 | ✓ | 19921 | 875 |
| S0a | control | 0.0 | 0.00\* | 0.07 | 0.09 | ✗ | 22936 | 1024 |
| S0b | control | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 20193 | 1001 |
| S0c | control | 0.0 | 0.00\* | 0.13 | 0.09 | ✗ | 22390 | 974 |
| S0d | control | 0.0 | 0.00\* | 0.00 | 0.00 | ✗ | 21393 | 1024 |

> \* Blast-F1 no está semánticamente definido para esta pregunta (la consulta no pide un conjunto de impacto); se excluye de la media del subconjunto válido. Macro vs micro de alucinación y este caveat se explican en `docs/experiments/experiment_iteration_1_rag_baseline_analysis.md` §3/§5.

## Alucinaciones estructurales detectadas

_(aristas afirmadas que no existen en el KG, sobre todas las repeticiones)_

- **KG-FD-postgresql** (rep 3): afirma `checkoutservice --calls--> recommendationservice` → no existe en el KG.
- **KG-FD-postgresql** (rep 3): afirma `checkoutservice --calls--> adservice` → no existe en el KG.
- **S3-Q2** (rep 2): afirma `productcatalogservice --affects--> adservice` → no existe en el KG.
- **S3-Q2** (rep 2): afirma `productcatalogservice --affects--> emailservice` → no existe en el KG.
