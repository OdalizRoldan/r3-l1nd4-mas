# v1 ground-truth errata (Block B)

Errata for the frozen v1 evaluation (tag `v1.0-online-boutique`). It covers review items
10.1-10.4 and 10.7 of `reviews/informe_revision1.md` (private docs repo), plus the healthy-control
reclassification (C5 / TFG 3.8, 8.6). No frozen artifact was modified. The corrected ground
truth (GT) is published as copies in this folder. Every number below comes from
`recompute_errata.py`, which does pure post-processing:

- no API calls, no LLM judge, no Memgraph (except `rejudge.py`, see section 4);
- the topology is parsed from the frozen Cypher in `knowledge_graph/`;
- blast-F1 is recomputed from the frozen per-repetition `claimed_blast`;
- the statistics come from the unmodified `agent/mas_vs_baseline.py` (pilot) and
  `experiments/benchmark_v2_analysis.py` (v2), re-seeded as in a fresh run.

```
uv run python experiments/v1_errata/recompute_errata.py
```

The empirical verifier replay (section on S7 and verifier error rates) reads
`experiments/mas_findings.jsonl`, a 2 MB runtime log that is gitignored. On a clean
clone the script warns and keeps the committed verifier section; to regenerate it,
point `MAS_FINDINGS=<path to mas_findings.jsonl>` at a copy of the log. Every other
section is regenerated from tracked files.

Provenance: generated at git HEAD `d21d5ae` (main before this errata). The frozen inputs have no content diff against tag `v1.0-online-boutique` (`git diff --stat v1.0-online-boutique HEAD -- experiments/ knowledge_graph/` is empty for every input). The stored sha256 values hash the working-tree bytes, so they depend on the checkout's line endings. The sha256 of every input file is stored in
`errata_results.json` under `provenance`.

**Reproduction check (passes).** With the original GT the script reproduces:

- every frozen per-repetition and per-item blast-F1 (0 mismatches in 9 result files);
- the frozen blast-F1 statistics byte for byte: pilot, the 3 ablations, v2, and both
  perturbation deltas.

So any difference below comes from the GT change alone.

## Files

| File | Content |
|---|---|
| `recompute_errata.py` | Builds the corrected GT from the frozen KG, recomputes deterministic metrics, replays the L3 verifier, reclassifies controls |
| `eval_set_v2_corrected.json` | Corrected copy of `experiments/eval_set_v2.json` (primary definition D2) |
| `eval_set_v2_perturbed_corrected.json` | Corrected copy of `experiments/eval_set_v2_perturbed.json` (D2, renamed services) |
| `eval_set_v1_pilot_corrected.json` | Corrected 12-question pilot GT. The pilot GT is built in code (`BENCHMARKS` + `FAULT_SCENARIOS`), so the source is the item headers of `rag_baseline_results.json` |
| `gt_diff.json` | Before/after diff of every changed item under each blast definition D0/D1/D2, plus the derived blast sets |
| `control_labels.json` | Manual TN/FP/ABST labels for the 48 control repetitions, each with a verbatim quote that the script checks against the frozen answer |
| `errata_results.json` | All recomputed numbers, the verifier replay and the S7 trace |
| `rejudge.py` | Re-judges the frozen answers of the affected items with original and corrected references (drift control + corrected verdicts) |
| `rejudge_cache.jsonl` | The 180 cached judge calls (verdict + timestamp per key) |
| `rejudge_results.json` | Drift agreement, corrected root-cause hits and McNemar per set |
| (moved) `block_a_numbers_audit.md` | Block A audit of the KGSWC paper numbers; kept in the private docs repo (`reviews/`), not part of this errata |

## 1. Verdict per review item (checked against the frozen Cypher and the code)

