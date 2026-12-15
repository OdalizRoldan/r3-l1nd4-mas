"""Development-run report for RCE-011 (dev split only; post-processing, no LLM, no KG).

    uv run python -m agent_v2.tuning_report experiments/v2/runs/tune-1-A1-gptoss [...]

Reads ``cases.jsonl`` of one or more runs made by ``agent_v2.runner`` and prints, per run:
AC@1, AC@3, Avg@5 (primary view: failures are misses), the outcome counts, the mean and max
of each budget counter per case (LLM calls, tool calls, input/output tokens, wall clock)
and the L3 behaviour of the final answers (final ``validation`` value, rank-1 confirmed but
wrong, L3 rounds used). ``--json`` writes the same numbers to a file.

Refuses any run whose cases are not all in the dev split: tuning never looks at test cases
(spec 008 RCE-011).
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from pathlib import Path

from agent_v2.scoring.closed_set import Outcome, score

ROOT = Path(__file__).resolve().parents[1]
CASES_CSV = ROOT / "experiments/v2/cases.csv"
COUNTERS = ("llm_calls", "tool_calls", "input_tokens", "output_tokens", "wall_clock_s")


def _registry(path: Path = CASES_CSV) -> dict[str, dict]:
    import csv
    with path.open(encoding="utf-8", newline="") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


def _final_validation(rec: dict) -> str | None:
    out = rec.get("output")
    return out.get("validation") if isinstance(out, dict) else None


def report(run_dir: Path, registry: dict[str, dict] | None = None) -> dict:
    reg = registry if registry is not None else _registry()
    recs = [json.loads(l) for l in (run_dir / "cases.jsonl").read_text(encoding="utf-8")
            .splitlines() if l.strip()]
    not_dev = [r["case_id"] for r in recs if reg[r["case_id"]]["split"] != "dev"]
    if not_dev:
        raise SystemExit(f"{run_dir}: cases outside the dev split: {not_dev[:3]}")
    answers = {r["case_id"]: reg[r["case_id"]]["service"] for r in recs}
    outs = [Outcome(r["case_id"], r["outcome"], tuple(r["ranking"]), tuple(r["errors"]))
            for r in recs]
    prim = score(outs, answers, "primary")
    counters: dict[str, dict] = {}
    for k in COUNTERS:
        vals = [r["counters"][k] for r in recs if r.get("counters") and k in r["counters"]]
        if vals:
            counters[k] = {"mean": round(st.mean(vals), 1), "median": round(st.median(vals), 1),
                           "max": max(vals)}
    vals = [_final_validation(r) for r in recs]
    conf_wrong = sum(1 for r in recs if _final_validation(r) == "confirmed"
                     and r["ranking"] and r["ranking"][0] != answers[r["case_id"]])
    conf_right = sum(1 for r in recs if _final_validation(r) == "confirmed"
                     and r["ranking"] and r["ranking"][0] == answers[r["case_id"]])
    dlog = [d for r in recs for d in (r.get("counters") or {}).get("delegation_log", [])]
    delegation = None
    if dlog:
        delegation = {
            "per_case_mean": round(len(dlog) / len(recs), 2),
            "by_agent": {a: sum(1 for d in dlog if d["agent"] == a)
                         for a in sorted({d["agent"] for d in dlog})},
            "sub_llm_calls": {"mean": round(st.mean(d["llm_calls"] for d in dlog), 2),
                              "max": max(d["llm_calls"] for d in dlog)},
            "stopped_by_budget": sum(1 for d in dlog if d.get("stopped")),
        }
    budget_hits = sum(1 for r in recs if r.get("counters")
                      and any("budget" in e for e in r.get("errors", [])))
    return {
        "run": run_dir.name, "n": len(recs),
        "AC@1": prim.get("AC@1"), "AC@3": prim.get("AC@3"), "Avg@5": prim.get("Avg@5"),
        "outcomes": prim["outcomes"],
        "counters": counters,
        "validation": {v: vals.count(v) for v in sorted({str(x) for x in vals})
                       } if vals else {},
        "rank1_confirmed_right": conf_right, "rank1_confirmed_wrong": conf_wrong,
        "l3_rounds": {"mean": round(st.mean([r.get("l3_rounds", 0) for r in recs]), 2),
                      "max": max(r.get("l3_rounds", 0) for r in recs)},
        "budget_errors": budget_hits,
        "delegation": delegation,
    }


def _line(r: dict) -> str:
    c = r["counters"]
    f = lambda k: f"{c[k]['mean']:.0f}" if k in c else "-"
    return (f"{r['run']:<28} n={r['n']:>2} AC@1={r['AC@1']:.3f} AC@3={r['AC@3']:.3f} "
            f"Avg@5={r['Avg@5']:.3f} ff={r['outcomes']['format_failure']} "
            f"err={r['outcomes']['error']} abst={r['outcomes']['abstain']} "
            f"in={f('input_tokens')} out={f('output_tokens')} llm={f('llm_calls')} "
            f"tools={f('tool_calls')} wall={f('wall_clock_s')}s "
            f"conf_wrong={r['rank1_confirmed_wrong']}"
            + (f" deleg/case={r['delegation']['per_case_mean']} "
               f"sub_llm={r['delegation']['sub_llm_calls']['mean']}"
               f"(max {r['delegation']['sub_llm_calls']['max']})" if r.get("delegation") else ""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    reps = [report(p) for p in a.runs]
    for r in reps:
        print(_line(r))
    if a.json:
        a.json.write_text(json.dumps(reps, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
