# Comparacion — MAS-KG vs RAG

| Metrica | RAG | MAS-KG | Delta (sys-ref) | IC95% Delta | Wilcoxon p | Cliff's d | Mejor |
|---|---|---|---|---|---|---|---|
| Score juez (n=56) | 0.4507 | 0.825 | +0.3743 | [0.2567, 0.4903] | 0.0000 | 0.5 | mayor mejor |
| Blast-F1 (n=37) | 0.4969 | 0.6793 | +0.1824 | [0.0546, 0.3099] | 0.0150 | 0.3039 | mayor mejor |
| Sin grounding (macro) (n=56) | 0.06 | 0.0315 | -0.0285 | [-0.0635, 0.0037] | 0.1445 | -0.0679 | menor mejor |
| Latencia (ms) (n=56) | 17021.7565 | 43166.1149 | +26144.3583 | [20628.8857, 32347.1887] | 0.0000 | 0.7309 | menor mejor |
| Tokens salida (n=56) | 722.9405 | 2741.2083 | +2018.2678 | [1608.9467, 2457.7842] | 0.0000 | 0.7427 | menor mejor |

## Acierto causa raiz (McNemar)
- RAG: 23/56 · MAS-KG: 47/56
- discordantes: ref-solo=1, sys-solo=25 · **McNemar p = 0.0**

## Tokens totales (descriptivo)
- RAG: 1850 · MAS-KG: 16565 · **ratio = 8.96x**

## Alucinacion agregada micro (descriptivo)
Cada afirmacion pesa igual (los conteos se acumulan sobre todas las repeticiones y se divide una sola vez), a diferencia de la macro de la tabla, que promedia por consulta.

| Tasa | RAG | MAS-KG | Claims evaluados |
|---|---|---|---|
| Alucinacion estructural | 0.83% | 0.84% (1.0x menor) | 523 / 739 |
| Sin grounding | 8.80% | 3.65% (2.4x menor) | 523 / 739 |

## Majority@3 / Pass@3 (EoG)

| Sistema | n preguntas | Majority@3 | Pass@3 |
|---|---|---|---|
| RAG | 56 | 41.07% | 46.43% |
| MAS-KG | 56 | 83.93% | 87.50% |

## Tasa de falsos positivos en controles S0a-S0d (RF6)

| Sistema | repeticiones | declaro correctamente 'sin fallo' | tasa FP |
|---|---|---|---|
| RAG | 12 | 0 | 100.00% |
| MAS-KG | 12 | 0 | 100.00% |

## Delta base->perturbado por sistema (BEN-011, n=19 c/u)

### RAG: base vs perturbado
# Comparacion — RAG-perturbado vs RAG-base

| Metrica | RAG-base | RAG-perturbado | Delta (sys-ref) | IC95% Delta | Wilcoxon p | Cliff's d | Mejor |
|---|---|---|---|---|---|---|---|
| Score juez (n=19) | 0.2632 | 0.2035 | -0.0596 | [-0.2088, 0.0912] | 0.4236 | -0.1274 | mayor mejor |
| Blast-F1 (n=15) | 0.4215 | 0.4156 | -0.0059 | [-0.1955, 0.183] | 0.8751 | -0.0578 | mayor mejor |
| Sin grounding (macro) (n=19) | 0.0693 | 0.2316 | +0.1623 | [0.0424, 0.2934] | 0.0205 | 0.3075 | menor mejor |
| Latencia (ms) (n=19) | 21139.9561 | 20093.5965 | -1046.3597 | [-2385.2822, 304.9409] | 0.2101 | -0.1247 | menor mejor |
| Tokens salida (n=19) | 937.9298 | 913.2105 | -24.7193 | [-97.4917, 44.0175] | 0.7532 | -0.0139 | menor mejor |

## Acierto causa raiz (McNemar)
- RAG-base: 4/19 · RAG-perturbado: 3/19
- discordantes: ref-solo=2, sys-solo=1 · **McNemar p = 1.0**

## Tokens totales (descriptivo)
- RAG-base: 2519 · RAG-perturbado: 2373 · **ratio = 0.94x**