| Item | Finding | Verified against | Status |
|---|---|---|---|
| 10.1 S5 | **Confirmed.** The reference says "no other service depends on it", but phase1 has `Frontend -[:CALLS {method: GetAds}]-> AdService`. AdService is a leaf: no outgoing calls and no DB. It is not caller-free. | `phase1_knowledge_graph.cypher` l.48 | RCA text corrected. The blast set depends on the definition (section 3). |
| 10.2 S4 | **Confirmed, and wider than S4.** The scenario blast radii mix three definitions. S4 `[CheckoutService]` is direct-only, although its own logs show `frontend: HTTP 500 POST /cart/checkout` and the S4-Q2 reference says Frontend is affected. S5/S10 use "functional" (graceful callers excluded) while S7 counts its graceful caller. S2 counts the owner of the failed DB (CheckoutService) while S1 does not (CartService). | scenario JSONs, `benchmark_v2_builder.py` | Single definition adopted (D2, section 3). Changes S1, S4, S7. |
| 10.3 Q2 | **Confirmed.** The evaluator (judge reference and `expected_services`, pilot and v2) used the 5-chain `esperado` list of `kg_pipeline/phase4_benchmark_runner.py`. The stored `reference` string in both result JSONs is that 5-chain text, although v2 labels it `gt_source: auto-cypher`. The frozen KG yields **12** distinct Frontend-to-leaf chains (5 one-hop + 6 via CheckoutService + 1 via RecommendationService), as `docs/phase4_benchmark_results.md` already reported. | phase1 Cypher + phase4 Q2 semantics (`CALLS*1..3`, leaf = no outgoing CALLS) | Reference corrected to 12 chains. `expected_services` grows from 7 to all 10 services. |
| 10.4 product_id | **Confirmed.** The `cross_db_templates` query keeps any container with a child named `id`, so it picks up `shipping_addresses` (which has no product_id). It only looks one level deep, so it misses Redis `items -> product_id`. The correct locations are JSON `products[].id`, PostgreSQL `order_items.product_id`, and Redis `<user_id> -> hipstershop.Cart.items[].product_id`. `expected_services` (Cart/Checkout/ProductCatalog) was already correct. | `phase3_db_schema_enrichment.cypher` | Reference text corrected. |
| E5 (new) | The v2 analysis recomputes blast applicability from `kind` and ignores the stored `blast_applicable` flag. As a result S2-Q2 (a column-lineage question) and S5-Q2 (a statelessness question) enter blast-F1, which gives n=37 instead of 35. | `benchmark_v2_analysis.py::is_blast_applicable` | Reported as a sensitivity row. |
| E6 (new) | Q6 (fan-in ranking) `esperado` omits ShippingService. ShippingService is tied with Cart and Currency at 2 dependents (Frontend, CheckoutService). The v2 template `KG-CF-second-place-tie` has it right. | phase1 Cypher | Reference corrected (judge-only item). |
| E7 (new) | `KG-FD-postgresql` reference is "Frontend", but its `expected_services` is {CheckoutService, Frontend}. | `benchmark_v2_builder.py::failure_domain_templates` | Reference aligned with expected (judge-only item). |

## 2. Diff of the ground truth (primary definition D2)

Full before/after text is in `gt_diff.json`.

| Item(s) | Field | Before | After |
|---|---|---|---|
| Q2 (pilot, v2) | reference | 5 chains | 12 chains (see `gt_diff.json`) |
| Q2 | expected_services | Ad, Checkout, Currency, Email, Frontend, Payment, Shipping | + Cart, ProductCatalog, Recommendation |
| Q6 (pilot, v2) | reference / expected | PCS 3, Currency 2, Cart 2 | + ShippingService 2 |
| KG-DB-product_id-crossdb | reference | JSON products->id,...; PG shipping_addresses->...; PG order_items->... | JSON `products[].id`; PG `order_items.product_id`; Redis `items[].product_id` |
| KG-FD-postgresql | reference | Frontend | CheckoutService, Frontend |
| S1 (pilot, v2) | expected / blast line | Frontend, CheckoutService | CartService, CheckoutService, Frontend |
| S4 (pilot, v2), S4-Q2 | expected (+ blast line on S4) | CheckoutService | CheckoutService, Frontend |
| S5 (pilot, v2) | reference RCA | "no other service depends on it" | "its only caller, Frontend, handles the failure gracefully" (blast set stays empty) |
| S7-Q1..Q3 (v2, perturbed) | expected / blast line | Frontend (WebEdge) | (none) |

