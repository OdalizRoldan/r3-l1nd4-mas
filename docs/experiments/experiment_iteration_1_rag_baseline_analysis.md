# Experiment — Iteration 1: RAG Baseline Diagnosis (Objective 2)

> **Stage:** Etapa 2.4 — Analysis of the control group (centralized vector RAG)
> **Date:** 2026-06-02
> **System under test:** `claude-sonnet-4-6` (provider `anthropic`) · top-k=5 · reps=3 · T=0
> **Independent judge:** `deepseek-chat` (provider `deepseek`)
> **Corpus:** 63 chunks · KG: `bolt://localhost:7687`
> **Raw data:** `experiments/rag_baseline_results.json` · **Summary:** `experiments/rag_baseline_report.md`

## Purpose of this iteration

This is the **control group** of the thesis experiment. The goal is not to make the RAG
baseline good — it is to **empirically characterize its failure modes** so that the
Multi-Agent System with Knowledge Graph (MAS-KG) has a verifiable, specific target to beat.

The central finding: **the baseline reproduces exactly the two vulnerabilities the thesis
predicts — dependency blindness and structural hallucination — and additionally exhibits a
third, unanticipated one: instability at T=0.**

---

## 1. Global reading (with one important measurement correction)

| Metric | Reported value | Honest reading |
|---|---|---|
| Root-cause hit rate | 63.9% | Real, but inflated by easy questions (Q1, Q6, S1, S2, S5) |
| Judge score (mean) | 0.611 | **Bimodal**: either near-perfect or collapses to ~0 |
| Structural hallucination rate | 7.5% | **Underestimates** the real error (see §4) |
| Blast-radius F1 (mean) | 0.395 | **Contaminated** — do not compare as-is (see §5) |
| Latency / output tokens | 16.1 s / 722 tok | Baseline for fairness comparison vs MAS |

The `score_mean` of 0.611 hides a **bimodal distribution**, not uniform mediocrity:
Q1=1.0, Q6=1.0, S1=1.0, S5=1.0 coexist with Q5=0.0 and Q3=0.07. The RAG is not "consistently
average across the board"; **it answers what fits in a single chunk and collapses on anything
that requires traversing the graph.** That dichotomy is the thesis.

### Per-question results

| ID | Type | Category | Halluc (mean count) | Blast F1 | Judge score | Root cause |
|---|---|---|---|---|---|---|
| Q1 | benchmark | blast_radius | 0.3 | 0.93 | 1.00 | ✓ |
| Q2 | benchmark | call_chain | 0.0 | 0.00\* | 0.60 | ✗ |
| Q3 | benchmark | cross_db_traceability | 0.3 | 0.17\* | 0.07 | ✗ |
| Q4 | benchmark | failure_domain | 0.0 | 0.00 | 0.47 | ✓ |
| Q5 | benchmark | dependency_depth | 0.0 | 0.00\* | 0.00 | ✗ |
| Q6 | benchmark | criticality_fanin | 0.0 | 0.00\* | 1.00 | ✓ |
| Q7 | benchmark | stateless_services | 2.0 | 0.17\* | 0.20 | ✗ |
| S1 | scenario | Redis Timeout — CartService | 0.0 | 1.00 | 1.00 | ✓ |
| S2 | scenario | PostgreSQL CrashLoop — CheckoutService | 0.0 | 0.67 | 0.87 | ✓ |
| S3 | scenario | Catalog Service Overload | 0.0 | 0.70 | 0.83 | ✓ |
| S4 | scenario | Payment Service Unavailable | 0.0 | 0.78 | 0.30 | ✗ |
| S5 | scenario | AdService Down — Leaf Node | 0.0 | 0.33 | 1.00 | ✓ |

\* Blast-F1 is not semantically meaningful for these questions (see §5).

---

## 2. Failure mode #1 — Dependency blindness (the dominant one)

Questions that require **multi-hop traversal, shortest path, or set complement** are answered
with *"insufficient information"* because top-k=5 over 63 chunks never co-locates the edges
that the answer needs:

- **Q5 (depth Frontend→PaymentService) — the cleanest demonstration.** All 3 reps refuse:
  *"we don't have the call graph."* The answer (2 hops) is trivial on a graph and impossible
  from disconnected chunks. Score 0.0 / 0.0 / 0.0.
- **Q3 (cross-DB traceability).** This is a *multi-hop join* (CheckoutService OWNS `orders` →
  column `transaction_id` ← produced by `PaymentService.Charge`). The retriever brings back
  irrelevant ShippingService/cartservice chunks; 2 of 3 reps give up. Score 0.07.
