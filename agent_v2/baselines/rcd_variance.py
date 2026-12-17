"""Run-to-run variance of an unseeded classical method (spec 008 §4 and CE3).

RCD is unseeded (``RCAEval/e2e/rcd.py`` shuffles columns with ``np.random.permutation`` and
``main.py`` passes ``seed=None``), so the spec requires at least three runs with mean and range
reported. Repetition 1 is the main result under ``experiments/v2/baselines/<dataset>/``;
repetitions 2..k live under ``experiments/v2/baselines/rcd_variance/rep<k>/<dataset>/``.

The summary keeps both views of every run: ``overall`` (failed cases dropped) and
``overall_errors_as_miss`` (failed cases count as misses; the primary view since 2026-12-09).
Mean, sample standard deviation and range are over runs. Each input is recorded with its
sha256 so the summary can be traced to the result files.

Usage::

    uv run python -m agent_v2.baselines.rcd_variance --dataset re2-tt
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "experiments/v2/baselines"
METRICS = ("AC@1", "AC@2", "AC@3", "AC@4", "AC@5", "Avg@5")
VIEWS = ("overall", "overall_errors_as_miss")


def run_files(dataset: str, method: str = "rcd") -> list[Path]:
    files = [BASE / dataset / f"{method}.json"]
    files += sorted((BASE / "rcd_variance").glob(f"rep*/{dataset}/{method}.json"),
                    key=lambda p: int(p.parts[-3][3:]))
    return [f for f in files if f.is_file()]


def summarise(files: list[Path]) -> dict:
    runs = []
    for i, f in enumerate(files, start=1):
        d = json.loads(f.read_text(encoding="utf-8"))
        if "overall_errors_as_miss" not in d:
            # Files written before 2026-12-09 lack the errors-as-miss view; with no failed
            # case it equals ``overall``. With failed cases it cannot be rebuilt: refuse.
            if d.get("errors"):
                raise SystemExit(f"{f}: no overall_errors_as_miss view and "
                                 f"{len(d['errors'])} failed cases; re-score it first")
            d["overall_errors_as_miss"] = d["overall"]
        runs.append({"rep": i, "path": f.relative_to(ROOT).as_posix(),
                     "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
                     "run_date_utc": d["provenance"].get("run_date_utc"),
                     "n_errors": len(d.get("errors", [])),
                     "cross_check_ok": bool(d.get("cross_check_vs_rcaeval_output", {}).get("matches")),
                     **{v: {k: d[v][k] for k in ("n", *METRICS)} for v in VIEWS}})
    stats = {}
    for v in VIEWS:
        stats[v] = {}
        for m in METRICS:
            xs = [r[v][m] for r in runs]
            stats[v][m] = {"mean": statistics.mean(xs),
                           "sd": statistics.stdev(xs) if len(xs) > 1 else None,
                           "min": min(xs), "max": max(xs)}
    return {"n_runs": len(runs), "runs": runs, "stats": stats}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dataset", required=True)
    p.add_argument("--method", default="rcd")
    a = p.parse_args(argv)
    files = run_files(a.dataset, a.method)
    if len(files) < 3:
        raise SystemExit(f"{len(files)} runs found for {a.method} on {a.dataset}; spec 008 asks for >= 3")
    out = summarise(files)
    out.update({"method": a.method, "dataset": a.dataset})
    dest = BASE / "rcd_variance" / "summary" / f"{a.dataset}_{a.method}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    s = out["stats"]["overall_errors_as_miss"]
    print(f"{a.method} {a.dataset}: {out['n_runs']} runs; errors-as-miss AC@1 mean "
          f"{s['AC@1']['mean']:.4f} [{s['AC@1']['min']:.4f}, {s['AC@1']['max']:.4f}] -> {dest.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