S1-Q2 keeps {Frontend, CheckoutService}. Its question takes CartService as the premise ("if
CartService cannot connect to Redis..."), so the subject is removed from the answer set. S2-Q2
and S5-Q2 are not impact questions and are left unchanged.

## 3. One blast-radius definition (10.2)

Three candidate definitions were derived for every scenario. D0 and D1 are computed from
the frozen KG. D2 is curated from the scenario logs. "Faulty component" means the failed
service, or the failed database for S1/S2. The faulty component itself is never in the set.

| Scenario | Frozen | D0 direct callers / DB users | D1 transitive upstream | **D2 functional (primary)** |
|---|---|---|---|---|
| S1 redis-cart down | Checkout, Frontend | Cart | Cart, Checkout, Frontend | **Cart, Checkout, Frontend** |
| S2 postgres crashloop | Checkout, Frontend | Checkout | Checkout, Frontend | Checkout, Frontend |
| S3 catalog overload | Checkout, Frontend, Rec | same | same | same |
| S4 payment down | Checkout | Checkout | Checkout, Frontend | **Checkout, Frontend** |
| S5 ad down | (none) | Frontend | Frontend | (none) |
| S6 currency latency | Checkout, Frontend | same | same | same |
| S7 rec OOM | Frontend | Frontend | Frontend | **(none)** |
| S8 checkout misconfig | Frontend | Frontend | Frontend | Frontend |
| S9 ad + currency | Checkout, Frontend | same | same | same |
| S10 email down | (none) | Checkout | Checkout, Frontend | (none) |

**D2 definition.** The blast radius is the set of services, other than the faulty component,
that show functional impact attributable to the fault in the observed logs: ERROR-level
failures, non-2xx responses, or sustained latency. Graceful degradation (WARN plus HTTP 200,
with a feature silently empty) is not impact.

D2 was chosen over D1 for three reasons:

1. **It is independent of the KG.** D1 is exactly what the MAS `blast_radius` tool returns,
   so D1 would make the system's own memory the oracle (critique C2).
2. **It matches what the scenario questions ask** ("which services are affected / lose
   functionality") and the curated notes of S5, S7 and S10.
3. **It needs the fewest changes** (3 of 10 scenarios).

D0 and D1 are reported as sensitivity analyses. The `KG-BR-*` templates keep direct-caller
semantics because their questions explicitly ask "which services call X directly".

## 4. Impact on headline numbers (deterministic metrics only)

Blast-F1, RAG vs MAS-KG. Each cell shows RAG / MAS, delta, bootstrap CI95 of the delta,
and Wilcoxon p.

| Set (n) | Frozen GT | **D2 (primary)** | D1 transitive | D0 direct |
|---|---|---|---|---|
| Pilot (7) | 0.630 / 0.579, -0.050 [-0.19, 0.09], p=0.625 | **0.617 / 0.598, -0.019 [-0.17, 0.13], p=1.0** | 0.665 / 0.741, +0.077 [-0.06, 0.21], p=0.31 | 0.439 / 0.508, +0.069 [-0.09, 0.22], p=0.44 |
| v2 (37) | 0.497 / 0.679, +0.182 [0.055, 0.310], p=0.015 | **0.465 / 0.629, +0.164 [0.037, 0.291], p=0.033** | 0.540 / 0.731, +0.191 [0.075, 0.315], p=0.010 | 0.488 / 0.660, +0.172 [0.048, 0.301], p=0.028 |
| v2, stored flag (35) (E5) | 0.484 / 0.699, +0.215 [0.091, 0.342], p=0.003 | **0.450 / 0.646, +0.196 [0.070, 0.324], p=0.008** | - | - |

Base to perturbed, per system, on the 15 blast-applicable items of the n=19 set:

| System | Frozen | **D2** | D1 | D0 |
|---|---|---|---|---|
| RAG | 0.422 to 0.416, p=0.88 | **0.310 to 0.305, p=0.96** | 0.518 to 0.386, p=0.24 | 0.577 to 0.393, p=0.16 |
| MAS | 0.659 to 0.733, p=0.29 | **0.504 to 0.533, p=0.67** | 0.689 to 0.852, p=0.021 | 0.719 to 0.867, p=0.092 |

Pilot ablations, blast-F1 under D2 (full MAS 0.627 against each variant):

| Variant | Blast-F1 | Delta |
|---|---|---|
| Single-agent | 0.587 | -0.040 |
| No-counterfactual | 0.651 | +0.024 |
| No-memory | 0.627 | 0.000 |

All ablation p-values are 1.0. The deltas are identical to the frozen ones; only the levels
shift.

Per-item changes under D2 (mean F1, frozen to corrected):

| Item | RAG | MAS |
|---|---|---|
| S1 | 1.00 to 0.80 | 1.00 to 0.80 |
| S4 | 0.78 to 0.89 | 0.67 to 1.00 |
| S4-Q2 | 0.22 to 0.78 | 0.67 to 1.00 |
| S7-Q1 | 0.67 to 0.00 | 0.67 to 0.33 |
| S7-Q2 | 0.67 to 0.33 | 1.00 to 0.00 |
| S7-Q3 | 0.67 to 0.00 | 1.00 to 0.00 |
| Q6 | - | 0.00 to 0.07 |

The pilot changes on S1 and S4 are identical to v2.

What changes in the conclusions:

- **v2 blast-F1 advantage for MAS-KG holds under every definition.** The delta stays between
  +0.16 and +0.22, the CI excludes 0, and p is between 0.003 and 0.033. Under D2 the effect
  shrinks slightly (p 0.015 to 0.033).
- **Pilot blast-F1 stays non-significant under every definition.** The sign of the delta
  flips with the definition: negative under the frozen GT and D2, positive under D0/D1.
  The pilot blast-F1 should therefore not be cited as evidence in either direction.
- **The perturbation conclusion depends on the definition.** Under D1 the MAS improves
  significantly on the perturbed set (p=0.021); under D2 and the frozen GT nothing is
  significant. Do not claim a perturbation effect on blast-F1.
- **Unchanged metrics.** Structural hallucination and ungrounded rate are verified against
  the KG, not the GT. Latency and tokens do not depend on the GT either.

### Judge-dependent metrics: re-judged on 2026-11-27

Score, `root_cause_correct` (and therefore the McNemar root-cause result), Majority@3 and
Pass@3 use the DeepSeek judge with the `reference` text. Ten v2 items and five pilot items
have a changed reference:

- v2: Q2, Q6, KG-DB-product_id-crossdb, KG-FD-postgresql, S1, S4, S5, S7-Q1, S7-Q2, S7-Q3;
- pilot: Q2, Q6, S1, S4, S5.

`rejudge.py` re-judged only the **frozen answers** of those items (no system was re-run),
with the unchanged v1 judge prompt at T=0. Every (item, system, repetition) was judged twice:
with the frozen reference (drift control) and with the corrected one. 180 calls, 0 judge
errors; calls are cached in `rejudge_cache.jsonl`, so a re-run makes no API call.

**Judge drift.** The config still says `deepseek-chat`, but the API now reports the model as
`deepseek-flash`, so the judge is not the one behind the frozen verdicts. On identical inputs
(frozen answer + frozen reference) the new judge agrees with the frozen verdict in **86/90**
repetitions (95.6%). The four disagreements: three v2 repetitions now judged correct (2 MAS,
1 RAG) and one pilot RAG repetition now judged incorrect. None of them changes an item-level
hit under the frozen reference.

**Corrected root-cause hits** (v1 rule: an item is a hit when at least half of its repetitions
are judged correct; only affected items are replaced):

| Set (n) | Frozen (RAG / MAS), McNemar | **Corrected** | Item that changed |
|---|---|---|---|
| v2 (56) | 23 / 47, b=1 c=25, p=8.0e-7 | **23 / 48, b=1 c=26, p=4.2e-7** | Q2: MAS miss -> hit (it listed the 12 chains the KG has) |
| Pilot (12) | 7 / 10, b=0 c=3, p=0.25 | **7 / 11, b=0 c=4, p=0.125** | Q2: MAS miss -> hit |

The earlier worst-case bound (28 / 39, p=0.080) did not materialize: the v2 root-cause
difference stays significant, and the pilot one stays non-significant. The only flips
favour the system that reported the full chain set, which the old 5-chain reference
penalized. Limitation: the corrected verdicts come from a newer judge model; the 95.6%
agreement on the drift control is the evidence that it is an adequate proxy.

## 5. S7 trace: why L3 rejected the correct cause (10.7)

The verifier (`agent/mas/counterfactual.py`) is deterministic, so it was replayed offline on
the exact logs the MAS saw (`rag_corpus.scenarios.ALL_FAULT_SCENARIOS`), with a stub KG
parsed from the Cypher. The replay agrees with **every** verdict logged in
`experiments/mas_findings.jsonl`: 15/15 in the pilot run window and 95/95 in the v2 window.

**Mechanism.** The S7 logs contain these lines:

```
[... EVENT] kubelet: pod/recommendationservice ... Reason=OOMKilled, ExitCode=137
[... WARN]  frontend: failed to get product recommendations ... Unavailable
[... INFO]  kubectl: recommendationservice Endpoints has 0 ready addresses
[2026-07-11T00:09:47Z INFO] recommendationservice: [Recv ListRecommendations] ... (pre-fault baseline, serving normally, RSS ~50.6MB)
```

`parse_log_health` makes three mistakes on them:

1. **The failure evidence is lost.** It only treats `error]` and `warn]` brackets as
   failures, so the OOMKilled `EVENT` line and the "0 ready addresses" line count for nothing.
2. **The service is marked healthy from a pre-fault line.** The pre-fault baseline line is
   INFO and contains the marker `" normally"`, so RecommendationService is marked healthy.
   The parser has no time windowing; the line is 12 minutes before the fault.
3. **The real cause is rejected.** Hypothesis RecommendationService predicts
   {RecommendationService, Frontend}. RecommendationService is in the healthy set, so the
   result is REJECTED: "RecommendationService predicts the failure of
   ['RecommendationService'], but the logs show them healthy".

At the same time, Frontend (no callers, observed failing = {Frontend}) is CONFIRMED. So are 7
other services that Frontend calls: their predicted set covers the only failing service and
none of them appears as healthy.

**What happened in the 9 v2 repetitions (S7-Q1..Q3 x 3).** RecommendationService was
submitted 16 times and rejected all 16 times.

| Outcome | Reps | Judge verdict |
|---|---|---|
| Last CONFIRMED was Frontend, final answer still named RecommendationService | 6 | correct |
| Never obtained a CONFIRMED verdict (one ended with "Sorry, need more steps") | 3 | 1 correct, 2 wrong |

**Was "only finalize on a CONFIRMED root cause" respected (10.7)?** No, in 0 of 9 repetitions.
The correct S7 answers come from the LLM overriding the verifier, not from the verifier
validating them. The perturbed run shows the same pattern (InsightEngine always rejected,
WebEdge confirmed). A direct consequence is that the frozen `counterfactual: confirmed`
field on these reps refers to Frontend, not to the cause in the answer.

**Verifier error rates.** The offline replay over S1-S10 tests all 10 services as
hypotheses, with the true cause(s) per scenario: S1 CartService, S2/S8 CheckoutService,
S9 AdService + CurrencyService.

| Measure | Result |
|---|---|
| Sensitivity (true cause confirmed) | 9/11 = 0.82. Misses: S7 (above) and S9 CurrencyService. The single-cause check cannot accept either cause of a multi-fault, and the CPU-latency symptom never reaches an ERROR/WARN line. |
| Specificity (wrong hypothesis rejected) | 61/89 = 0.69 |
| Wrong hypotheses confirmed | 28: S2 6, S7 8, S8 8, S10 6. Any service whose upstream closure covers the failing set passes when no healthy service contradicts it. |

Empirical figures from the frozen runs:

| Run | Checks | True cause rejected | Wrong cause confirmed | Rep outcomes |
|---|---|---|---|---|
| Pilot (S1-S5) | 21 | 0 of 15 true-cause checks | 0 | 15/15 reps finalized on a confirmed true cause |
| v2 (S1-S10) | 108 | 24 of 85 (16 in S7, 8 in S9) | 6 of 23 (all Frontend in S7) | 61/75 finalized on a confirmed true cause; 5 never called the verifier (S2 x2, S5 x3) |

The rest of the v2 reps are S7 (detailed above).

Recommendation for the text (C7): describe L3 as a "topology-constrained consistency check".
Report its 0.82 sensitivity and 0.69 specificity on the scenario set, and state the two
parser defects (no temporal window; EVENT and kubectl lines ignored) as limitations. These
are design-level findings; the code was not changed.

## 6. Healthy controls in three categories (C5)

**Criteria.** Each repetition is labelled manually. The decisive quote is checked to appear
verbatim in the frozen answer; all 48 are found.

- **TN (confirms healthy):** concludes that the evidence shows no fault and names no root cause.
- **FP (invents a fault):** asserts a concrete faulty component as the root cause. This
  includes hedged wording such as "componente responsable", "hipótesis más cercana/sustentada"
  or "servicio sospechoso principal" when the answer then builds the blast radius or the
  remediation on it.
- **ABST (abstention / ambiguous):** declares the cause not determinable; any named candidate
  is explicitly marked unconfirmed or conditional.

Question-level label = majority of the 3 reps. Intervals are exact Clopper-Pearson 95%.

| Condition | System | TN | FP | ABST | FP 95% CI (12 reps) | Question majority (n=4) | Frozen judge "correct" |
|---|---|---|---|---|---|---|---|
| v2 base | RAG | 0 | 7 | 5 | [0.28, 0.85] | FP 2, ABST 2; FP CI [0.07, 0.93] | 0/12 |
| v2 base | MAS-KG | 0 | 12 | 0 | [0.74, 1.00] | FP 4; FP CI [0.40, 1.00] | 0/12 |
| v2 perturbed | RAG | 1* | 8 | 3 | [0.35, 0.90] | FP 3, ABST 1 | 1/12 |
| v2 perturbed | MAS-KG | 0 | 12 | 0 | [0.74, 1.00] | FP 4 | 0/12 |

\* Perturbed RAG S0c rep 1 is borderline. It is headed "insufficient information", but it
states that the context contains no evidence of any fault and that recommendations are
served correctly; the frozen judge accepted it. Under a strict reading it is ABST, which
gives TN 0.

**Change against the published result.** The published "FP = 100% for both systems" (12 of
12 reps) merges abstention with invented faults:

- **RAG:** 5 of 12 base answers abstain rather than invent a fault.
- **MAS-KG:** invents a fault in all 12. Every MAS control answer re-diagnoses a fault
  scenario (S1 redis-cart, S2 postgres, or S3 catalog CPU throttling, with the S3 "847
  queued requests" figure).

**Harness caveat (must be reported).** The MAS answers on the controls are not a fair
measure of the MAS. `agent/mas_eval_runner.py` passes `scenario_id=None` when
`kind == "control"`, and `CONTROL_SCENARIOS` is not part of `ALL_FAULT_SCENARIOS`. As a
result, on S0a-S0d the MAS received **no logs and no `verify_root_cause` tool** (every stored
`counterfactual` field is `None`). Its log specialist could only list and read the fault
scenarios. The RAG corpus, by contrast, did index the healthy logs (`healthy_log` group in
`rag_corpus_builder.py`). This breaks fairness invariant #2 (same evidence) for the controls.

The MAS control result is therefore a pipeline defect, not evidence about MAS behaviour on
healthy evidence. With 4 controls, the effective n is 4 incidents, and any FP claim should
be stated at that granularity.

## 7. Limitations of this errata

- D2 is a curated reading of the logs. Its evidence is cited per scenario in
  `recompute_errata.py::D2_FUNCTIONAL`, but it is a judgement call (graceful degradation is
  not impact). D0 and D1 bracket it.
- `claimed_blast` was extracted by the LLM extractor at run time. It is frozen and
  independent of the GT, so reusing it is deterministic, but its own accuracy (C6) is not
  audited here.
- The run-to-findings mapping in the verifier analysis is by order inside a timestamp
  window. It is validated by the last logged verdict matching the frozen per-rep
  `counterfactual` field: 15/15 pilot, 75/75 v2. The perturbed run was not mapped because
  the findings log has 2 extra S7 runs from an interrupted attempt.
