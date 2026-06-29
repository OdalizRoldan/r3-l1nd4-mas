# Comparación — mas-single-agent vs mas-full

| Métrica | mas-full | mas-single-agent | Δ (sys−ref) | IC95% Δ | Wilcoxon p | Cliff's δ | Mejor |
|---|---|---|---|---|---|---|---|
| Alucinación (macro) (n=12) | 0.0069 | 0.0 | -0.0069 | [-0.0208, 0.0] | 1.0000 | -0.0833 | ↓ mejor |
| Blast-F1 (n=7) | 0.5794 | 0.5397 | -0.0397 | [-0.119, 0.0] | 1.0000 | -0.102 | ↑ mejor |
| Score juez (n=12) | 0.7861 | 0.8556 | +0.0694 | [-0.025, 0.2111] | 0.4375 | 0.0625 | ↑ mejor |
| Latencia (ms) (n=12) | 42881.3417 | 22551.6 | -20329.7417 | [-29041.8849, -12931.8512] | 0.0005 | -0.7083 | ↓ mejor |

## Acierto causa raíz (McNemar)
- baseline: 10/12 · MAS: 11/12
- discordantes: ref-solo=0, sys-solo=1 · **McNemar p = 1.0**

## Tokens (descriptivo)
- baseline: 15732 · MAS: 8640 · **ratio MAS/baseline = 0.55×**

## Alucinación estructural (micro, descriptivo)
- baseline: 0.57% · MAS: 0.00%


# Comparación — mas-no-counterfactual vs mas-full

| Métrica | mas-full | mas-no-counterfactual | Δ (sys−ref) | IC95% Δ | Wilcoxon p | Cliff's δ | Mejor |
|---|---|---|---|---|---|---|---|
| Alucinación (macro) (n=12) | 0.0069 | 0.0353 | +0.0284 | [-0.0139, 0.0845] | 0.5000 | 0.0972 | ↓ mejor |
| Blast-F1 (n=7) | 0.5794 | 0.6032 | +0.0238 | [-0.0714, 0.1428] | 1.0000 | 0.0204 | ↑ mejor |
| Score juez (n=12) | 0.7861 | 0.8083 | +0.0222 | [-0.0472, 0.1056] | 0.6250 | 0.0278 | ↑ mejor |
| Latencia (ms) (n=12) | 42881.3417 | 47241.4778 | +4360.1361 | [-2464.967, 12064.7969] | 0.5186 | 0.125 | ↓ mejor |

## Acierto causa raíz (McNemar)
- baseline: 10/12 · MAS: 11/12
- discordantes: ref-solo=0, sys-solo=1 · **McNemar p = 1.0**

## Tokens (descriptivo)
- baseline: 15732 · MAS: 15462 · **ratio MAS/baseline = 0.98×**

## Alucinación estructural (micro, descriptivo)
- baseline: 0.57% · MAS: 3.77%


# Comparación — mas-no-memory vs mas-full

| Métrica | mas-full | mas-no-memory | Δ (sys−ref) | IC95% Δ | Wilcoxon p | Cliff's δ | Mejor |
|---|---|---|---|---|---|---|---|
| Alucinación (macro) (n=12) | 0.0069 | 0.0056 | -0.0014 | [-0.0208, 0.0167] | 1.0000 | -0.0069 | ↓ mejor |
| Blast-F1 (n=7) | 0.5794 | 0.5794 | +0.0 | [-0.1428, 0.1428] | 1.0000 | 0.0204 | ↑ mejor |
| Score juez (n=12) | 0.7861 | 0.775 | -0.0111 | [-0.0444, 0.0306] | 0.5625 | -0.0347 | ↑ mejor |
| Latencia (ms) (n=12) | 42881.3417 | 43349.0278 | +467.6861 | [-2083.3289, 2885.2479] | 0.4238 | 0.0972 | ↓ mejor |

## Acierto causa raíz (McNemar)
- baseline: 10/12 · MAS: 10/12
- discordantes: ref-solo=0, sys-solo=0 · **McNemar p = 1.0**

## Tokens (descriptivo)
- baseline: 15732 · MAS: 16534 · **ratio MAS/baseline = 1.05×**

## Alucinación estructural (micro, descriptivo)
- baseline: 0.57% · MAS: 1.06%
