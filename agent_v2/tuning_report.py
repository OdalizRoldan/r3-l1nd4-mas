"""Development-run report for RCE-011 (dev split only; post-processing, no LLM, no KG).

    uv run python -m agent_v2.tuning_report experiments/v2/runs/tune-1-A1-gptoss [...]

Reads ``cases.jsonl`` of one or more runs made by ``agent_v2.runner`` and prints, per run:
AC@1, AC@3, Avg@5 (primary view: failures are misses), the outcome counts, the mean and max
of each budget counter per case (LLM calls, tool calls, input/output tokens, wall clock)
and the L3 behaviour of the final answers (final ``validation`` value, rank-1 confirmed but
wrong, L3 rounds used), the delegations of the hierarchical arms and the tool-call mix of the
top-level agent (knowledge / evidence / verify / delegation / harness tools; from
``tool_calls_by_name`` in ``cases.jsonl``, else from the local transcripts). For every two
runs of the same arm it prints the rank-1 agreement (run-to-run noise). ``--json`` writes
the same numbers to a file.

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


def _tool_kind(name: str) -> str:
    from agent_v2.agents.evidence_tools import EVIDENCE_SPECS
    from agent_v2.knowledge.interface import TOOL_SPECS
    if name == "verify_hypothesis":
        return "verify"
    if name in {s["name"] for s in TOOL_SPECS}:
        return "knowledge"
    if name in {s["name"] for s in EVIDENCE_SPECS}:
        return "evidence"
    if name.startswith("ask_") and name.endswith("_agent"):
        return "delegation"
    return "harness"


def _calls_by_name(run_dir: Path, rec: dict) -> dict[str, int] | None:
    if "tool_calls_by_name" in rec:
        return rec["tool_calls_by_name"]
    path = run_dir / "transcripts" / f"{rec['case_id']}.json"
    if not path.exists():
        return None
    out: dict[str, int] = {}
    for m in json.loads(path.read_text(encoding="utf-8")):
        for tc in m.get("tool_calls") or []:
            out[tc["name"]] = out.get(tc["name"], 0) + 1
    return out


def tool_mix(run_dir: Path, recs: list[dict]) -> dict | None:
    """Mean top-level tool calls per case by kind, the cases that used each kind at least
    once, and the mean per tool name. None when no case has the information."""
    per = [c for c in (_calls_by_name(run_dir, r) for r in recs) if c is not None]
    if not per:
        return None
    kinds = ("knowledge", "evidence", "verify", "delegation", "harness")
    by_kind = [{k: sum(v for n, v in c.items() if _tool_kind(n) == k) for k in kinds}
               for c in per]
    names = sorted({n for c in per for n in c})
    return {"n": len(per),
            "per_case_mean": {k: round(st.mean(b[k] for b in by_kind), 2) for k in kinds},
            "cases_using": {k: sum(1 for b in by_kind if b[k]) for k in kinds},
            "by_name_mean": {n: round(st.mean(c.get(n, 0) for c in per), 2) for n in names}}


def rank1_agreement(a: Path, b: Path) -> dict:
    """Cases with the same rank-1 service (an empty ranking counts as its own answer)."""
    def r1(p: Path) -> dict[str, str | None]:
        recs = [json.loads(l) for l in (p / "cases.jsonl").read_text(encoding="utf-8")
                .splitlines() if l.strip()]
        return {r["case_id"]: (r["ranking"][0] if r["ranking"] else None) for r in recs}
    x, y = r1(a), r1(b)
    common = sorted(set(x) & set(y))
    return {"runs": [a.name, b.name], "n": len(common),
            "same_rank1": sum(1 for c in common if x[c] == y[c])}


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
        meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8")) \
            if (run_dir / "run.json").exists() else {}
        cap = meta.get("budgets", {}).get("max_subagent_llm_calls", 4)
        delegation = {
            "per_case_mean": round(len(dlog) / len(recs), 2),
            "by_agent": {a: sum(1 for d in dlog if d["agent"] == a)
                         for a in sorted({d["agent"] for d in dlog})},
            "sub_llm_calls": {"mean": round(st.mean(d["llm_calls"] for d in dlog), 2),
                              "max": max(d["llm_calls"] for d in dlog)},
            "stopped_by_budget": sum(1 for d in dlog if d.get("stopped")),
            "cases_with_delegation": sum(
                1 for r in recs if (r.get("counters") or {}).get("delegation_log")),
            "sub_llm_cap_reached": sum(1 for d in dlog if d["llm_calls"] >= cap),
        }
    budget_hits = sum(1 for r in recs if r.get("counters")
                      and any("budget" in e for e in r.get("errors", [])))
    return {
        "run": run_dir.name, "n": len(recs),
        "AC@1": prim.get("AC@1"), "AC@3": prim.get("AC@3"), "Avg@5": prim.get("Avg@5"),
        "outcomes": prim["outcomes"],
        "counters": counters,
        "validation": {v: [str(x) for x in vals].count(v)
                       for v in sorted({str(x) for x in vals})} if vals else {},
        "rank1_confirmed_right": conf_right, "rank1_confirmed_wrong": conf_wrong,
        "l3_rounds": {"mean": round(st.mean([r.get("l3_rounds", 0) for r in recs]), 2),
                      "max": max(r.get("l3_rounds", 0) for r in recs)},
        "budget_errors": budget_hits,
        "delegation": delegation,
        "tool_mix": tool_mix(run_dir, recs),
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
        if r.get("tool_mix"):
            print(f"{'':<28} tool mix per case: {r['tool_mix']['per_case_mean']} "
                  f"cases using: {r['tool_mix']['cases_using']}")
    arms: dict[str, list[Path]] = {}
    for p in a.runs:
        meta = json.loads((p / "run.json").read_text(encoding="utf-8")) \
            if (p / "run.json").exists() else {}
        arms.setdefault(meta.get("arm", p.name), []).append(p)
    agreement = [rank1_agreement(x, y) for ps in arms.values()
                 for i, x in enumerate(ps) for y in ps[i + 1:]]
    for g in agreement:
        print(f"rank-1 agreement {g['runs'][0]} vs {g['runs'][1]}: {g['same_rank1']}/{g['n']}")
    if a.json:
        a.json.write_text(json.dumps({"runs": reps, "rank1_agreement": agreement}, indent=1)
                          + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
