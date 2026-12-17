"""RCE-008: L3 and arm A8b on the dev split, no LLM (contract §10, spec 008).

For each ``G_obs`` variant (strict, extended) and each ``tol`` of the grid: the L3 verdict
on the true service (false-rejection rate), how many wrong anomalous candidates L3 rejects
(filter power), and A8 against A8b (A8 pre-ranking without the REJECTED services). Reads
the labels from ``experiments/v2/cases.csv``; tune on dev only, report test after the freeze.

  uv run python -m agent_v2.validation.dev_report --cache-root <root> --split dev \
      --out experiments/v2/l0_dev/l3_a8b.json

``--drop-traces`` (RCE-041) measures the L3 fallback instead: each cache is replaced by its
no-traces view (``agent_v2.evidence.no_traces``) and L3 runs on the system's declared
topology (``consistency.declared_edges_for``), as in arm A9t and on RE2-SS. A8 is then the
pre-ranking without traces. Report only: ``tol`` stays frozen (RCE-008).
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from agent_v2.evidence.cache import CACHE_ROOT, REPO
from agent_v2.scoring.rcaeval_metrics import hits_at, summarize
from agent_v2.evidence.no_traces import drop_traces
from agent_v2.validation.consistency import (REJECTED, a8b_ranking, check_cached,
                                             declared_edges_for)

TOLS = (0, 15, 30, 60)


def evaluate(rows: list[dict], caches: dict[str, dict], g: str, tol: float,
             declared: dict[str, list] | None = None) -> dict:
    """``declared`` (per system) is used only by caches without traces (fallback mode)."""
    verdicts, wrong_rej, wrong_n, a8, a8b, per = Counter(), 0, 0, [], [], []
    for r in rows:
        c, true = caches[r["case_id"]], r["service"]
        decl = (declared or {}).get(r["system"])
        v = check_cached(true, c, tol, g, decl)
        verdicts[v.status] += 1
        for s in c["anomalous_candidates"]:
            if s != true:
                wrong_n += 1
                wrong_rej += check_cached(s, c, tol, g, decl).status == REJECTED
        rank = [x["service"] for x in c["prerank"]]
        rank_b = a8b_ranking(c, tol, g, decl)
        a8.append(hits_at(rank, true))
        a8b.append(hits_at(rank_b, true))
        per.append({"case_id": r["case_id"], "fault": r["fault"], "verdict": v.status,
                    "reason": v.reason, "unexplained": list(v.unexplained),
                    "no_spans": list(v.no_spans), "a8b_len": len(rank_b),
                    "rank_a8": rank.index(true) + 1,
                    "rank_a8b": rank_b.index(true) + 1 if true in rank_b else None})
    n = len(rows)
    by_fault = {}
    for f in sorted({x["fault"] for x in per}):
        sub = [x for x in per if x["fault"] == f]
        by_fault[f] = dict(Counter(x["verdict"] for x in sub))
    return {"g_obs": g, "tol": tol, "n": n,
            "true_verdicts": {k: verdicts.get(k, 0) for k in ("CONFIRMED", "INCONCLUSIVE", "REJECTED")},
            "false_rejection_rate": verdicts.get(REJECTED, 0) / n,
            "wrong_candidates": wrong_n,
            "wrong_rejected_rate": wrong_rej / wrong_n if wrong_n else None,
            "mean_a8b_len": sum(x["a8b_len"] for x in per) / n,
            "a8": summarize(a8), "a8b": summarize(a8b), "by_fault": by_fault, "cases": per}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="main")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--system", default=None)
    ap.add_argument("--cache-root", type=Path, default=CACHE_ROOT)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--drop-traces", action="store_true",
                    help="measure the L3 fallback on the no-traces view (RCE-041)")
    a = ap.parse_args(argv)
    rows = [r for r in csv.DictReader(open(REPO / "experiments" / "v2" / "cases.csv", encoding="utf-8"))
            if r["split"] == a.split and (a.system is None or r["system"] == a.system)]
    caches = {}
    for r in rows:
        p = a.cache_root / a.variant / f"{r['case_id']}.json"
        if p.exists():
            caches[r["case_id"]] = json.loads(p.read_text(encoding="utf-8"))
    rows = [r for r in rows if r["case_id"] in caches]
    if not rows:
        raise SystemExit("no cached cases found")
    params = {c["provenance"]["params_sha256"] for c in caches.values()}
    if a.drop_traces:
        caches = {k: drop_traces(c) for k, c in caches.items()}
        declared = {s: declared_edges_for(s) for s in {r["system"] for r in rows}}
        # g_obs is empty in this view; the column reads "declared" (or "none" without a KG).
        grid = [{**evaluate(rows, caches, "strict", t, declared),
                 "g_obs": "declared" if all(declared.values()) else "none"} for t in TOLS]
    else:
        grid = [evaluate(rows, caches, g, t) for g in ("strict", "extended") for t in TOLS]
    print(f"{'G_obs':9}{'tol':>4}  {'CONF':>4} {'INC':>4} {'REJ':>4}  {'wrongRej':>8}  "
          f"{'|A8b|':>5}  A8 AC@1/3/5      A8b AC@1/3/5")
    for x in grid:
        tv = x["true_verdicts"]
        f = lambda s: "/".join(f"{s[f'AC@{k}']:.2f}" for k in (1, 3, 5))
        print(f"{x['g_obs']:9}{x['tol']:>4}  {tv['CONFIRMED']:>4} {tv['INCONCLUSIVE']:>4} {tv['REJECTED']:>4}"
              f"  {x['wrong_rejected_rate']:>8.2f}  {x['mean_a8b_len']:>5.1f}  {f(x['a8'])}   {f(x['a8b'])}")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({"variant": a.variant, "split": a.split, "params_sha256": sorted(params),
                                     "drop_traces": a.drop_traces, "grid": grid}, indent=1) + "\n",
                         encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
