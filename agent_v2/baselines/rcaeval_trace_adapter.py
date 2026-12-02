"""Run RCAEval's trace-based methods (TraceRCA, MicroRank) on RE2 traces.

RCAEval 1.12.3 ``main.py`` hands every method the per-case metrics frame
(``simple_metrics.csv``), so its trace methods fail on RE2 with ``KeyError: 'methodName'``:
they expect a span frame. This adapter calls the same RCAEval functions
(``RCAEval.e2e.tracerca`` / ``microrank``) with what they expect:

- ``data``: the case's ``traces.csv`` as a DataFrame (columns serviceName, methodName,
  operationName, startTime, duration, traceID, ...);
- ``inject_time``: in microseconds, the unit of ``startTime``/``duration`` (the
  seconds-to-microseconds conversion inside these functions is commented out upstream,
  so the caller must do it).

It runs inside the RCAEval virtualenv (it imports RCAEval) and writes one RCAEval-style
result file per case (``{"0": ranks}`` or ``{"error": ...}``) into ``--out``, skipping cases
whose file is already there, so an interrupted run resumes where it stopped. Scoring is done
afterwards by ``rcaeval_classical.py`` with the project scorer, so trace and metric
baselines are scored by identical code. Normally invoked by
``rcaeval_classical.py --method tracerca|microrank``, not by hand.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_v2.data.rcaeval import discover_cases, read_inject_time  # noqa: E402

TRACE_METHODS = ("tracerca", "microrank")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--method", required=True, choices=TRACE_METHODS)
    p.add_argument("--data-root", type=Path, required=True,
                   help="folder holding the RE?-XX directories (e.g. <RCAEval>/data/RE2)")
    p.add_argument("--dataset-dir", required=True, help="e.g. RE2-OB")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)

    import pandas as pd  # RCAEval venv
    from RCAEval import e2e
    func = getattr(e2e, args.method)

    args.out.mkdir(parents=True, exist_ok=True)
    cases = [c for c in discover_cases(args.data_root)
             if f"{c.dataset}-{c.system}" == args.dataset_dir]
    n_err = n_done = 0
    for i, case in enumerate(cases, 1):
        name = f"{case.service}_{case.fault}_{case.rep}.json"
        if (args.out / name).exists():  # done in an earlier, interrupted segment
            n_done += 1
            continue
        try:
            spans = pd.read_csv(case.path / "traces.csv")
            out = func(spans, inject_time=read_inject_time(case.path) * 1_000_000,
                       dataset=args.dataset_dir.lower())
            result = {"0": list(out["ranks"])}
        except Exception as exc:  # recorded per case, as RCAEval's main.py does
            n_err += 1
            result = {"error": f"{type(exc).__name__}: {exc}",
                      "trace": traceback.format_exc(limit=3)}
        tmp = args.out / (name + ".part")  # atomic: a kill mid-write leaves no half file
        tmp.write_text(json.dumps(result), encoding="utf-8")
        os.replace(tmp, args.out / name)
        print(f"[{i}/{len(cases)}] {name}{'  ERROR' if 'error' in result else ''}", flush=True)
    print(f"{len(cases)} cases ({n_done} already done), {n_err} new errors -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
