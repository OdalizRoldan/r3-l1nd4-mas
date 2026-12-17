"""Dev measurements of the L0 cache, no LLM (contract §10).

Per case: is the true service among the anomalous candidates (S), |S|, and the rank of the
true service in the A8 pre-ranking. Aggregates: P(true in S), mean |S|, A8 AC@1/3/5. Reads
the labels from ``experiments/v2/cases.csv``; run it on dev to tune, on test only as a
report after the freeze.

  uv run python -m agent_v2.evidence.dev_report --variant main --split dev
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from agent_v2.evidence.cache import CACHE_ROOT, REPO
from agent_v2.scoring.rcaeval_metrics import hits_at, summarize


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="main")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--system", default=None)
    ap.add_argument("--cache-root", type=Path, default=CACHE_ROOT)
    ap.add_argument("--out", type=Path, default=None, help="write the JSON report here")
    a = ap.parse_args(argv)
    rows = list(csv.DictReader(open(REPO / "experiments" / "v2" / "cases.csv", encoding="utf-8")))
    rows = [r for r in rows if r["split"] == a.split and (a.system is None or r["system"] == a.system)]
    per, hits = [], []
    for r in rows:
        p = a.cache_root / a.variant / f"{r['case_id']}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        ranking = [x["service"] for x in d["prerank"]]
        s = d["anomalous_candidates"]
        h = hits_at(ranking, r["service"])
        hits.append(h)
        per.append({"case_id": r["case_id"], "system": r["system"], "fault": r["fault"],
                    "true_in_S": r["service"] in s, "S_size": len(s), "n_candidates": len(d["candidates"]),
                    "rank_true": ranking.index(r["service"]) + 1 if r["service"] in ranking else None,
                    "onset_true": d["entities"].get(r["service"], {}).get("onset")})
    if not per:
        print("no cached cases found", file=sys.stderr)
        return 1
    n = len(per)
    report = {
        "variant": a.variant, "split": a.split, "n_cases": n,
        "p_true_in_S": sum(x["true_in_S"] for x in per) / n,
        "mean_S_size": sum(x["S_size"] for x in per) / n,
        "a8": summarize(hits),
        "by_fault": {},
        "cases": per,
    }
    for f in sorted({x["fault"] for x in per}):
        sub = [x for x in per if x["fault"] == f]
        report["by_fault"][f] = {"n": len(sub), "p_true_in_S": sum(x["true_in_S"] for x in sub) / len(sub),
                                 "mean_rank_true": sum(x["rank_true"] for x in sub) / len(sub)}
    text = json.dumps(report, indent=1)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