## Alucinacion agregada micro (descriptivo)
Cada afirmacion pesa igual (los conteos se acumulan sobre todas las repeticiones y se divide una sola vez), a diferencia de la macro de la tabla, que promedia por consulta.

| Tasa | RAG-base | RAG-perturbado | Claims evaluados |
|---|---|---|---|
| Alucinacion estructural | 0.00% | 7.52% (0.0x menor) | 215 / 168 |
| Sin grounding | 7.44% | 26.79% (0.3x menor) | 215 / 168 |

### MAS-KG: base vs perturbado
# Comparacion — MAS-perturbado vs MAS-base

| Metrica | MAS-base | MAS-perturbado | Delta (sys-ref) | IC95% Delta | Wilcoxon p | Cliff's d | Mejor |
|---|---|---|---|---|---|---|---|
| Score juez (n=19) | 0.7263 | 0.7167 | -0.0096 | [-0.0728, 0.0474] | 1.0000 | 0.0305 | mayor mejor |
| Blast-F1 (n=15) | 0.6593 | 0.7333 | +0.0741 | [-0.0889, 0.2296] | 0.2930 | 0.1556 | mayor mejor |
| Sin grounding (macro) (n=19) | 0.0469 | 0.1974 | +0.1504 | [0.0485, 0.268] | 0.0283 | 0.2299 | menor mejor |
| Latencia (ms) (n=19) | 61520.6579 | 70422.8123 | +8902.1544 | [2037.3428, 15559.0718] | 0.0181 | 0.3296 | menor mejor |
| Tokens salida (n=19) | 4169.5438 | 4833.6316 | +664.0877 | [206.5833, 1125.5728] | 0.0108 | 0.3075 | menor mejor |

## Acierto causa raiz (McNemar)
- MAS-base: 14/19 · MAS-perturbado: 13/19
- discordantes: ref-solo=1, sys-solo=0 · **McNemar p = 1.0**

## Tokens totales (descriptivo)
- MAS-base: 24600 · MAS-perturbado: 29038 · **ratio = 1.18x**

## Alucinacion agregada micro (descriptivo)
Cada afirmacion pesa igual (los conteos se acumulan sobre todas las repeticiones y se divide una sola vez), a diferencia de la macro de la tabla, que promedia por consulta.

| Tasa | MAS-base | MAS-perturbado | Claims evaluados |
|---|---|---|---|
| Alucinacion estructural | 0.00% | 0.53% (0.0x menor) | 237 / 245 |
| Sin grounding | 5.06% | 24.08% (0.2x menor) | 237 / 245 |

## Por nivel de tarea — RAG

| Tag | n | score medio | acierto causa raiz | sin grounding |
|---|---|---|---|---|
| RCA | 10 | 0.44 | 40.00% | 10.22% |
| deteccion | 4 | 0.05 | 0.00% | 8.89% |
| localizacion | 42 | 0.4913 | 45.24% | 4.71% |

## Por nivel de tarea — MAS-KG

| Tag | n | score medio | acierto causa raiz | sin grounding |
|---|---|---|---|---|
| RCA | 10 | 0.965 | 96.67% | 3.11% |
| deteccion | 4 | 0.0 | 0.00% | 12.99% |
| localizacion | 42 | 0.8702 | 86.51% | 2.22% |

## Por tipo de fallo — RAG

| Tag | n | score medio | acierto causa raiz | sin grounding |
|---|---|---|---|---|
| codigo | 3 | 0.3333 | 33.33% | 19.26% |
| multi | 3 | 0.4889 | 44.44% | 0.00% |
| ninguno | 31 | 0.3872 | 32.26% | 3.34% |
| recurso | 14 | 0.6952 | 69.05% | 11.87% |
| red | 5 | 0.2067 | 20.00% | 1.67% |

## Por tipo de fallo — MAS-KG

| Tag | n | score medio | acierto causa raiz | sin grounding |
|---|---|---|---|---|
| codigo | 3 | 1.0 | 100.00% | 3.70% |
| multi | 3 | 0.8167 | 77.78% | 0.00% |
| ninguno | 31 | 0.7312 | 73.12% | 2.98% |
| recurso | 14 | 0.9393 | 92.86% | 4.72% |
| red | 5 | 0.9867 | 100.00% | 1.33% |

