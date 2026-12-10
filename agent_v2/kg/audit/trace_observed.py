"""Recall bound 1 for the TT KG (spec 008 CE12): calls and Mongo clients observed in traces.

For every RE2-TT case, the normal window (``inject_time - 600 s`` to ``inject_time``) of
``traces.csv`` is read and two things are collected:

- service pairs ``a -> b``: a span of ``b`` whose parent span belongs to ``a`` (``a != b``),
  the strict ``G_obs`` rule of the L0 contract (§7);
- Mongo clients: spans whose operation is a Mongo command on ``<db>.<collection>``
  (``find``, ``update``, ``insert``, ``delete``, ``getMore``, ``killCursors``, ...). The
  span names the caller only; the instance follows the ts-X-service -> ts-X-mongo
  convention (``data_schema.md`` §6.3) and is recorded as such, not as observed.

Output: per pair and per Mongo client, the number of cases where it was seen and the
quality flags of those cases. No case key reaches the output; only counts.

  uv run python -m agent_v2.kg.audit.trace_observed --data-root ../../data/rcaeval/full \
      --out experiments/v2/kg_validation/tt_trace_observed.json
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from agent_v2.data.rcaeval import discover_cases, read_inject_time
from agent_v2.data.registry import opaque_id

REPO = Path(__file__).resolve().parents[3]
W_N = 600
MONGO_OP = re.compile(r"^(find|update|insert|delete|getMore|killCursors|aggregate|count|"
                      r"findAndModify|distinct|createIndexes|listIndexes)\s+(\S+)\.(\S+)$")


def observe(path: Path, t0: float) -> tuple[set[tuple[str, str]], dict[str, set[str]]]:
    df = pd.read_csv(path, usecols=["spanID", "parentSpanID", "serviceName", "operationName", "startTime"],
                     dtype={"spanID": str, "parentSpanID": str, "serviceName": str, "operationName": str},
                     keep_default_na=False)
    rel = pd.to_numeric(df["startTime"], errors="coerce") / 1e6 - t0
    svc_of = dict(zip(df["spanID"], df["serviceName"]))  # parents may sit outside the window
    n = df[(rel >= -W_N) & (rel < 0)]
    pairs = set()
    for parent, svc in zip(n["parentSpanID"], n["serviceName"]):
        p = svc_of.get(parent)
        if p and p != svc:
            pairs.add((p, svc))
    mongo: dict[str, set[str]] = defaultdict(set)
    for svc, op in zip(n["serviceName"], n["operationName"]):
        m = MONGO_OP.match(op)
        if m:
            mongo[svc].add(f"{m.group(2)}.{m.group(3)}")
    return pairs, mongo


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", type=Path, required=True)
    ap.add_argument("--dataset", default="RE2")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    flags = {r["case_id"]: r["quality_flag"]
             for r in csv.DictReader(open(REPO / "experiments" / "v2" / "cases.csv", encoding="utf-8"))}
    cases = [c for c in discover_cases(a.data_root) if c.dataset == a.dataset and c.system == "TT"]
    pair_n, pair_flags = Counter(), defaultdict(Counter)
    mongo_n, mongo_coll = Counter(), defaultdict(set)
    per_flag = Counter()
    for i, c in enumerate(cases, 1):
        t = time.time()
        f = flags.get(opaque_id(c), "unknown")
        per_flag[f] += 1
        pairs, mongo = observe(c.path / "traces.csv", read_inject_time(c.path))
        for p in pairs:
            pair_n[p] += 1
            pair_flags[p][f] += 1
        for s, colls in mongo.items():
            mongo_n[s] += 1
            mongo_coll[s] |= colls
        print(f"[obs] {i}/{len(cases)} {len(pairs)} pairs {time.time() - t:.0f}s", file=sys.stderr, flush=True)
    out = {
        "system": "RE2-TT", "dataset": a.dataset, "n_cases": len(cases), "cases_by_quality": dict(per_flag),
        "window": "normal, inject_time - 600 s to inject_time", "rule": "strict G_obs (L0 contract §7)",
        "n_pairs": len(pair_n),
        "pairs": [{"src": s, "dst": d, "n_cases": pair_n[(s, d)], "by_quality": dict(pair_flags[(s, d)])}
                  for s, d in sorted(pair_n)],
        "mongo_clients": [{"service": s, "n_cases": mongo_n[s], "collections": sorted(mongo_coll[s]),
                           "instance_by_convention": s.replace("-service", "-mongo")}
                          for s in sorted(mongo_n)],
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"[obs] {len(pair_n)} pairs, {len(mongo_n)} mongo clients", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
