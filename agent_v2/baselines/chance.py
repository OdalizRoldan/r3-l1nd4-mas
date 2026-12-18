"""B0 chance baseline (spec 008 RCE-007): expected AC@k of a uniformly random ranking.

RCAEval 1.12.3 defines chance in ``RCAEval.benchmark.evaluation.Evaluator.chance_accuracy``:
for a case with ``n`` candidates and the answer among them, a uniformly random ranking
puts the answer in the top k with probability ``min(k, n) / n``; a case whose answer is
not a candidate counts 0. ``chance_average(k)`` is the mean of those over AC@1..k, i.e.
Avg@k. ``main.py --report-chance`` counts the candidates per case at service level, as
``len({c.split("_")[0].replace("-db", "") for c in columns})`` over the metric columns
the methods rank.

B0 here uses the same formula at the same service level as the project scorer
(``agent_v2.scoring.rcaeval_metrics.to_service``). The primary candidate set of a case
is every service named in the header of its metrics file (``time`` and the
``_latency-50`` columns that RCAEval drops are ignored). The metrics file is the one
RCAEval 1.12.3 ``metric_files`` picks: ``simple_metrics.csv`` on RE2 and RE3; on RE1,
``simple_data.csv`` where the case has one (RE1-SS, RE1-TT), else ``data.csv`` (RE1-OB).
Two secondary candidate sets are also reported:

- ``rcaeval_window``: what ``main.py --report-chance`` itself would count, i.e. the
  columns left after its preprocessing (inf -> NaN, ffill, fillna(0), ``length``-minute
  window around the injection, drop ``time``, drop columns constant in the window).
- ``trace_services``: the services that the trace methods can rank, from the
  ``serviceName`` column of ``traces.csv`` (systems with traces only; read in chunks).
  A ``traces.csv`` with a header and no rows (RE3-SS) counts as no traces.

The expected hits are exact numbers, not a simulation, so the result is deterministic.
Downloaded data is untrusted: this module only parses CSV text, it executes nothing.

Usage::

    uv run python agent_v2/baselines/chance.py --data-root <folder with RE2-OB, ...> \
        --dataset re2-ob
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Iterable, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_v2.data.registry import read_csv  # noqa: E402
from agent_v2.scoring.rcaeval_metrics import summarize, to_service  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DATASETS = {f"{ds.lower()}-{sys_.lower()}": (ds, sys_)
            for ds in ("RE1", "RE2", "RE3") for sys_ in ("OB", "SS", "TT")}
TIME_COLUMNS = ("time", "time.1", "Time")
MAX_K = 5


def expected_hits(n: int, answer_in: bool, max_k: int = MAX_K) -> list[float]:
    """Expected hit@1..max_k of a uniformly random ranking over ``n`` candidates.

    Same rule as RCAEval ``Evaluator.chance_accuracy``: ``min(k, n) / n`` when the answer
    is a candidate, 0 otherwise (and 0 for an empty candidate set).
    """
    if not n or not answer_in:
        return [0.0] * max_k
    return [min(k, n) / n for k in range(1, max_k + 1)]


def metric_candidates(columns: Iterable[str]) -> list[str]:
    """Services named by metric columns ``<service>_<indicator>``, folded like the scorer."""
    return sorted({to_service(c) for c in columns
                   if c not in TIME_COLUMNS and not c.endswith("_latency-50")})


def metric_file(case_path: Path) -> Path:
    """The metrics file RCAEval 1.12.3 ``metric_files`` would pick for one case.

    ``data.csv`` marks an RE1 case; its ``simple_data.csv`` wins where it exists. Otherwise
    (RE2, RE3) it is ``simple_metrics.csv``.
    """
    case_path = Path(case_path)
    if (case_path / "data.csv").is_file():
        simple = case_path / "simple_data.csv"
        return simple if simple.is_file() else case_path / "data.csv"
    return case_path / "simple_metrics.csv"


def read_header(path: Path) -> list[str]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return next(csv.reader(fh))


def rcaeval_window_candidates(path: Path, inject_time: int, length: int = 20) -> list[str]:
    """Services left after RCAEval ``main.py`` preprocessing, as counted by --report-chance.

    Mirrors main.py 1.12.3 ``process``: drop ``time.1`` and ``_latency-50``, inf -> NaN,
    ffill, fillna(0), ``length * 60 // 2`` rows before and from the injection, then
    ``preprocess`` (drop time, drop columns constant in the window).
    """
    import numpy as np
    import pandas as pd

    data = pd.read_csv(path)
    if "time.1" in data:
        data = data.drop(columns=["time.1"])
    data = data.loc[:, ~data.columns.str.endswith("_latency-50")]
    data = data.replace([np.inf, -np.inf], np.nan).ffill().fillna(0)
    rows = length * 60 // 2
    normal = data[data["time"] < inject_time].tail(rows)
    anomal = data[data["time"] >= inject_time].head(rows)
    data = pd.concat([normal, anomal], ignore_index=True)
    data = data.drop(columns=[c for c in TIME_COLUMNS if c in data])
    data = data.loc[:, (data != data.iloc[0]).any()]
    return metric_candidates(data.columns)


def trace_candidates(path: Path, chunksize: int = 500_000) -> list[str]:
    """Services in the ``serviceName`` column of a traces.csv, read in chunks."""
    import pandas as pd

    seen: set[str] = set()
    for chunk in pd.read_csv(path, usecols=["serviceName"], dtype=str, chunksize=chunksize):
        seen.update(chunk["serviceName"].dropna().unique())
    return sorted({to_service(s) for s in seen})


def case_dir(data_root: Path, row: dict) -> Path:
    """Folder of a registry row. A rep with no ``<service>_<fault>/<rep>`` folder is looked up
    in the batch folders the loader numbers on (``<service>_<fault>_<b>/<n>``, rep = n +
    REPS_PER_BATCH * b; only RE3-TT ``ts-route-service_f3_1`` so far)."""
    from agent_v2.data.rcaeval import REPS_PER_BATCH

    base = Path(data_root) / f"{row['dataset']}-{row['system']}"
    plain = base / f"{row['service']}_{row['fault']}" / str(row["rep"])
    rep = int(row["rep"])
    batch, n = (rep - 1) // REPS_PER_BATCH, (rep - 1) % REPS_PER_BATCH + 1
    batched = base / f"{row['service']}_{row['fault']}_{batch}" / str(n)
    return batched if not plain.is_dir() and batch and batched.is_dir() else plain


def score(per_case: Sequence[dict], hits_key: str = "hits") -> dict:
    overall = summarize(c[hits_key] for c in per_case)
    by_fault = {f: summarize(c[hits_key] for c in per_case if c["fault"] == f)
                for f in sorted({c["fault"] for c in per_case})}
    return {"overall": overall, "by_fault": by_fault}


def build(rows: Sequence[dict], data_root: Path, length: int = 20,
          traces: bool = True, window: bool = True, log=print) -> dict:
    per_case = []
    union: set[str] = set()
    trace_union: set[str] = set()
    for i, row in enumerate(sorted(rows, key=lambda r: r["case_id"]), 1):
        d = case_dir(data_root, row)
        if (d / "inject_time.txt").read_text(encoding="utf-8").strip() != str(row["inject_time"]):
            raise RuntimeError(f"{row['case_id']}: {d} does not hold the registry's inject_time")
        answer = row["service"]
        mfile = metric_file(d)
        cands = metric_candidates(read_header(mfile))
        union.update(cands)
        rec = {"case_id": row["case_id"], "fault": row["fault"], "n_candidates": len(cands),
               "answer_in_candidates": answer in cands,
               "hits": expected_hits(len(cands), answer in cands)}
        if window:
            w = rcaeval_window_candidates(mfile, int(row["inject_time"]), length)
            rec["rcaeval_window"] = {"n_candidates": len(w), "answer_in_candidates": answer in w,
                                     "hits": expected_hits(len(w), answer in w)}
        t = (trace_candidates(d / "traces.csv")
             if traces and (d / "traces.csv").is_file() else [])
        if t:  # a header-only traces.csv (RE3-SS) is no traces
            trace_union.update(t)
            rec["trace_services"] = {"n_candidates": len(t), "answer_in_candidates": answer in t,
                                     "hits": expected_hits(len(t), answer in t)}
        per_case.append(rec)
        log(f"[{i}/{len(rows)}] {row['case_id']} n={len(cands)}", file=sys.stderr)
    main_scores = score(per_case)
    out = {"overall": main_scores["overall"],
           "overall_errors_as_miss": main_scores["overall"],
           "by_fault": main_scores["by_fault"],
           "errors": [], "error_messages": {},
           "candidates": {
               "mean_n": sum(c["n_candidates"] for c in per_case) / len(per_case),
               "min_n": min(c["n_candidates"] for c in per_case),
               "max_n": max(c["n_candidates"] for c in per_case),
               "union": sorted(union),
               "answer_missing": [c["case_id"] for c in per_case if not c["answer_in_candidates"]],
           },
           "secondary": {}}
    for key in ("rcaeval_window", "trace_services"):
        sub = [dict(c[key], fault=c["fault"], case_id=c["case_id"]) for c in per_case if key in c]
        if not sub:
            continue
        if len(sub) != len(per_case):
            raise RuntimeError(f"{key} available for {len(sub)} of {len(per_case)} cases")
        out["secondary"][key] = {
            **score(sub),
            "mean_n": sum(c["n_candidates"] for c in sub) / len(sub),
            "min_n": min(c["n_candidates"] for c in sub),
            "max_n": max(c["n_candidates"] for c in sub),
            "answer_missing": [c["case_id"] for c in sub if not c["answer_in_candidates"]],
            **({"union": sorted(trace_union)} if key == "trace_services" else {}),
        }
    out["per_case"] = per_case
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="B0 chance baseline (spec 008 RCE-007).")
    p.add_argument("--dataset", required=True, choices=sorted(DATASETS))
    p.add_argument("--data-root", type=Path, required=True,
                   help="folder holding the extracted RE?-OB / RE?-SS / RE?-TT directories")
    p.add_argument("--registry", type=Path, default=REPO / "experiments/v2/cases.csv")
    p.add_argument("--out-dir", type=Path, default=REPO / "experiments/v2/baselines")
    p.add_argument("--length", type=int, default=20,
                   help="window in minutes for the rcaeval_window count (same as the B1 runs)")
    p.add_argument("--no-traces", action="store_true", help="skip the trace_services count")
    args = p.parse_args(argv)

    ds, system = DATASETS[args.dataset]
    rows = [r for r in read_csv(args.registry) if (r["dataset"], r["system"]) == (ds, system)]
    if not rows:
        raise SystemExit(f"no cases for {args.dataset} in {args.registry}")
    t0 = time.monotonic()
    scored = build(rows, args.data_root, args.length, traces=not args.no_traces)
    registry = (args.registry.resolve().relative_to(REPO).as_posix()
                if args.registry.resolve().is_relative_to(REPO) else str(args.registry))
    out = {
        "provenance": {
            "method": "b0_chance", "dataset": args.dataset, "length": args.length,
            "definition": "expected AC@k = min(k, N) / N per case (0 if the answer is not a "
                          "candidate), as RCAEval 1.12.3 Evaluator.chance_accuracy; Avg@5 = "
                          "mean of AC@1..5",
            "candidate_source": (
                "services in the simple_metrics.csv header, folded with "
                "rcaeval_metrics.to_service (time and _latency-50 ignored)" if ds != "RE1" else
                "services in the header of the RCAEval metrics file (simple_data.csv where "
                "present, else data.csv), folded with rcaeval_metrics.to_service (time, "
                "time.1 and _latency-50 ignored)"),
            "rcaeval_reference": "RCAEval 1.12.3 RCAEval/benchmark/evaluation.py, "
                                 "main.py --report-chance",
            "command": "python agent_v2/baselines/chance.py --dataset " + args.dataset
                       + " --length " + str(args.length) + (" --no-traces" if args.no_traces else ""),
            "run_date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "wall_seconds": round(time.monotonic() - t0, 1),
            "scorer": "agent_v2/scoring/rcaeval_metrics.py",
            "registry": registry,
        },
        **scored,
    }
    out_path = args.out_dir / args.dataset / "b0_chance.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    o = scored["overall"]
    print(f"b0_chance {args.dataset}: n={o['n']} AC@1={o['AC@1']:.4f} AC@3={o['AC@3']:.4f} "
          f"Avg@5={o['Avg@5']:.4f} mean_N={scored['candidates']['mean_n']:.2f} "
          f"answer_missing={len(scored['candidates']['answer_missing'])} -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
