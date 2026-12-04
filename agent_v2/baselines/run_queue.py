"""Run the pending RCAEval classical baselines one after another (spec 008 RCE-006).

A job whose result JSON already exists is skipped; an interrupted job resumes where it
stopped (see ``rcaeval_classical.py``). So after a shutdown, a suspend that killed the
process, or a crash, the same command picks up the queue again::

    RCAEVAL_HOME=<clone> uv run python agent_v2/baselines/run_queue.py

Jobs are ordered fastest first, so most results land early; CIRCA on RE2-TT (~36 min per
case) is last. A job that fails is logged and the queue moves on; re-running the queue
retries it. ``--dry-run`` lists what would run.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_v2.baselines import rcaeval_classical  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
RCD_VENV = ".venv-rcd"

# (method, dataset, virtualenv inside the RCAEval clone)
QUEUE = [
    ("baro", "re2-ss", ".venv"),
    ("microrank", "re2-tt", ".venv"),
    ("mmbaro", "re2-tt", ".venv"),
    ("mmbaro", "re2-ss", ".venv"),
    ("circa", "re2-ss", ".venv"),
    ("mmcirca", "re2-ss", ".venv"),
    ("rcd", "re2-ss", RCD_VENV),
    ("mmcirca", "re2-tt", ".venv"),
    ("rcd", "re2-tt", RCD_VENV),
    # ("circa", "re2-tt", ".venv"),  # deferred 2026-12-04: ~55 min/case on this machine,
    # stopped twice by memory pressure; reported with the published figures (see README).
]


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out-dir", type=Path, default=REPO / "experiments/v2/baselines")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    failed = []
    for method, dataset, venv in QUEUE:
        out = args.out_dir / dataset / f"{method}.json"
        if out.exists():
            log(f"skip {method} {dataset}: {out.relative_to(REPO) if out.is_relative_to(REPO) else out} exists")
            continue
        if args.dry_run:
            log(f"would run {method} {dataset} ({venv})")
            continue
        log(f"start {method} {dataset} ({venv})")
        try:
            rc = rcaeval_classical.main(["--method", method, "--dataset", dataset, "--venv", venv,
                                         "--out-dir", str(args.out_dir)])
        except SystemExit as exc:  # the runner reports failures with SystemExit
            rc = exc.code if isinstance(exc.code, int) else 1
            log(f"FAILED {method} {dataset}: {exc.code}")
        if rc:
            failed.append(f"{method} {dataset} (exit {rc})")
        else:
            log(f"done {method} {dataset}")
    log("queue finished" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
