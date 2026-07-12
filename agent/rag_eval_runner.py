"""
Etapa 2.3 — RAG Baseline Evaluation Runner (Objetivo 2)
=======================================================
Runs the centralized RAG baseline against the 12 evaluation queries
(7 KG benchmark questions Q1-Q7 + 5 fault-scenario questions S1-S5), with N
repetitions at T=0, and scores each answer two ways:

  * detect_hallucination()  -> structural hallucinations verified against Memgraph
  * judge_rca()             -> LLM-as-judge vs curated ground truth
  * blast_radius_metrics()  -> deterministic precision/recall/F1 of named services

Outputs a structured JSON + a Markdown report under experiments/.

Prereqs: Memgraph up (infrastructure/memgraph/docker compose up -d) and the
corpus indexed (agent/rag_corpus_builder.py). The model is read from
config/llm.yaml (active: anthropic / claude-sonnet-4-6).

Usage:
    uv run python agent/rag_eval_runner.py                      # full run, 3 reps
    uv run python agent/rag_eval_runner.py --reps 1             # quick pass
    uv run python agent/rag_eval_runner.py --subset scenarios   # only S1-S5
    uv run python agent/rag_eval_runner.py --subset benchmark   # only Q1-Q7
    uv run python agent/rag_eval_runner.py --limit 2 --reps 1   # smoke (2 questions)
    uv run python agent/rag_eval_runner.py --dry-run            # list questions, no API
    uv run python agent/rag_eval_runner.py --no-judge           # skip LLM judge
    uv run python agent/rag_eval_runner.py --queryset v2        # frozen ~56-question set (BEN-005)
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from kg_pipeline.phase4_benchmark_runner import BENCHMARKS
from rag_agent import RagBaselineAgent
from rag_agent.config import DEFAULT_TOP_K, load_llm_config
from rag_agent.evaluation import (
    blast_radius_metrics,
    detect_hallucination,
    judge_rca,
)
from rag_agent.kg_client import KGClient, build_service_vocab, extract_services
from rag_agent.llm import create_llm_from_config
from rag_corpus.scenarios import FAULT_SCENARIOS

# The judge/extractor MUST be a different model from the system under test to
# avoid LLM self-preference bias. Both the RAG baseline (now) and the MAS (Phase 5)
# run on Claude, so the neutral grader defaults to DeepSeek.
DEFAULT_JUDGE_PROVIDER = "deepseek"

REPO_ROOT = Path(__file__).parent.parent
OUT_JSON = REPO_ROOT / "experiments" / "rag_baseline_results.json"
OUT_MD = REPO_ROOT / "experiments" / "rag_baseline_report.md"
EVAL_SET_V2 = REPO_ROOT / "experiments" / "eval_set_v2.json"
EVAL_SET_V2_PERTURBED = REPO_ROOT / "experiments" / "eval_set_v2_perturbed.json"
COLLECTION_PERTURBED = "rag_baseline_perturbed"


# --------------------------------------------------------------------------- #
# Blast-radius applicability
# --------------------------------------------------------------------------- #
# Blast-radius F1 is only semantically defined for questions whose ground truth
# IS a set of impacted services: all fault scenarios, plus the two benchmark
# categories that ask for an impact set ("blast_radius", "failure_domain").
# For enumeration / lookup / depth / set-complement questions, expected_services
# is populated for hallucination bookkeeping but does NOT denote a blast radius,
# so an F1 there is a measurement artifact and must be excluded from the headline
# mean (see docs/experiments/experiment_iteration_1_rag_baseline_analysis.md §5).
BLAST_APPLICABLE_CATEGORIES = {"blast_radius", "failure_domain"}


def is_blast_applicable(kind: str, category: str) -> bool:
    return kind == "scenario" or category in BLAST_APPLICABLE_CATEGORIES


# --------------------------------------------------------------------------- #
# Build the 12-question evaluation set with ground truth
# --------------------------------------------------------------------------- #

def build_eval_items(vocab: dict[str, str]) -> list[dict]:
    items: list[dict] = []

    # 7 KG benchmark questions — ground truth is the curated `esperado` list
    for bq in BENCHMARKS:
        reference = " | ".join(bq["esperado"])
        expected_services = sorted(extract_services(reference, vocab))
        items.append({
            "id": bq["id"],
            "kind": "benchmark",
            "category": bq["categoria"],
            "question": bq["pregunta"],
            "reference": reference,
            "expected_services": expected_services,
            "blast_applicable": is_blast_applicable("benchmark", bq["categoria"]),
        })

    # 5 fault scenarios — primary question + curated RCA / blast radius
    for sc in FAULT_SCENARIOS:
        reference = (
            f"Root cause: {sc['ground_truth_rca']}. "
            f"Blast radius: {', '.join(sc['ground_truth_blast_radius']) or '(none — leaf node)'}."
        )
        items.append({
            "id": sc["scenario_id"],
            "kind": "scenario",
            "category": sc["scenario_name"],
            "question": sc["evaluation_questions"][0],
            "reference": reference,
            "expected_services": sorted(sc["ground_truth_blast_radius"]),
            "blast_applicable": True,
        })

    return items


# --------------------------------------------------------------------------- #
# Per-item evaluation
# --------------------------------------------------------------------------- #

def eval_item(item: dict, agent: RagBaselineAgent, judge_llm, kg: KGClient,
              vocab: dict[str, str], reps: int, k: int, use_judge: bool) -> dict:
    reps_out: list[dict] = []
    for r in range(reps):
        res = agent.diagnose(question=item["question"], scenario_id=item["id"], k=k)
        answer = res.answer

        # Claim extraction + judging run on the NEUTRAL judge model (not agent.llm).
        halluc = detect_hallucination(judge_llm, kg, vocab, answer)
        blast = blast_radius_metrics(halluc["claimed_blast"], item["expected_services"])
        judged = judge_rca(judge_llm, item["question"], answer, item["reference"]) \
            if use_judge else {}

        reps_out.append({
            "rep": r + 1,
            "answer": answer,
            "latency_ms": round(res.latency_ms, 1),
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
            "retrieved": [c.id for c in res.retrieved_chunks],
            "hallucination": halluc,
            "blast_radius": blast,
            "judge": judged,
        })
        print(f"    rep {r+1}/{reps}: "
              f"halluc={halluc['n_hallucinated']}/{halluc['n_claims']} "
              f"F1={blast['f1']:.2f} "
              f"score={judged.get('score', 'NA')}", file=sys.stderr)

    return {**item, "reps": reps_out, "aggregate": _aggregate(reps_out, use_judge)}


def _ungrounded_rate(h: dict) -> float:
    """Tasa de claims sin grounding: (aristas falsas + servicios inexistentes) sobre todos
    los claims resolubles. `hallucination_rate` sola premia inventar servicios enteros —
    esos claims caen en unknown_entity y salen del denominador, asi que un modelo que
    confabula topologia completa puntua 0% (hallazgo del mini-run 24B, 02-jul-26)."""
    scored = h["n_verified"] + h["n_hallucinated"] + h["n_unknown_entity"]
    return (h["n_hallucinated"] + h["n_unknown_entity"]) / scored if scored else 0.0


def _aggregate(reps_out: list[dict], use_judge: bool) -> dict:
    def mean(xs): return round(statistics.mean(xs), 4) if xs else 0.0
    def stdev(xs): return round(statistics.pstdev(xs), 4) if len(xs) > 1 else 0.0

    scores = [r["judge"].get("score", 0.0) for r in reps_out] if use_judge else []
    agg = {
        "halluc_rate_mean": mean([r["hallucination"]["hallucination_rate"] for r in reps_out]),
        "halluc_count_mean": mean([r["hallucination"]["n_hallucinated"] for r in reps_out]),
        "ungrounded_rate_mean": mean([_ungrounded_rate(r["hallucination"]) for r in reps_out]),
        "ungrounded_count_mean": mean([r["hallucination"]["n_hallucinated"]
                                       + r["hallucination"]["n_unknown_entity"]
                                       for r in reps_out]),
        "blast_f1_mean": mean([r["blast_radius"]["f1"] for r in reps_out]),
        "latency_ms_mean": mean([r["latency_ms"] for r in reps_out]),
        "output_tokens_mean": mean([r["output_tokens"] for r in reps_out]),
        "answer_identical": len({r["answer"] for r in reps_out}) == 1,
    }
    if use_judge:
        agg["score_mean"] = mean(scores)
        agg["score_stdev"] = stdev(scores)            # reproducibility signal (T=0 -> ~0)
        agg["root_cause_hit_rate"] = mean(
            [1.0 if r["judge"].get("root_cause_correct") else 0.0 for r in reps_out])
    return agg


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #

def overall_summary(results: list[dict], use_judge: bool) -> dict:
    def m(key_fn, subset=None):
        rows = results if subset is None else subset
        vals = [key_fn(r) for r in rows]
        return round(statistics.mean(vals), 4) if vals else 0.0

    def sd(key_fn, subset=None):  # population stdev ACROSS questions (metric spread)
        rows = results if subset is None else subset
        vals = [key_fn(r) for r in rows]
        return round(statistics.pstdev(vals), 4) if len(vals) > 1 else 0.0

    # Blast-F1 only over the subset where it is semantically defined (S1-S5, Q1, Q4).
    blast_items = [r for r in results
                   if is_blast_applicable(r["kind"], r["category"])]

    # Micro hallucination rate: fabricated edges / asserted edges, pooled across
    # all reps. Less biased than the macro mean-of-means, which over-weights
    # questions with tiny claim counts (e.g. Q7). See iter-1 analysis §1/§3.
    tot_hall = sum(rep["hallucination"]["n_hallucinated"]
                   for r in results for rep in r["reps"])
    tot_claims = sum(rep["hallucination"]["n_claims"]
                     for r in results for rep in r["reps"])

    # Ungrounded (aristas falsas + servicios inexistentes): SIEMPRE desde los verdicts
    # por rep, no desde `aggregate`, para que funcione tambien con items cacheados por
    # checkpoints previos a la metrica y con los JSON congelados.
    tot_ungr = sum(rep["hallucination"]["n_hallucinated"]
                   + rep["hallucination"]["n_unknown_entity"]
                   for r in results for rep in r["reps"])
    tot_scored = sum(rep["hallucination"]["n_verified"]
                     + rep["hallucination"]["n_hallucinated"]
                     + rep["hallucination"]["n_unknown_entity"]
                     for r in results for rep in r["reps"])

    summ = {
        "n_questions": len(results),
        "halluc_rate_mean": m(lambda r: r["aggregate"]["halluc_rate_mean"]),  # macro
        "halluc_rate_micro": round(tot_hall / tot_claims, 4) if tot_claims else 0.0,
        "ungrounded_rate_mean": m(lambda r: statistics.mean(
            [_ungrounded_rate(rep["hallucination"]) for rep in r["reps"]])),
        "ungrounded_rate_micro": round(tot_ungr / tot_scored, 4) if tot_scored else 0.0,
        "blast_f1_mean": m(lambda r: r["aggregate"]["blast_f1_mean"], subset=blast_items),
        "blast_f1_sd": sd(lambda r: r["aggregate"]["blast_f1_mean"], subset=blast_items),
        "blast_f1_mean_all": m(lambda r: r["aggregate"]["blast_f1_mean"]),  # contaminated
        "blast_f1_n": len(blast_items),
        "latency_ms_mean": m(lambda r: r["aggregate"]["latency_ms_mean"]),
        "latency_ms_sd": sd(lambda r: r["aggregate"]["latency_ms_mean"]),
        "output_tokens_mean": m(lambda r: r["aggregate"]["output_tokens_mean"]),
        "output_tokens_sd": sd(lambda r: r["aggregate"]["output_tokens_mean"]),
        "questions_with_hallucination": sum(
            1 for r in results if r["aggregate"]["halluc_count_mean"] > 0),
        "questions_with_ungrounded": sum(
            1 for r in results if any(
                rep["hallucination"]["n_hallucinated"]
                + rep["hallucination"]["n_unknown_entity"] > 0
                for rep in r["reps"])),
    }
    if use_judge:
        summ["score_mean"] = m(lambda r: r["aggregate"]["score_mean"])
        summ["score_sd"] = sd(lambda r: r["aggregate"]["score_mean"])           # across questions
        summ["score_stdev_mean"] = m(lambda r: r["aggregate"].get("score_stdev", 0.0))  # across reps
        summ["root_cause_hit_rate"] = m(lambda r: r["aggregate"]["root_cause_hit_rate"])
    return summ


def write_markdown(meta: dict, results: list[dict], summary: dict, use_judge: bool,
                   out_md: Path = OUT_MD) -> None:
    L = [
        "# RAG Baseline — Evaluation Report (Etapa 2.3, Objetivo 2)",
        "",
        f"> Generado: {meta['timestamp']}  ",
        f"> Sistema evaluado: `{meta['model']}` (provider `{meta['provider']}`) · top-k={meta['k']} · "
        f"reps={meta['reps']} · T=0  ",
        f"> Juez independiente: `{meta.get('judge_model') or '—'}` "
        f"(provider `{meta.get('judge_provider') or '—'}`)  ",
        f"> Corpus: `{meta['corpus_chunks']}` chunks · KG: `{meta['bolt']}`",
        "",
        "## Resumen global",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Preguntas evaluadas | {summary['n_questions']} |",
        f"| Preguntas con ≥1 alucinación | {summary['questions_with_hallucination']}/{summary['n_questions']} |",
        f"| Alucinación estructural — macro (media de tasas por pregunta) | {summary['halluc_rate_mean']:.2%} |",
        f"| Alucinación estructural — micro (aristas falsas / afirmadas) | {summary.get('halluc_rate_micro', 0):.2%} |",
        f"| Blast-radius F1 (subconjunto válido, n={summary.get('blast_f1_n', '?')}) | {summary['blast_f1_mean']:.3f} ± {summary.get('blast_f1_sd', 0):.3f} |",
        f"| Blast-radius F1 (todas las preguntas, contaminado) | {summary.get('blast_f1_mean_all', summary['blast_f1_mean']):.3f} |",
    ]
    if use_judge:
        L += [
            f"| Score juez (media ± σ entre preguntas) | {summary['score_mean']:.3f} ± {summary.get('score_sd', 0):.3f} |",
            f"| Score σ media entre repeticiones (inestabilidad a T=0) | {summary.get('score_stdev_mean', 0):.3f} |",
            f"| Acierto causa raíz | {summary['root_cause_hit_rate']:.2%} |",
        ]
    L += [
        f"| Latencia media (ms) | {summary['latency_ms_mean']:.0f} ± {summary.get('latency_ms_sd', 0):.0f} |",
        f"| Tokens de salida (media) | {summary['output_tokens_mean']:.0f} ± {summary.get('output_tokens_sd', 0):.0f} |",
        "",
        "## Por pregunta",
        "",
        "| ID | Tipo | Halluc | Blast F1 | "
        + ("Score | Score σ | Causa raíz | " if use_judge else "")
        + "Lat (ms) | Tok |",
        "|---|---|---|---|" + ("---|---|---|" if use_judge else "") + "---|---|",
    ]
    for r in results:
        a = r["aggregate"]
        applicable = is_blast_applicable(r["kind"], r["category"])
        f1_str = f"{a['blast_f1_mean']:.2f}" + ("" if applicable else "\\*")
        row = (f"| {r['id']} | {r['kind']} | "
               f"{a['halluc_count_mean']:.1f} | {f1_str} | ")
        if use_judge:
            rc = "✓" if a["root_cause_hit_rate"] >= 0.5 else "✗"
            row += f"{a['score_mean']:.2f} | {a.get('score_stdev', 0.0):.2f} | {rc} | "
        row += f"{a['latency_ms_mean']:.0f} | {a['output_tokens_mean']:.0f} |"
        L.append(row)

    L += [
        "",
        "> \\* Blast-F1 no está semánticamente definido para esta pregunta "
        "(la consulta no pide un conjunto de impacto); se excluye de la media del "
        "subconjunto válido. Macro vs micro de alucinación y este caveat se "
        "explican en `docs/experiments/experiment_iteration_1_rag_baseline_analysis.md` §3/§5.",
    ]

    L += ["", "## Alucinaciones estructurales detectadas", "",
          "_(aristas afirmadas que no existen en el KG, sobre todas las repeticiones)_",
          ""]
    any_h = False
    for r in results:
        for rep in r["reps"]:
            for edge in rep["hallucination"]["claimed_edges"]:
                if edge["verdict"] == "hallucinated":
                    any_h = True
                    L.append(f"- **{r['id']}** (rep {rep['rep']}): afirma "
                             f"`{edge['source']} --{edge['relation']}--> "
                             f"{edge['target']}` → no existe en el KG.")
    if not any_h:
        L.append("_(ninguna detectada)_")

    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"[OK] Markdown -> {out_md}", file=sys.stderr)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main() -> None:
    p = argparse.ArgumentParser(description="RAG Baseline Evaluation Runner — Etapa 2.3")
    p.add_argument("--reps", type=int, default=3, help="Repetitions per question (T=0)")
    p.add_argument("--k", type=int, default=DEFAULT_TOP_K, help="Top-k retrieval")
    p.add_argument("--subset", choices=["all", "benchmark", "scenarios", "controls"], default="all")
    p.add_argument("--queryset", choices=["v1", "v2"], default="v1",
                   help="v1 = original 12-question set (byte-identical, default); "
                        "v2 = frozen ~56-question set from experiments/eval_set_v2.json (BEN-005)")
    p.add_argument("--perturbed", action="store_true",
                   help="BEN-011: run the ~19-item perturbed subset "
                        "(experiments/eval_set_v2_perturbed.json) against the "
                        "'rag_baseline_perturbed' collection instead of --queryset. "
                        "Contamination test (grounding vs memorized topology).")
    p.add_argument("--limit", type=int, default=None, help="Evaluate only first N questions")
    p.add_argument("--no-judge", action="store_true", help="Skip the LLM-as-judge step")
    p.add_argument("--provider", default=None, help="Override the system-under-test provider")
    p.add_argument("--model", default=None, help="Override the system-under-test model")
    p.add_argument("--judge-provider", default=DEFAULT_JUDGE_PROVIDER,
                   help="Neutral grader provider (must differ from the agent's)")
    p.add_argument("--judge-model", default=None, help="Override the judge model")
    p.add_argument("--dry-run", action="store_true", help="List questions and exit")
    p.add_argument("--from-json", action="store_true",
                   help="Recompute the summary and regenerate the Markdown report "
                        "from the frozen results JSON — no API/KG calls, keeps the "
                        "baseline frozen. Use after changing reporting logic.")
    args = p.parse_args()

    # Rutas de salida: un override de provider/model y/o --queryset v2 sufijan
    # los archivos (mismo esquema que mas_eval_runner) para que las corridas
    # del grid multi-modelo y del set v2 NUNCA pisen el baseline v1 congelado.
    # El sufijo usa los valores RESUELTOS de config/llm.yaml, asi --from-json
    # con los mismos flags regenera el mismo archivo que produjo la corrida
    # (no hay llamada a API, solo resolucion).
    out_json, out_md = OUT_JSON, OUT_MD
    suffix_parts = []
    if args.perturbed:
        suffix_parts.append("perturbed")
    elif args.queryset == "v2":
        suffix_parts.append("v2")
    if args.provider or args.model:
        sut_cfg = load_llm_config(provider_override=args.provider,
                                  model_override=args.model, verbose=False)
        suffix_parts.append(re.sub(r"[^A-Za-z0-9._-]+", "-",
                                    f"{sut_cfg['provider']}-{sut_cfg['resolved_model']}"))
    if suffix_parts:
        suffix = "__" + "-".join(suffix_parts)
        out_json = OUT_JSON.with_name(OUT_JSON.stem + suffix + OUT_JSON.suffix)
        out_md = OUT_MD.with_name(OUT_MD.stem + suffix + OUT_MD.suffix)

    # Offline path: re-derive metrics + report from the frozen raw data. This is
    # how the baseline report is corrected without re-running (and perturbing,
    # since T=0 is non-deterministic) the evaluation.
    if args.from_json:
        if not out_json.exists():
            print(f"[FAIL] No existe {out_json.name} — corre primero la evaluacion "
                  f"con los mismos --provider/--model.", file=sys.stderr)
            sys.exit(1)
        data = json.loads(out_json.read_text(encoding="utf-8"))
        meta, results = data["meta"], data["results"]
        use_judge = meta.get("judge", True)
        summary = overall_summary(results, use_judge)
        data["summary"] = summary
        out_json.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                            encoding="utf-8")
        write_markdown(meta, results, summary, use_judge, out_md=out_md)
        print("[OK] Reporte regenerado desde JSON congelado (sin llamadas a API).",
              file=sys.stderr)
        print("\n=== SUMMARY ===", file=sys.stderr)
        for k_, v in summary.items():
            print(f"  {k_:<32} {v}", file=sys.stderr)
        return

    kg = KGClient()
    vocab = build_service_vocab(kg.service_names())

    if args.perturbed:
        if not EVAL_SET_V2_PERTURBED.exists():
            print(f"[FAIL] No existe {EVAL_SET_V2_PERTURBED} — corre primero "
                  f"agent/perturb_world.py", file=sys.stderr)
            sys.exit(1)
        items = json.loads(EVAL_SET_V2_PERTURBED.read_text(encoding="utf-8"))["items"]
    elif args.queryset == "v2":
        if not EVAL_SET_V2.exists():
            print(f"[FAIL] No existe {EVAL_SET_V2} — corre primero "
                  f"agent/benchmark_v2_builder.py", file=sys.stderr)
            sys.exit(1)
        items = json.loads(EVAL_SET_V2.read_text(encoding="utf-8"))["items"]
    else:
        items = build_eval_items(vocab)

    if args.subset == "benchmark":
        items = [i for i in items if i["kind"] == "benchmark"]
    elif args.subset == "scenarios":
        items = [i for i in items if i["kind"] == "scenario"]
    elif args.subset == "controls":
        items = [i for i in items if i["kind"] == "control"]
    if args.limit:
        items = items[: args.limit]

    if args.dry_run:
        print(f"Service vocabulary ({len(kg.service_names())}): {', '.join(kg.service_names())}\n")
        for it in items:
            print(f"[{it['id']}] ({it['kind']}) {it['question']}")
            print(f"      expected_services={it['expected_services']}")
        kg.close()
        return

    use_judge = not args.no_judge
    if args.perturbed:
        collection = COLLECTION_PERTURBED
    elif args.queryset == "v2":
        collection = "rag_baseline_v2"
    else:
        collection = None
    agent = RagBaselineAgent(provider=args.provider, model=args.model, collection=collection)

    # Independent neutral grader (judge + claim extractor). Guard against
    # accidentally using the same model family as the system under test.
    judge_cfg = load_llm_config(provider_override=args.judge_provider,
                                model_override=args.judge_model, verbose=False)
    judge_llm = create_llm_from_config(judge_cfg)
    judge_model = judge_cfg["resolved_model"]
    if judge_cfg["provider"] == agent.provider:
        print(f"[WARN] judge provider == agent provider ({agent.provider}); "
              f"self-preference bias possible.", file=sys.stderr)
    print(f"System-under-test: {agent.provider}/{agent.model}  |  "
          f"Judge: {judge_cfg['provider']}/{judge_model}", file=sys.stderr)

    results = []
    for i, it in enumerate(items, 1):
        print(f"\n[{i}/{len(items)}] {it['id']} — {it['question'][:70]}", file=sys.stderr)
        results.append(eval_item(it, agent, judge_llm, kg, vocab,
                                 args.reps, args.k, use_judge))

    summary = overall_summary(results, use_judge)

    # corpus size (best-effort)
    try:
        corpus_chunks = agent.retriever.collection.count()
    except Exception:
        corpus_chunks = "?"

    meta = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "model": agent.model,
        "provider": agent.provider,
        "k": args.k,
        "reps": args.reps,
        "subset": args.subset,
        "queryset": args.queryset,
        "perturbed": args.perturbed,
        "collection": collection or "rag_baseline",
        "judge": use_judge,
        "judge_model": judge_model if use_judge else None,
        "judge_provider": judge_cfg["provider"] if use_judge else None,
        "corpus_chunks": corpus_chunks,
        "bolt": "bolt://localhost:7687",
    }

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(
        json.dumps({"meta": meta, "summary": summary, "results": results},
                   ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"\n[OK] JSON -> {out_json}", file=sys.stderr)
    write_markdown(meta, results, summary, use_judge, out_md=out_md)

    kg.close()
    print("\n=== SUMMARY ===", file=sys.stderr)
    for k_, v in summary.items():
        print(f"  {k_:<32} {v}", file=sys.stderr)


if __name__ == "__main__":
    main()