- **Q7 (stateless services).** Requires a **global negation** ("which services have NO DB?").
  Vector similarity confirms AdService (explicit chunk) but cannot enumerate the *absence*
  across all 11 services: it finds 1 of 7.

> The default behavior is **honest abstention** (low hallucination when it refuses), but
> abstention = 0 utility for RCA. The RAG is *"safe but blind."*

## 3. Failure mode #2 — Structural hallucination (when it does commit)

When the model is forced to commit, it **fabricates non-existent edges**:

- **Q7 rep2:** invents `AdService→CurrencyService`, `→ShippingService`, `→CartService`,
  `→ProductCatalogService` (4 false edges, 100% rate) and even a non-existent service,
  **`OrderService`**.
- **Q3 rep3:** invents `ShippingService→ProductCatalogService`.

These are the cases that `detect_hallucination()` catches by verifying each claimed edge
against Memgraph. That mechanism works as designed.

---

## 4. The S4 case — formal entity-blindness (the flagship example)

S4 is the scenario to document formally. Premise: *"/cart/checkout fails but /cart works."*
Real root cause: **PaymentService OOMKilled** (CheckoutService.PlaceOrder cannot complete the
Charge step).

| Rep | RCA produced | Correct? | Score |
|---|---|---|---|
| 1 | PaymentService | ✓ | 0.90 |
| 2 | **redis-cart** | ✗ | 0.00 |
| 3 | **redis-cart** | ✗ | 0.00 |

In reps 2 and 3 the model reasons: *"since /cart also fails, it must be Redis"* —
**directly contradicting the explicit premise that /cart works.** It anchors on the most
prominent entity in the retrieved context (the cart/Redis chunks dominate because the question
mentions `/cart`) instead of reasoning over the propagation structure to locate where the
failure actually occurs. This is **entity-blindness**: the system latches onto the
semantically salient node rather than tracing where the fault propagates.

**Concrete SRE implication:** 2 out of 3 times the agent would send you to restart Redis while
PaymentService keeps OOMKilling. In production that is an actively harmful diagnosis.

**Subtle methodological finding (use it — it is strong):** S4 reps 2/3 do **NOT** register as
structural hallucination, because the edges they cite (`frontend→cartservice`, etc.) *do* exist
in the KG. The error is **causal misattribution over real edges**, which the edge-level
detector cannot see.

> Therefore `halluc_rate = 7.5%` **underestimates** the real error rate, and this is precisely
> why the independent judge is needed *in addition to* the edge verifier. **The gap between the
> two metrics (judge = 0.0 vs hallucination = 0.0 on S4) is itself a result.**

---

## 5. Measurement caveats that MUST be disclosed (fairness)

For the baseline to be defensible to the advisor / a reviewer, two metric artifacts must be
reported or corrected *before* comparing against the MAS:

1. **Blast-F1 is contaminated.** Q2 (call-chain enumeration) and Q6 (fan-in) are not
   blast-radius questions, yet they have a populated `expected_services` → F1=0.0 even though
   the judge gives them 1.0. **Q6 is the flagrant case: judge=1.0 (correct), blast-F1=0.0**,
   because `expected_services` encoded the high-fan-in services while the model (correctly)
   predicted their *dependents*. → Report blast-F1 **only over the subset where it is defined**
   (S1–S5, Q1, Q4). Recomputed over the scenarios it is **≈0.70**, not 0.395.

2. **Non-determinism:** `answer_identical = False` at T=0. Document this as a variable, not as
   noise to hide.

### Recomputed blast-F1 (valid subset)

| Question | Blast F1 |
|---|---|
| Q1 | 0.93 |
| S1 | 1.00 |
| S2 | 0.67 |
| S3 | 0.70 |
| S4 | 0.78 |
| S5 | 0.33 |
| Q4 | 0.00 |
| **Mean (valid subset)** | **≈0.63** |
| Mean (scenarios S1–S5 only) | **≈0.70** |

---

## 6. Cross-cutting finding — instability at T=0

Same question, same prompt, T=0, and the result **changes across reps**:

- Q2: 0.4 / 0.4 / **1.0**
- S4: 0.9 / 0.0 / 0.0 (flips between correct RCA and blaming Redis)
- Q7: 0.3 / 0.1 / 0.2 (flips between abstention and fabricating 4 edges)

