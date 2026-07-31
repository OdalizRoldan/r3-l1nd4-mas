# Comparación — mas-kg vs baseline

| Métrica | baseline | mas-kg | Δ (sys−ref) | IC95% Δ | Wilcoxon p | Cliff's δ | Mejor |
|---|---|---|---|---|---|---|---|
| Alucinación (macro) (n=12) | 0.075 | 0.0069 | -0.0681 | [-0.1861, 0.0083] | 0.3750 | -0.1736 | ↓ mejor |
| Sin grounding (macro) (n=12) | 0.1432 | 0.0481 | -0.0951 | [-0.216, -0.0113] | 0.0781 | -0.3194 | ↓ mejor |
| Blast-F1 (n=7) | 0.6297 | 0.5794 | -0.0504 | [-0.1905, 0.0945] | 0.6250 | -0.0612 | ↑ mejor |
| Score juez (n=12) | 0.6111 | 0.7861 | +0.175 | [-0.0472, 0.4222] | 0.2500 | 0.2917 | ↑ mejor |
| Latencia (ms) (n=12) | 16123.6056 | 42881.3417 | +26757.7361 | [17760.9874, 36602.5384] | 0.0005 | 0.875 | ↓ mejor |

## Acierto causa raíz (McNemar)
- baseline: 7/12 · MAS: 10/12
- discordantes: ref-solo=0, sys-solo=3 · **McNemar p = 0.25**

## Tokens (descriptivo)
- baseline: 1583 · MAS: 15732 · **ratio MAS/baseline = 9.94×**

## Alucinación estructural (micro, descriptivo)
- baseline: 4.57% · MAS: 0.57%
- sin grounding (aristas falsas + servicios inexistentes) — baseline: 13.14% · MAS: 5.14%
