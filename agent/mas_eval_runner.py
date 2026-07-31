"""
MAS-KG Evaluation Runner (Etapa 1, Objetivo 3 -> habilita Objetivo 4)
=====================================================================
Runs the proposed MAS over the SAME 12 evaluation queries as the baseline and scores each
answer with the SAME neutral grader and detectors (`detect_hallucination`, `judge_rca`,
`blast_radius_metrics`), emitting a JSON with the **identical schema** as
`experiments/rag_baseline_results.json` so the two systems are directly comparable
(fairness — see specs/constitution.md §3).

Reuses the baseline harness: `build_eval_items` (the 12 questions + ground truth),
`_aggregate`, `overall_summary` are imported from `rag_eval_runner`; only the per-item loop
is MAS-specific (it also records n_tool_calls, the counterfactual verdict, and which
specialists were consulted).

Ablations (spec RF8): `--single-agent`, `--no-counterfactual`, `--no-memory`. Each writes a
separate `experiments/mas_results_<tag>.json` (the full MoE writes `mas_results.json`).

Multi-model grid (benchmark v2): `--provider local --model <id>` runs the SAME pipeline
against a model served on the OpenAI-compatible endpoint of config/llm.yaml (`llm.local`).
The output filename gains a `__<provider>-<model>` suffix so frozen artifacts
(`mas_results*.json` from the Sonnet runs) are never overwritten.

Usage:
    uv run python agent/mas_eval_runner.py                        # full MoE, 3 reps
    uv run python agent/mas_eval_runner.py --reps 1 --subset scenarios
    uv run python agent/mas_eval_runner.py --single-agent        # ablation
    uv run python agent/mas_eval_runner.py --no-counterfactual
    uv run python agent/mas_eval_runner.py --limit 1 --reps 1     # smoke
    uv run python agent/mas_eval_runner.py --provider local --model openai/gpt-oss-120b
    uv run python agent/mas_eval_runner.py --queryset v2               # frozen ~56-question set (BEN-005)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

# Reuse the baseline's eval-set construction and aggregation (single source of truth).
from rag_eval_runner import (
    EVAL_SET_V2,
    EVAL_SET_V2_PERTURBED,
    _aggregate,
    build_eval_items,
    overall_summary,
)

from rag_agent.config import load_llm_config
from rag_agent.evaluation import blast_radius_metrics, detect_hallucination, judge_rca
from rag_agent.kg_client import KGClient, build_service_vocab
from rag_agent.llm import create_llm_from_config

import mas.log_tools as log_tools
from mas.agent import MasAgent

DEFAULT_JUDGE_PROVIDER = "deepseek"
REPO_ROOT = Path(__file__).parent.parent
PERTURBED_SCENARIOS_DIR = REPO_ROOT / "experiments" / "fault_scenarios" / "perturbed"


def patch_perturbed_logs() -> None:
    """BEN-011: make get_fault_logs()/get_scenario_logs() return the RENAMED
    observable_logs for S6-S10 during a --perturbed run, without touching
    agent/mas/log_tools.py (frozen L0, RNF2) -- this only swaps the DATA the
    tool's module-level lookup dict reads, from the harness, at runtime."""
    patched = []
    for fname in PERTURBED_SCENARIOS_DIR.glob("s*.json"):
        data = json.loads(fname.read_text(encoding="utf-8"))
        sid = data.get("scenario_id")
        if sid and sid in log_tools._BY_ID:
            log_tools._BY_ID[sid] = data
            patched.append(sid)
    print(f"[perturbed] parcheados get_scenario_logs() para: {sorted(patched)}",
          file=sys.stderr)


def mas_eval_item(item: dict, mas: MasAgent, judge_llm, kg: KGClient,
                  vocab: dict[str, str], reps: int, use_judge: bool) -> dict:
    """Same scoring as the baseline eval_item, but driving the MAS and capturing its
    extra provenance (tool calls, counterfactual verdict, specialists)."""
    # v2 second/third questions are tagged e.g. "S1-Q2"/"S6-Q3" so each question keeps
    # a unique item id; strip that suffix to get the scenario_id get_scenario_logs()
    # actually looks up in ALL_FAULT_SCENARIOS (always the bare "S1".."S10").
    sid = re.sub(r"-Q\d+$", "", item["id"]) if item["kind"] == "scenario" else None
    reps_out: list[dict] = []
    for r in range(reps):
        res = mas.diagnose(item["question"], scenario_id=sid)
        answer = res.answer

        halluc = detect_hallucination(judge_llm, kg, vocab, answer)
        blast = blast_radius_metrics(halluc["claimed_blast"], item["expected_services"])
        judged = judge_rca(judge_llm, item["question"], answer, item["reference"]) \
            if use_judge else {}

        cf = [f for f in res.evidence if f["agent"] == "counterfactual"]
        cf_verdict = cf[-1]["edges_cited"][0]["verdict"] if cf else None
        specialists = sorted({f["agent"] for f in res.evidence}
                             & {"topology", "logs", "persistence"})

        reps_out.append({
            "rep": r + 1,
            "answer": answer,
            "latency_ms": round(res.latency_ms, 1),
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
            "n_tool_calls": res.n_tool_calls,
            "counterfactual": cf_verdict,        # confirmed | rejected | None
            "specialists": specialists,
            "hallucination": halluc,
            "blast_radius": blast,
            "judge": judged,
        })
        print(f"    rep {r+1}/{reps}: "
              f"halluc={halluc['n_hallucinated']}/{halluc['n_claims']} "
              f"F1={blast['f1']:.2f} score={judged.get('score', 'NA')} "
              f"cf={cf_verdict} spec={specialists}", file=sys.stderr)

    return {**item, "reps": reps_out, "aggregate": _aggregate(reps_out, use_judge)}