For an SRE use case this is as serious as the average error: **you cannot trust a single run.**
It is the strongest argument in favor of the MAS's deterministic traversal, and it
retroactively justifies the decision to run 3 reps. Report it with per-question standard
deviation, not just means.

---

## 7. Synthesis for the Results section

> The control group (centralized vector RAG) succeeds on diagnoses that fit within a single
> retrieved fragment (Q1, Q6, S1, S2, S5) but fails systematically on three classes of
> structural query: (a) multi-hop traversal and shortest path (Q5, Q3), where it abstains due
> to incomplete retrieval; (b) negation / set complement (Q7), where it under-reports or
> fabricates edges; and (c) causal discrimination under contradictory signals (S4), where it
> anchors on the most prominent entity and produces a confident but wrong RCA in 2 of 3 runs.
> Additionally, the system is non-deterministic at T=0, which compromises its operational
> reliability.

This gives exactly the baseline the MAS-KG must beat: not on "general quality," but on
**these specific, verifiable classes of query.**

---

## 8. Action items derived from this iteration

- [x] **Fix `rag_eval_runner`** to report blast-F1 only over the valid subset (S1–S5, Q1, Q4).
      Done: `is_blast_applicable()` gates the headline mean; the report now shows both the
      valid-subset F1 (**0.630**, n=7) and the contaminated all-questions F1 (0.395).
- [x] **Report macro *and* micro hallucination rate** — macro **7.50%** (mean of per-question
      rates, inflated by Q7's tiny denominators) vs micro **4.57%** (8 fabricated / 175 asserted
      edges, pooled). The "3/12 questions" count is the most intuitive headline.
- [x] **Add per-question standard deviation** across reps (instability evidence) — new `Score σ`
      column. S4 (σ=0.42) and Q2 (σ=0.28) are the unstable ones.
- [x] **Surface all hallucinated edges** — the report previously scanned only rep 1 (which had
      none) and wrongly printed "ninguna". Now scans all reps: 8 edges across Q1/Q3/Q7.
- [x] **Generate figures** (sub-task 319) — see §9 below.
- [ ] **Carry S4 forward** as the live-demo scenario for the MAS (sub-task 308 / defense demo).
- [ ] Keep the dual-metric framing (edge-verifier + independent judge) — the gap between them
      is a documented result.

### Reproduce (no API calls — baseline stays frozen)

```bash
# Recompute the corrected metrics + report from the frozen results JSON
uv run python agent/rag_eval_runner.py --from-json

# Regenerate the three figures from the same JSON
uv run python experiments/rag_baseline_figures.py
```

Both read only `experiments/rag_baseline_results.json`; neither hits the LLM/Memgraph, so the
non-deterministic baseline is never perturbed.

---

## 9. Figures (sub-task 319)

All three are generated by `experiments/rag_baseline_figures.py` into `experiments/figures/`,
purely from the frozen results JSON.

### `fig1_score_vs_hallucination.png` — judge score (±σ) vs hallucination, per question
Per-question bars: judge score (blue, with σ error bars over the 3 reps) against the structural
hallucination rate (red); dashed line at 0.5.
**Why it matters:** it is the single picture of the whole baseline. It makes the **bimodal
competence** visible — near-1.0 on chunk-local questions (Q1, Q6, S1, S5) and near-0 on
graph-structural ones (Q3, Q5, Q7, S4) — instead of the misleading "average 0.61". The σ error
bars double as the **instability evidence** (S4, Q2 swing wildly at T=0), and Q7's tall red bar
locates the structural hallucination. This is the figure for the Results chapter and the defense
slide.

### `fig2_s4_rep_instability.png` — S4 per-rep RCA (the flagship case)
Three bars (one per rep) for scenario S4, green when the RCA is correct, red when wrong, each
annotated with the service it blamed (PaymentService ✓ / redis-cart ✗ / redis-cart ✗).
**Why it matters:** it is the qualitative proof of **entity-blindness** and the danger of
trusting a single run. Same prompt, T=0, yet 2 of 3 reps confidently blame the wrong service
(Redis) against the explicit premise that `/cart` works. The mean (0.30) hides this; the
per-rep view exposes it. It is the concrete "in production this restarts Redis while Payment
keeps OOMKilling" example.

### `fig3_blast_f1_valid_subset.png` — blast-F1 with contaminated questions marked
Blast-F1 per question; questions where blast-F1 is not semantically defined (Q3, Q7) are
hatched/grey and excluded. Two reference lines: valid-subset mean (0.630) vs contaminated
all-questions mean (0.395).
**Why it matters:** it is the **fairness/defensibility** figure. It shows visually that the
headline blast-F1 was dragged down by non-blast questions, and that the honest number is ~0.63.
Disclosing this pre-empts the reviewer objection that the baseline was unfairly scored before
the MAS comparison.

