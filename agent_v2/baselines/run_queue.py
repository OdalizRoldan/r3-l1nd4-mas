"""Run the pending RCAEval classical baselines one after another (spec 008 RCE-006).

A job whose result JSON already exists is skipped; an interrupted job resumes where it
stopped (see ``rcaeval_classical.py``). So after a shutdown, a suspend that killed the
process, or a crash, the same command picks up the queue again::

    RCAEVAL_HOME=<clone> uv run python agent_v2/baselines/run_queue.py

Jobs are ordered fastest first, so most results land early: RE2, then the fast RE3 and
RE1 methods, then RCD and MicroRank on RE3/RE1 (RE3 jobs need the mirror built by
``rcaeval_re3_mirror.py``). CIRCA and mmCIRCA on the Train Ticket systems are deferred
(commented out). A job that fails is logged and
the queue moves on; re-running the queue retries it. ``--dry-run`` lists what would run.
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
    # RE3 and RE1 (added 2026-12-17). RE3 jobs read the mirror built by
    # rcaeval_re3_mirror.py, which must exist first (multi-source series derived with
    # RCAEval's converter, no root_cause.txt). Fast methods first, so that the slow ones
    # (RCD, MicroRank; several hours each on RE3-TT / RE1-TT) can be left to finish later.
    ("baro", "re3-ob", ".venv"),
    ("baro", "re3-ss", ".venv"),
    ("baro", "re3-tt", ".venv"),
    ("mmbaro", "re3-ob", ".venv"),
    ("mmbaro", "re3-ss", ".venv"),
    ("mmbaro", "re3-tt", ".venv"),
    ("circa", "re3-ob", ".venv"),
    ("circa", "re3-ss", ".venv"),
    ("mmcirca", "re3-ob", ".venv"),
    ("mmcirca", "re3-ss", ".venv"),
    ("tracerca", "re3-ob", ".venv"),
    ("tracerca", "re3-tt", ".venv"),
    # RE1: metrics only, so no multi-source or trace methods.
    ("baro", "re1-ob", ".venv"),
    ("baro", "re1-ss", ".venv"),
    ("baro", "re1-tt", ".venv"),
    ("circa", "re1-ob", ".venv"),
    ("circa", "re1-ss", ".venv"),
    # slow jobs
    ("rcd", "re3-ob", RCD_VENV),
    ("rcd", "re3-ss", RCD_VENV),
    ("microrank", "re3-ob", ".venv"),
    ("microrank", "re3-tt", ".venv"),
    ("rcd", "re1-ob", RCD_VENV),
    ("rcd", "re1-ss", RCD_VENV),
    ("rcd", "re3-tt", RCD_VENV),
    ("rcd", "re1-tt", RCD_VENV),
    # deferred 2026-12-17, same reason as CIRCA on RE2-TT (about 55 min per case here):
    # ("circa", "re3-tt", ".venv"),
    # ("mmcirca", "re3-tt", ".venv"),
    # ("circa", "re1-tt", ".venv"),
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
        except Exception as exc:  # noqa: BLE001  one job's crash must not stop the queue
            rc = 1
            log(f"FAILED {method} {dataset}: {type(exc).__name__}: {exc}")
        if rc:
            failed.append(f"{method} {dataset} (exit {rc})")
        else:
            log(f"done {method} {dataset}")
    log("queue finished" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
