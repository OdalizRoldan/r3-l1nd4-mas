# L0 dev tuning (RCE-004b), 2026-12-09

Development split only: RE2-OB rep 1, 30 cases. No LLM. Contract:
`specs/007-redesign-v2/contracts/l0_and_interface.md` §10. Logs and traces kept at
their defaults; only the metric z threshold and persistence were varied.

S = candidate services with an L0 onset in any modality. A8 = fixed pre-ranking.

| z threshold | persistence (s) | P(true in S) | mean \|S\| (of 10) | A8 AC@1 | A8 AC@3 |
|---|---|---|---|---|---|
| 3 | 10 | 1.00 | 10.0 | 0.33 | 0.83 |
| 3 | 30 | 1.00 | 9.7 | 0.33 | 0.83 |
| 3 | 60 | 1.00 | 8.4 | 0.37 | 0.93 |
| 5 | 10 | 1.00 | 9.8 | 0.33 | 0.80 |
| 5 | 30 | 1.00 | 9.1 | 0.33 | 0.83 |
| **5** | **60** | **1.00** | **7.8** | **0.37** | **0.93** |
| 8 | 10 | 1.00 | 9.4 | 0.33 | 0.83 |
| 8 | 30 | 1.00 | 8.8 | 0.33 | 0.83 |
| 8 | 60 | 1.00 | 7.4 | 0.37 | 0.90 |
| 12 | 10 | 1.00 | 9.0 | 0.33 | 0.83 |
| 12 | 30 | 1.00 | 8.7 | 0.33 | 0.83 |
| 12 | 60 | 1.00 | 7.2 | 0.37 | 0.90 |

Choice: z >= 5 with 60 s persistence (parameter version 2). It keeps the true service in
S in every dev case and has the best A8 AC@3; the differences between settings are one
or two cases out of 30, so the choice is a moderate default, not an optimum.

Finding: no threshold makes S a useful filter on OB. Most services show some persistent
anomaly after injection (propagation through the call graph; noisy Istio p95/p99 latency
and network series are the most frequent non-culprit crossings). Narrowing the
candidates is therefore L3's job (A8b, RCE-008), not the anomaly threshold's. The same
numbers on TT are computed only after the freeze, as a report.
