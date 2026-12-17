"""Build the RE3 input tree that RCAEval ``main.py`` and the trace adapter read (RCE-006).

RCAEval 1.12.3 reads RE3 from ``<RCAEval>/data/RE3/RE3-{OB,SS,TT}``. The RE3 archives ship
no ``logts.csv`` / ``tracets_err.csv`` / ``tracets_lat.csv`` (``experiments/v2/data_schema.md``
section 8.2), which the multi-source methods (mmBARO, mmCIRCA) read unconditionally, so on
the raw archive every case of those methods fails with ``FileNotFoundError``. RE3 cases also
carry ``root_cause.txt`` (RE3-SS), which holds the answer and must never be an input.

So instead of linking the extracted archive (as for RE2), this script builds a mirror:

- ``inject_time.txt``, ``simple_metrics.csv`` and ``traces.csv`` (only when it has rows) are
  hard links to the extracted files (copies if the volume refuses links); nothing else from
  the case folder is linked, in particular not ``root_cause.txt`` nor ``logs.csv``;
- ``logts.csv`` (+ ``cluster_info.json``) and ``tracets_err.csv`` / ``tracets_lat.csv`` are
  derived with RCAEval's own converter, ``RCAEval.convert.derive.log_series`` and
  ``trace_series`` (15 s bins, Drain3 with RCAEval's default masks), reading the original
  ``logs.csv`` / ``traces.csv`` in place. ``derive_case`` itself is not called because it
  rewrites ``logs.csv``; the extracted data is never written.

The derived series follow RCAEval 1.12.3's documented generic settings, not the
system-specific ones behind the released RE2 files (see the derive.py docstring), so
multi-source results on RE3 depend on this derivation; that is recorded in the provenance
and in ``experiments/v2/baselines/README.md``.

Runs inside the RCAEval virtualenv with ``drain3`` (RCAEval's ``convert`` extra), from the
RCAEval clone, with ``python -I``. Resumable: a case whose files are all present is skipped;
every file is written atomically. Writes a manifest (sha256 of every mirrored and derived
file, keyed by opaque case id) so the inputs of the RE3 runs can be checked later.

    <RCAEval>/.venv/Scripts/python.exe -I agent_v2/baselines/rcaeval_re3_mirror.py \
        --src <repo>/data/rcaeval/full --dst <RCAEval>/data/RE3 \
        --manifest <repo>/experiments/v2/baselines/re3_inputs_manifest.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_v2.data.rcaeval import discover_cases  # noqa: E402

LINKED = ("inject_time.txt", "simple_metrics.csv")
FORBIDDEN = ("root_cause.txt",)
DERIVED_LOGS = ("logts.csv", "cluster_info.json")
DERIVED_TRACES = ("tracets_err.csv", "tracets_lat.csv")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def has_rows(csv_path: Path) -> bool:
    """True when a CSV has at least one line after its header (RE3-SS ships header-only traces)."""
    with Path(csv_path).open("rb") as fh:
        fh.readline()
        return bool(fh.readline().strip())


def link_or_copy(src: Path, dst: Path) -> str:
    if dst.exists():
        return "exists"
    tmp = dst.with_name(dst.name + ".part")
    tmp.unlink(missing_ok=True)
    try:
        os.link(src, tmp)
        how = "hardlink"
    except OSError:
        shutil.copyfile(src, tmp)
        how = "copy"
    os.replace(tmp, dst)
    return how


def write_csv_atomic(frame, dst: Path) -> None:
    tmp = dst.with_name(dst.name + ".part")
    frame.to_csv(tmp, index=False)
    os.replace(tmp, dst)


def expected_files(src_case: Path) -> list[str]:
    files = list(LINKED) + list(DERIVED_LOGS)
    if (src_case / "traces.csv").is_file() and has_rows(src_case / "traces.csv"):
        files += ["traces.csv", *DERIVED_TRACES]
    return files


def mirror_case(src_case: Path, dst_case: Path, inject_time: int) -> dict[str, str]:
    import pandas as pd
    from RCAEval.convert.derive import log_series, trace_series

    dst_case.mkdir(parents=True, exist_ok=True)
    for name in FORBIDDEN:  # never an input, even if an earlier tool left one here
        (dst_case / name).unlink(missing_ok=True)
    for name in LINKED:
        link_or_copy(src_case / name, dst_case / name)
    traces = src_case / "traces.csv"
    if traces.is_file() and has_rows(traces):
        link_or_copy(traces, dst_case / "traces.csv")
        if not all((dst_case / n).exists() for n in DERIVED_TRACES):
            err, lat = trace_series(pd.read_csv(traces), inject_time)
            write_csv_atomic(err, dst_case / "tracets_err.csv")
            write_csv_atomic(lat, dst_case / "tracets_lat.csv")
    if not all((dst_case / n).exists() for n in DERIVED_LOGS):
        logts, cluster_info, _ = log_series(pd.read_csv(src_case / "logs.csv"))
        write_csv_atomic(logts, dst_case / "logts.csv")
        tmp = dst_case / "cluster_info.json.part"
        tmp.write_text(json.dumps(cluster_info, indent=4), encoding="utf-8")
        os.replace(tmp, dst_case / "cluster_info.json")
    return {n: sha256(dst_case / n) for n in sorted(expected_files(src_case))}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--src", type=Path, required=True, help="folder holding the extracted RE3-XX folders")
    p.add_argument("--dst", type=Path, required=True, help="<RCAEval>/data/RE3")
    p.add_argument("--registry", type=Path,
                   default=Path(__file__).resolve().parents[2] / "experiments/v2/cases.csv")
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--systems", nargs="+", default=["OB", "SS", "TT"])
    args = p.parse_args(argv)

    import csv
    import importlib.metadata as md

    with args.registry.open(newline="", encoding="utf-8") as fh:
        index = {(r["dataset"], r["system"], r["service"], r["fault"], int(r["rep"])): r["case_id"]
                 for r in csv.DictReader(fh)}
    cases = [c for c in discover_cases(args.src) if c.dataset == "RE3" and c.system in args.systems]
    t0 = time.monotonic()
    files: dict[str, dict[str, str]] = {}
    for i, c in enumerate(cases, 1):
        case_id = index[(c.dataset, c.system, c.service, c.fault, c.rep)]
        dst_case = args.dst / f"RE3-{c.system}" / c.path.parent.name / c.path.name
        files[case_id] = mirror_case(c.path, dst_case, int((c.path / "inject_time.txt")
                                                           .read_text(encoding="utf-8").strip()))
        print(f"[{i}/{len(cases)}] {case_id} {len(files[case_id])} files", flush=True)
    try:
        rcaeval_rev = __import__("subprocess").run(
            ["git", "describe", "--tags", "--always"], capture_output=True, text=True,
            check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        rcaeval_rev = "unknown"
    manifest = {
        "provenance": {
            "purpose": "inputs of the RCAEval B1 runs on RE3 (RCE-006)",
            "rcaeval_revision": rcaeval_rev,
            "drain3": md.version("drain3"), "pandas": md.version("pandas"),
            "derivation": "RCAEval.convert.derive.log_series / trace_series, 15 s bins, "
                          "Drain3 default masks (no .ini)",
            "linked": list(LINKED) + ["traces.csv (when it has rows)"],
            "excluded": list(FORBIDDEN) + ["logs.csv", "metrics.csv", "metrics.png",
                                           "metrics_postprocess.log"],
            "command": "python -I agent_v2/baselines/rcaeval_re3_mirror.py --systems "
                       + " ".join(args.systems),
            "run_date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "wall_seconds": round(time.monotonic() - t0, 1),
        },
        "files": dict(sorted(files.items())),
    }
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"{len(files)} cases -> {args.dst}; manifest {args.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