def config_tag(args) -> str:
    if args.single_agent:
        return "single-agent"
    parts = []
    if args.no_counterfactual:
        parts.append("no-counterfactual")
    if args.no_memory:
        parts.append("no-memory")
    return "+".join(parts) if parts else "full"


def main() -> None:
    p = argparse.ArgumentParser(description="MAS-KG Evaluation Runner (Etapa 1)")
    p.add_argument("--reps", type=int, default=3, help="Repetitions per question (T=0)")
    p.add_argument("--subset", choices=["all", "benchmark", "scenarios", "controls"], default="all")
    p.add_argument("--queryset", choices=["v1", "v2"], default="v1",
                   help="v1 = original 12-question set (byte-identical, default); "
                        "v2 = frozen ~56-question set from experiments/eval_set_v2.json (BEN-005)")
    p.add_argument("--perturbed", action="store_true",
                   help="BEN-011: run the ~19-item perturbed subset "
                        "(experiments/eval_set_v2_perturbed.json) against the LIVE "
                        "perturbed KG (populate it first with "
                        "config/system_profile_perturbed.yaml --execute) and patch "
                        "get_scenario_logs() to return renamed logs. Contamination test.")
    p.add_argument("--limit", type=int, default=None, help="Evaluate only first N questions")
    p.add_argument("--no-judge", action="store_true", help="Skip the LLM-as-judge step")
    p.add_argument("--judge-provider", default=DEFAULT_JUDGE_PROVIDER,
                   help="Neutral grader provider (must differ from the MAS provider)")
    p.add_argument("--judge-model", default=None)
    p.add_argument("--provider", default=None,
                   help="Override system-under-test provider (e.g. 'local' for the "
                        "OpenAI-compatible endpoint of the multi-model grid)")
    p.add_argument("--model", default=None,
                   help="Override system-under-test model id (e.g. openai/gpt-oss-120b)")
    p.add_argument("--single-agent", action="store_true", help="Ablation: no MoE")
    p.add_argument("--no-counterfactual", action="store_true", help="Ablation: no Capa 3")
    p.add_argument("--no-memory", action="store_true", help="Ablation: no Finding store")
    p.add_argument("--out", default=None, help="Override output JSON path")
    p.add_argument("--fresh", action="store_true", help="Ignore any checkpoint; start over")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    kg = KGClient()
    vocab = build_service_vocab(kg.service_names())
    if not kg.service_names():
        print("[FAIL] KG vacío en Memgraph — repobla las fases 1-3 (--execute) antes de evaluar.",
              file=sys.stderr)
        kg.close()
        sys.exit(1)
    if args.perturbed:
        if not EVAL_SET_V2_PERTURBED.exists():
            print(f"[FAIL] No existe {EVAL_SET_V2_PERTURBED} — corre primero "
                  f"agent/perturb_world.py", file=sys.stderr)
            kg.close()
            sys.exit(1)
        items = json.loads(EVAL_SET_V2_PERTURBED.read_text(encoding="utf-8"))["items"]
        patch_perturbed_logs()
    elif args.queryset == "v2":
        if not EVAL_SET_V2.exists():
            print(f"[FAIL] No existe {EVAL_SET_V2} — corre primero "
                  f"agent/benchmark_v2_builder.py", file=sys.stderr)
            kg.close()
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
        for it in items:
            print(f"[{it['id']}] ({it['kind']}) {it['question']}")
        kg.close()
        return

    tag = config_tag(args)
    use_judge = not args.no_judge
    # cfg=None -> MasAgent loads the active provider from config/llm.yaml (Sonnet path,
    # byte-identical to the frozen runs). Overrides only kick in via CLI.
    sut_cfg = None
    if args.provider or args.model:
        sut_cfg = load_llm_config(provider_override=args.provider,
                                  model_override=args.model, verbose=True)
    mas = MasAgent(cfg=sut_cfg, single_agent=args.single_agent,
                   counterfactual=not args.no_counterfactual,
                   memory=not args.no_memory, verbose=True)

    judge_cfg = load_llm_config(provider_override=args.judge_provider,
                                model_override=args.judge_model, verbose=False)
    judge_cfg.setdefault("request_timeout", 60.0)   # same network resilience for the judge
    judge_cfg.setdefault("max_retries", 2)
    judge_llm = create_llm_from_config(judge_cfg)
    judge_model = judge_cfg["resolved_model"]
    if judge_cfg["provider"] == mas.provider:
        print(f"[WARN] judge provider == MAS provider ({mas.provider}); "
              f"self-preference bias possible.", file=sys.stderr)
    print(f"System-under-test: MAS [{tag}] {mas.provider}/{mas.model}"
          f"  |  Judge: {judge_cfg['provider']}/{judge_model}", file=sys.stderr)

    # --- Resumable checkpoint (MAS-043): one JSON line per completed item, so a crash or
    # network death does not lose finished work — re-run the SAME command to resume. ---
    # A model/provider override and/or --queryset v2 get their own suffixed file (and
    # thus their own checkpoint): the frozen Sonnet artifacts mas_results*.json are
    # never touched by grid runs or v2 runs.
    suffix_parts = []
    if args.perturbed:
        suffix_parts.append("perturbed")
    elif args.queryset == "v2":
        suffix_parts.append("v2")
    if args.provider or args.model:
        suffix_parts.append(re.sub(r"[^A-Za-z0-9._-]+", "-",
                                    f"{mas.provider}-{mas.model}"))
    model_suffix = ("__" + "-".join(suffix_parts)) if suffix_parts else ""
    base = "mas_results" if tag == "full" else f"mas_results_{tag}"
    out = Path(args.out) if args.out else (
        REPO_ROOT / "experiments" / f"{base}{model_suffix}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    ckpt = out.with_name(out.stem + ".partial.jsonl")
    if args.fresh and ckpt.exists():
        ckpt.unlink()
    done: dict[str, dict] = {}
    if ckpt.exists():
        for line in ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                done[rec["id"]] = rec
        print(f"[resume] {len(done)} item(s) already in {ckpt.name}; skipping them.",
              file=sys.stderr)

    results: list[dict] = []
    failed: list[str] = []
    with ckpt.open("a", encoding="utf-8") as ck:
        for i, it in enumerate(items, 1):
            if it["id"] in done:
                results.append(done[it["id"]])
                print(f"\n[{i}/{len(items)}] {it['id']} — (cached, skipped)", file=sys.stderr)
                continue
            print(f"\n[{i}/{len(items)}] {it['id']} — {it['question'][:70]}", file=sys.stderr)
            try:
                r = mas_eval_item(it, mas, judge_llm, kg, vocab, args.reps, use_judge)
                results.append(r)
                ck.write(json.dumps(r, ensure_ascii=False) + "\n")
                ck.flush()
            except Exception as e:  # noqa: BLE001 - keep going; a re-run resumes the rest
                failed.append(it["id"])
                print(f"    [FAIL] {it['id']}: {type(e).__name__}: {e} "
                      f"(will retry on resume)", file=sys.stderr)

    summary = overall_summary(results, use_judge) if results else {}
    meta = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "system": "mas-kg",
        "config": tag,
        "single_agent": args.single_agent,
        "counterfactual": not args.no_counterfactual,
        "memory": not args.no_memory,
        "model": mas.model,
        "provider": mas.provider,
        "reps": args.reps,
        "subset": args.subset,
        "queryset": args.queryset,
        "perturbed": args.perturbed,
        "n_completed": len(results),
        "n_total": len(items),
        "failed_ids": failed,
        "judge": use_judge,
        "judge_model": judge_model if use_judge else None,
        "judge_provider": judge_cfg["provider"] if use_judge else None,
        "bolt": "bolt://localhost:7687",
    }
    out.write_text(json.dumps({"meta": meta, "summary": summary, "results": results},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[OK] JSON -> {out}  ({len(results)}/{len(items)} completed)", file=sys.stderr)
    kg.close()
    if failed:
        print(f"[!] {len(failed)} item(s) failed: {failed}. Re-run the SAME command to "
              f"resume just those.", file=sys.stderr)
    print("\n=== SUMMARY ===", file=sys.stderr)
    for k_, v in summary.items():
        print(f"  {k_:<32} {v}", file=sys.stderr)


if __name__ == "__main__":
    main()
