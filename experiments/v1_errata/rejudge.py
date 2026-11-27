"""Re-judge the v1 items whose reference text changed in the errata.

Only the frozen answers are re-judged: neither the MAS nor the RAG baseline is run
again. Each affected (item, system, repetition) is judged twice with the v1 judge
prompt (`judge_rca`, T=0):

  original   - with the frozen reference. Compared with the frozen verdict, this
               measures judge drift on identical inputs (the `deepseek-chat` alias
               now resolves to a newer model than the one used in v1).
  corrected  - with the corrected reference from eval_set_*_corrected.json.

Root-cause hits are then recomputed with the v1 rule (an item is a hit when at least
half of its repetitions are judged root_cause_correct), replacing only the affected
items, and McNemar is recomputed on the paired items.

Calls are cached in rejudge_cache.jsonl, so the script is resumable and a re-run
makes no API call. Usage:

    uv run python experiments/v1_errata/rejudge.py            # needs DEEPSEEK_API_KEY
    uv run python experiments/v1_errata/rejudge.py --dry-run  # list the calls only
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
EXP = ROOT / "experiments"
sys.path.insert(0, str(ROOT / "agent"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from rag_agent.config import load_llm_config  # noqa: E402
from rag_agent.evaluation import judge_rca  # noqa: E402
from rag_agent.llm import create_llm_from_config  # noqa: E402


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ERR = _load("recompute_errata", HERE / "recompute_errata.py")
BVA = ERR.BVA

SETS = {
    "v2": {"rag": EXP / "rag_baseline_results__v2.json", "mas": EXP / "mas_results__v2.json",
           "corrected": HERE / "eval_set_v2_corrected.json"},
    "pilot": {"rag": EXP / "rag_baseline_results.json", "mas": EXP / "mas_results.json",
              "corrected": HERE / "eval_set_v1_pilot_corrected.json"},
}
CACHE = HERE / "rejudge_cache.jsonl"
OUT = HERE / "rejudge_results.json"


def jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def affected_items() -> dict[str, list[str]]:
    res = jload(HERE / "errata_results.json")["judge_dependent"]
    return {k: sorted(res[k]["affected_items"]) for k in SETS}


def load_cache() -> dict:
    cache = {}
    if CACHE.exists():
        for line in CACHE.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            cache[d["key"]] = d
    return cache


def plan_calls() -> list[dict]:
    calls = []
    for ds, files in SETS.items():
        corrected = {it["id"]: it for it in jload(files["corrected"])["items"]}
        for system in ("rag", "mas"):
            frozen = {r["id"]: r for r in jload(files[system])["results"]}
            for iid in affected_items()[ds]:
                item = frozen[iid]
                for rep in item["reps"]:
                    for variant, ref in (("original", item["reference"]),
                                         ("corrected", corrected[iid]["reference"])):
                        calls.append({
                            "key": f"{ds}|{system}|{iid}|{rep['rep']}|{variant}",
                            "dataset": ds, "system": system, "item": iid, "rep": rep["rep"],
                            "variant": variant, "question": item["question"],
                            "answer": rep["answer"], "reference": ref,
                            "frozen_root_cause_correct": bool(
                                rep["judge"].get("root_cause_correct", False)),
                        })
    return calls


def judge_model_identity(llm) -> str | None:
    try:
        msg = llm.invoke("Reply with the single word: ok")
        return (msg.response_metadata or {}).get("model_name")
    except Exception as exc:  # identity probe is informative only
        return f"[probe failed] {exc}"


def run_calls(calls: list[dict], cache: dict, llm) -> None:
    todo = [c for c in calls if c["key"] not in cache]
    print(f"{len(calls)} calls planned, {len(todo)} not cached", file=sys.stderr)
    with CACHE.open("a", encoding="utf-8") as fh:
        for i, c in enumerate(todo, 1):
            verdict = judge_rca(llm, c["question"], c["answer"], c["reference"])
            row = {"key": c["key"], "verdict": verdict,
                   "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            cache[c["key"]] = row
            print(f"  [{i}/{len(todo)}] {c['key']} rc={verdict['root_cause_correct']}"
                  + ("  JUDGE-ERROR" if verdict["justification"].startswith("[judge error]")
                     else ""), file=sys.stderr)


def analyse(calls: list[dict], cache: dict, meta: dict) -> dict:
    errors = [c["key"] for c in calls
              if cache[c["key"]]["verdict"]["justification"].startswith("[judge error]")]
    orig = [c for c in calls if c["variant"] == "original"]
    agree = sum(cache[c["key"]]["verdict"]["root_cause_correct"] == c["frozen_root_cause_correct"]
                for c in orig)
    flips_orig = [{"key": c["key"], "frozen": c["frozen_root_cause_correct"],
                   "now": cache[c["key"]]["verdict"]["root_cause_correct"]}
                  for c in orig
                  if cache[c["key"]]["verdict"]["root_cause_correct"] != c["frozen_root_cause_correct"]]

    out = {"meta": meta, "judge_errors": errors,
           "drift_control": {"n": len(orig), "agree_with_frozen": agree,
                             "agreement_rate": round(agree / len(orig), 4) if orig else None,
                             "disagreements": flips_orig},
           "datasets": {}}

    for ds, files in SETS.items():
        R = {r["id"]: r for r in jload(files["rag"])["results"]}
        M = {r["id"]: r for r in jload(files["mas"])["results"]}
        common = [i for i in R if i in M]
        hits = {"rag": {i: ERR.hit(R[i]) for i in common}, "mas": {i: ERR.hit(M[i]) for i in common}}
        frozen_hits = {s: dict(h) for s, h in hits.items()}
        per_item = {}
        for iid in affected_items()[ds]:
            per_item[iid] = {}
            for system in ("rag", "mas"):
                for variant in ("original", "corrected"):
                    vs = [cache[c["key"]]["verdict"]["root_cause_correct"] for c in calls
                          if c["dataset"] == ds and c["system"] == system and c["item"] == iid
                          and c["variant"] == variant]
                    rate = sum(vs) / len(vs)
                    per_item[iid][f"{system}_{variant}_rate"] = round(rate, 4)
                    if variant == "corrected":
                        hits[system][iid] = int(rate >= 0.5)
                per_item[iid][f"{system}_frozen_hit"] = frozen_hits[system][iid]
                per_item[iid][f"{system}_corrected_hit"] = hits[system][iid]

        def mcn(rh, mh):
            b = sum(1 for i in common if rh[i] == 1 and mh[i] == 0)
            c = sum(1 for i in common if rh[i] == 0 and mh[i] == 1)
            return {"n": len(common), "rag_hits": sum(rh.values()), "mas_hits": sum(mh.values()),
                    "b": b, "c": c, "mcnemar_p": round(BVA.mcnemar_exact(b, c), 6)}

        out["datasets"][ds] = {"affected_items": per_item,
                               "frozen": mcn(frozen_hits["rag"], frozen_hits["mas"]),
                               "corrected": mcn(hits["rag"], hits["mas"])}
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    calls = plan_calls()
    if args.dry_run:
        for c in calls:
            print(c["key"])
        print(f"{len(calls)} calls", file=sys.stderr)
        return

    cfg = load_llm_config(provider_override="deepseek", verbose=False)
    llm = create_llm_from_config(cfg)
    cache = load_cache()
    meta = {"judge_provider": cfg["provider"], "judge_model_config": cfg["resolved_model"],
            "frozen_judge_model": jload(SETS["v2"]["mas"])["meta"].get("judge_model"),
            "judge_prompt": "agent/rag_agent/evaluation.py::_JUDGE_SYS (unchanged since v1)",
            "temperature": cfg.get("temperature", 0.0),
            "run_date_utc": dt.datetime.now(dt.timezone.utc).date().isoformat(),
            "git_head": ERR.git_head()}
    if any(c["key"] not in cache for c in calls):
        meta["judge_model_reported_by_api"] = judge_model_identity(llm)
        run_calls(calls, cache, llm)
    elif OUT.exists():
        prev = jload(OUT)["meta"]
        meta["judge_model_reported_by_api"] = prev.get("judge_model_reported_by_api")
        meta["run_date_utc"] = prev.get("run_date_utc", meta["run_date_utc"])

    out = analyse(calls, cache, meta)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    dc = out["drift_control"]
    print(f"drift control: {dc['agree_with_frozen']}/{dc['n']} agree "
          f"({dc['agreement_rate']}); judge errors: {len(out['judge_errors'])}")
    for ds, d in out["datasets"].items():
        print(ds, "frozen", d["frozen"], "\n   corrected", d["corrected"])


if __name__ == "__main__":
    main()