---

## 10. Structural-hallucination catalog

The KPI for this stage requires classifying ≥3 distinct hallucination types. The baseline
produced **four** observable error modes, of which the first two are caught by the edge-level
verifier (`detect_hallucination()` vs Memgraph) and the last two only by the independent judge —
the reason both metrics are needed.

| # | Type | Definition | Detector | Instances (rep) |
|---|---|---|---|---|
| **A** | **Fabricated dependency edge** | Asserts a `CALLS`/`depends_on`/`affects` edge that does not exist in the KG | edge-verifier | Q7 r2: `AdService→{CurrencyService, ShippingService, CartService, ProductCatalogService}`; Q7 r3: `AdService→{CurrencyService, ShippingService}`; Q3 r3: `ShippingService→ProductCatalogService`; Q1 r2: `CartService→EmailService` |
| **B** | **Invented entity** | Names a service that does not exist in the cluster | vocabulary check (`unknown_mentions`) | Q7 r2: **`OrderService`** |
| **C** | **Causal misattribution over real edges** | Builds an RCA that blames the wrong component using edges that *do* exist — invisible to the edge-verifier | judge only | S4 r2/r3: blames `redis-cart` for a `PaymentService` OOMKill, citing the real `frontend→cartservice→redis` path |
| **D** | **Over-broad blast radius (false positive)** | Predicts impacted services beyond the ground-truth set | blast-radius P/R | S4 r2/r3: predicts `{CheckoutService, Frontend}` vs expected `{CheckoutService}` |

**Severity ordering for an SRE use case:** C > A ≈ B > D. Type C is the most dangerous because
it is *confident, plausible, and undetectable by structure alone* — it sends the operator to the
wrong service (restart Redis while Payment keeps OOMKilling). Types A and B are caught
automatically against the KG. Type D degrades precision but at least contains the true root.

**Key measurement consequence:** because Type C uses only real edges, the edge-level
`halluc_rate` (7.5% macro / 4.6% micro) **does not count S4's wrong RCAs as hallucinations**.
The gap between the edge-verifier verdict (clean) and the judge verdict (0.0) on S4 is the
quantitative footprint of Type C, and the empirical justification for the dual-metric design.

---

## 11. Reproducibility

The baseline is **frozen and offline-reproducible**. What is versioned, what is regenerable, and
the one honest caveat:

**Versioned (the frozen evidence):**
- `experiments/rag_baseline_results.json` — raw per-rep results (12 questions × 3 reps).
- `experiments/rag_baseline_report.md` and `experiments/figures/*.png` — derived, regenerable.
- `experiments/fault_scenarios/*.json` — the 5 synthetic fault scenarios (corpus + eval input).
- `knowledge_graph/phase{1,2,3}_*.cypher` — the KG itself, as executable statements.

**Regenerable deterministically (so it is gitignored):**
- **Corpus** (`experiments/chroma_db/`, 63 chunks): rebuilt by `agent/rag_corpus_builder.py` from
  fully tracked sources — `protos/*.proto` (submodule), `kubernetes-manifests/*.yaml` (submodule),
  `experiments/fault_scenarios/*.json`, `docs/phase{1,2,3}_*.md`, and hardcoded
  `rag_corpus/static_chunks.py`. Embeddings: **Ollama `nomic-embed-text`** (local, pinned).
- **KG** (in-memory Memgraph): repopulate with `phase1→2→3 --execute` (phase 1 clears first).

**Configuration pins:** system-under-test and judge models in `config/llm.yaml`
(`claude-sonnet-4-6` / `deepseek-chat`); Memgraph 3.10.1 (MAGE); `temperature=0`, `top_k=5`,
`max_tokens=1024`, `reps=3`.

**Caveat — T=0 is not deterministic.** `answer_identical = False`: identical prompt and
`temperature=0` still yield different answers across reps (provider-side nondeterminism), which
is itself a documented finding (§6). Therefore the results JSON is treated as the **frozen
ground truth of this run**, and the report/figures are regenerated *from it* — never by
re-running the evaluation:

```bash
uv run python agent/rag_eval_runner.py --from-json   # report from frozen JSON, no API
uv run python experiments/rag_baseline_figures.py    # figures from frozen JSON, no API
```
