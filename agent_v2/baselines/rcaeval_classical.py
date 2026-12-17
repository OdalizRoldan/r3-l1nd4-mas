"""Run an RCAEval classical baseline and store its results with provenance (spec 008 RCE-006).

RCAEval is third-party code with its own pinned dependencies, so it is not installed in
this project's environment. It lives in a separate clone with its own virtualenv,
pointed to by ``--rcaeval-home`` or ``RCAEVAL_HOME``::

    git clone --depth 1 --branch 1.12.3 https://github.com/phamquiluan/RCAEval.git
    cd RCAEval && uv venv --python 3.13 .venv
    uv pip install --python .venv torch --index-url https://download.pytorch.org/whl/cpu
    uv pip install --python .venv -e ".[default]"
    # RCD only: uv venv --python 3.8 .venv-rcd && uv pip install --python .venv-rcd -r requirements_rcd.lock
    #           && uv pip install --python .venv-rcd --no-deps -e .      (then pass --venv .venv-rcd)
    # data: link data/RE2/RE2-OB to the extracted archive instead of re-downloading;
    #       RE1 goes where RCAEval looks for it (data/online-boutique, data/sock-shop-2,
    #       data/train-ticket -> the extracted RE1-OB / RE1-SS / RE1-TT); RE3 is a mirror
    #       built by rcaeval_re3_mirror.py (adds the multi-source series, leaves out
    #       root_cause.txt), not a link

Then, from this repo::

    uv run python agent_v2/baselines/rcaeval_classical.py --method baro --dataset re2-ob

The script clears RCAEval's ``output/results`` first (RCAEval globs every JSON there, so
results of an earlier method would otherwise be scored again), runs ``main.py``, scores
each case with ``agent_v2.scoring.rcaeval_metrics``, cross-checks the per-fault Avg@5
against what RCAEval printed, maps each case to its opaque id from
``experiments/v2/cases.csv``, and writes ``experiments/v2/baselines/<dataset>/<method>.json``.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_v2.data.registry import read_csv  # noqa: E402
from agent_v2.baselines.rcaeval_trace_adapter import TRACE_METHODS  # noqa: E402
from agent_v2.scoring.rcaeval_metrics import hits_at, service_ranks, summarize  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DATASETS = {f"{ds.lower()}-{sys_.lower()}": (ds, sys_)
            for ds in ("RE1", "RE2", "RE3") for sys_ in ("OB", "SS", "TT")}
# main.py prints its per-fault Avg@5 only for these labels (RE1/RE2 faults); for RE3's
# code-level faults f1-f5 it prints nothing, so the cross-check there recomputes the
# per-fault Avg@5 with RCAEval's own scoring code instead (rcaeval_evaluator_avg5).
NO_CASE_CHECK = {"printed_avg5": {}, "matches": None,
                 "note": "no case completed (every case is in errors), nothing to cross-check"}
PRINTED_FAULTS = frozenset({"cpu", "mem", "disk", "socket", "delay", "loss"})
_EVALUATOR_SNIPPET = """
import glob, json, os, sys
from RCAEval.benchmark.evaluation import Evaluator
from RCAEval.benchmark.scoring import service_ranks
from RCAEval.classes.graph import Node
by_fault = {}
for rp in sorted(glob.glob(os.path.join(sys.argv[1], "*.json"))):
    service, fault = os.path.basename(rp).split("_")[:2]
    with open(rp) as fh:
        data = json.load(fh)
    if "error" in data:
        continue
    ev = by_fault.setdefault(fault, Evaluator(max_k=5))
    ev.add_case(ranks=service_ranks(data["0"]), answer=Node(service, "unknown"))
print(json.dumps({f: round(ev.average_service(5), 2) for f, ev in by_fault.items()}))
"""
_PRINTED = re.compile(r"^Avg@5-(?P<fault>[A-Z]+):\s+(?P<val>[0-9.]+)\s*$")


def rcaeval_python(home: Path, venv: str = ".venv") -> Path:
    for rel in ("Scripts/python.exe", "bin/python"):
        p = home / venv / rel
        if p.exists():
            return p
    raise FileNotFoundError(f"no {venv} python under {home}")


def rcaeval_revision(home: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(home), "describe", "--tags", "--always"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def parse_printed_avg5(stdout: str) -> dict[str, float]:
    out = {}
    for line in stdout.splitlines():
        m = _PRINTED.match(line.strip())
        if m:
            out[m.group("fault").lower()] = float(m.group("val"))
    return out


def rcaeval_evaluator_avg5(home: Path, result_dir: Path, venv: str = ".venv") -> dict[str, float]:
    """Per-fault service-level Avg@5 (two decimals, as main.py prints it) computed by RCAEval's
    own ``service_ranks`` and ``Evaluator`` over ``result_dir``, in the RCAEval virtualenv.

    Used where main.py prints no per-fault figure (RE3, and the trace adapter outside RE2),
    so the project scorer is still checked against RCAEval's code on every run.
    """
    proc = subprocess.run([str(rcaeval_python(home, venv)), "-c", _EVALUATOR_SNIPPET,
                           str(result_dir)], cwd=home, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("RCAEval evaluator check failed: " + proc.stderr[-2000:])
    return json.loads(proc.stdout.strip().splitlines()[-1])


def parse_result_name(name: str) -> tuple[str, str, int]:
    """``checkoutservice_cpu_1.json`` -> (service, fault, rep); service may contain '-'.

    RCAEval names the second-batch cases of RE3-TT ``ts-route-service_f3_1-2.json``
    (batch 1, folder 2); they map to the loader's rep numbering (``REPS_PER_BATCH``).
    """
    from agent_v2.data.rcaeval import REPS_PER_BATCH
    stem = name[:-5] if name.endswith(".json") else name
    service, fault, rep = stem.rsplit("_", 2)
    if "-" in rep:
        batch, n = rep.split("-", 1)
        return service, fault, int(n) + REPS_PER_BATCH * int(batch)
    return service, fault, int(rep)


def score_results(result_dir: Path, dataset: str, system: str, registry: list[dict]) -> dict:
    index = {(r["dataset"], r["system"], r["service"], r["fault"], int(r["rep"])): r["case_id"]
             for r in registry}
    per_case, errors, error_messages = [], [], {}
    for f in sorted(result_dir.glob("*.json")):
        service, fault, rep = parse_result_name(f.name)
        data = json.loads(f.read_text(encoding="utf-8"))
        case_id = index.get((dataset, system, service, fault, rep))
        if case_id is None:
            raise KeyError(f"{f.name} has no entry in the case registry")
        if "error" in data:
            errors.append(case_id)
            error_messages[case_id] = str(data["error"])[:300]
            continue
        s_ranks = service_ranks(data["0"])
        per_case.append({"case_id": case_id, "fault": fault, "top_candidates": data["0"][:10],
                         "service_ranking": s_ranks[:5], "hits": hits_at(s_ranks, service)})
    if not per_case and not errors:
        raise RuntimeError(f"no results in {result_dir}")
    # Every case failed (TraceRCA on RE3-TT): "overall" has no case to average over, so it is
    # None; the errors-as-miss view is still defined (all misses).
    overall = summarize(c["hits"] for c in per_case) if per_case else None
    by_fault = {fault: summarize(c["hits"] for c in per_case if c["fault"] == fault)
                for fault in sorted({c["fault"] for c in per_case})}
    # "overall" follows RCAEval (failed cases are dropped from the denominator); the paired
    # comparison with the v2 arms needs every case, so a failed case also counts as a miss here.
    overall_all = summarize([c["hits"] for c in per_case] + [[0] * 5 for _ in errors])
    return {"overall": overall, "overall_errors_as_miss": overall_all, "by_fault": by_fault,
            "errors": errors, "error_messages": error_messages, "per_case": per_case}


def check_complete(scored: dict, registry: list[dict], dataset: str, system: str) -> None:
    """Refuse to write a result that does not cover every registry case of the dataset
    (e.g. an input tree still being built): scored plus failed cases must equal the registry."""
    expected = {r["case_id"] for r in registry if (r["dataset"], r["system"]) == (dataset, system)}
    got = {c["case_id"] for c in scored["per_case"]} | set(scored["errors"])
    if got != expected:
        raise SystemExit(f"{dataset}-{system}: results cover {len(got & expected)} of "
                         f"{len(expected)} registry cases; the input tree is incomplete. The "
                         "result files are kept: complete the inputs and re-run to resume")


def cross_check(by_fault: dict, printed: dict[str, float]) -> dict:
    mism = {f: {"ours": round(v["Avg@5"], 2), "rcaeval": printed.get(f)}
            for f, v in by_fault.items() if printed.get(f) != round(v["Avg@5"], 2)}
    return {"printed_avg5": printed, "matches": not mism and bool(printed), "mismatches": mism}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--method", required=True, help="RCAEval method key, e.g. baro, circa, rcd")
    p.add_argument("--dataset", required=True, choices=sorted(DATASETS))
    p.add_argument("--length", type=int, default=20, help="RCAEval --length (minutes of window)")
    p.add_argument("--rcaeval-home", type=Path, default=os.environ.get("RCAEVAL_HOME"))
    p.add_argument("--venv", default=".venv",
                   help="virtualenv inside the RCAEval clone; RCD needs a Python 3.8 one (.venv-rcd)")
    p.add_argument("--registry", type=Path, default=REPO / "experiments/v2/cases.csv")
    p.add_argument("--out-dir", type=Path, default=REPO / "experiments/v2/baselines")
    p.add_argument("--fresh", action="store_true",
                   help="discard the partial results of an interrupted run instead of resuming it")
    p.add_argument("--case-timeout-min", type=float, default=60,
                   help="record a case that runs longer than this as an error and move on (0: no limit)")
    p.add_argument("--break-lock", action="store_true",
                   help="remove a lock left by a run that was killed (check no run is alive first)")
    args = p.parse_args(argv)
    if not args.rcaeval_home:
        p.error("set --rcaeval-home or RCAEVAL_HOME")
    home = Path(args.rcaeval_home).resolve()
    dataset, system = DATASETS[args.dataset]

    if args.method in TRACE_METHODS:
        return _run_trace(args, home, dataset, system)

    result_dir = home / "output" / "results"
    result_dir.mkdir(parents=True, exist_ok=True)
    # RCAEval writes every method's results to the same folder, so two runs at once would
    # score each other's files. Refuse to start if another run holds the lock.
    lock = home / "output" / ".r3l1nd4.lock"
    if args.break_lock:
        lock.unlink(missing_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit(f"another RCAEval run holds {lock} ({lock.read_text()!r}); wait for it, "
                         "or pass --break-lock if that run is no longer alive")
    os.write(fd, f"{os.getpid()} {args.method} {args.dataset}".encode())
    os.close(fd)
    try:
        return _run_locked(args, home, dataset, system, result_dir)
    finally:
        lock.unlink(missing_ok=True)


def run_key(args) -> dict:
    """What a partial result folder must have been produced by to be resumed."""
    return {"method": args.method, "dataset": args.dataset, "length": args.length,
            "venv": args.venv}


def prepare_run_dir(run_dir: Path, marker: Path, key: dict, fresh: bool) -> dict:
    """Resume or reset a partial run; returns the marker state (key + accumulated wall time).

    - no marker: start fresh (results left by a finished run are deleted);
    - marker for the same key: resume, keep the results already there;
    - marker for another key: refuse, unless ``fresh``, so two methods never get mixed.
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    state = json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else None
    if state is not None and state.get("key") != key and not fresh:
        raise SystemExit(f"{run_dir} holds a partial run of {state.get('key')}; finish it "
                         "(re-run that command) or pass --fresh to discard it")
    if state is None or fresh or state.get("key") != key:
        for stale in run_dir.glob("*.json"):
            stale.unlink()
        state = {"key": key, "wall_seconds": 0.0, "segments": 0}
    state["segments"] += 1
    marker.write_text(json.dumps(state), encoding="utf-8")
    return state


def _run_segment(cmd: list[str], cwd: Path, marker: Path, state: dict,
                 env: dict | None = None) -> subprocess.CompletedProcess:
    """Run one (possibly resumed) segment, adding its wall time to the marker even if it dies."""
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env)
    finally:
        state["wall_seconds"] += time.perf_counter() - t0
        marker.write_text(json.dumps(state), encoding="utf-8")
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout[-2000:] + proc.stderr[-4000:])
        raise SystemExit(f"{Path(cmd[1]).name} exited with {proc.returncode}; the cases done so "
                         "far are kept, re-run the same command to resume")
    return proc


def _run_locked(args, home: Path, dataset: str, system: str, result_dir: Path) -> int:
    marker = home / "output" / ".r3l1nd4_run.json"
    state = prepare_run_dir(result_dir, marker, run_key(args), args.fresh)
    wrapper = Path(__file__).with_name("rcaeval_main_resume.py")
    cmd = [str(rcaeval_python(home, args.venv)), str(wrapper), "--method", args.method,
           "--dataset", args.dataset, "--length", str(args.length)]
    env = {**os.environ, "R3L1NDA_CASE_TIMEOUT_MIN": str(args.case_timeout_min)}
    proc = _run_segment(cmd, home, marker, state, env)

    registry = read_csv(args.registry)
    scored = score_results(result_dir, dataset, system, registry)
    check_complete(scored, registry, dataset, system)
    if not scored["per_case"]:
        check = NO_CASE_CHECK
    elif set(scored["by_fault"]) <= PRINTED_FAULTS:
        check = cross_check(scored["by_fault"], parse_printed_avg5(proc.stdout))
    else:  # RE3: main.py prints no per-fault line for f1-f5
        check = {**cross_check(scored["by_fault"], rcaeval_evaluator_avg5(home, result_dir)),
                 "source": "RCAEval 1.12.3 service_ranks + Evaluator.average_service(5) over "
                           "the same result files (main.py prints no per-fault Avg@5 for "
                           "these fault labels)"}
    rc = _write(args, home, "python main.py " + " ".join(cmd[2:]), state, scored, check)
    marker.unlink(missing_ok=True)  # finished: the next run starts fresh
    return rc


def _run_trace(args, home: Path, dataset: str, system: str) -> int:
    """Trace methods go through rcaeval_trace_adapter.py (see its docstring). Each method and
    dataset has its own folder under output/trace_runs, not RCAEval's output/results, so they
    need no lock; the folder survives an interruption and is removed once scored."""
    adapter = Path(__file__).with_name("rcaeval_trace_adapter.py")
    run_dir = home / "output" / "trace_runs" / f"{args.dataset}_{args.method}"
    marker = run_dir.with_name(run_dir.name + ".run")  # outside run_dir: it holds only cases
    state = prepare_run_dir(run_dir, marker, run_key(args), args.fresh)
    cmd = [str(rcaeval_python(home, args.venv)), str(adapter), "--method", args.method,
           "--data-root", str(home / "data" / dataset), "--dataset-dir",
           f"{dataset}-{system}", "--out", str(run_dir)]
    _run_segment(cmd, home, marker, state)
    registry = read_csv(args.registry)
    scored = score_results(run_dir, dataset, system, registry)
    check_complete(scored, registry, dataset, system)
    if not scored["per_case"]:
        check = NO_CASE_CHECK
    elif dataset == "RE2":
        check = {"printed_avg5": {}, "matches": None,
                 "note": "RCAEval main.py cannot run trace methods on RE2; scored by the project "
                         "scorer only (validated against main.py on the metric methods)"}
    else:
        check = {**cross_check(scored["by_fault"], rcaeval_evaluator_avg5(home, run_dir)),
                 "source": "RCAEval 1.12.3 service_ranks + Evaluator.average_service(5) over "
                           "the adapter's result files (main.py cannot run trace methods on "
                           f"{dataset})"}
    rc = _write(args, home, "python agent_v2/baselines/rcaeval_trace_adapter.py "
                + " ".join(cmd[2:4]), state, scored, check)
    shutil.rmtree(run_dir)
    marker.unlink(missing_ok=True)
    return rc


def _write(args, home: Path, command: str, state: dict, scored: dict, check: dict) -> int:
    out = {
        "provenance": {
            "method": args.method, "dataset": args.dataset, "length": args.length,
            "rcaeval_revision": rcaeval_revision(home), "rcaeval_venv": args.venv,
            "command": command,
            "run_date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "wall_seconds": round(state["wall_seconds"], 1),
            "segments": state["segments"],  # >1 when the run was interrupted and resumed
            "case_timeout_min": getattr(args, "case_timeout_min", None),
            "scorer": "agent_v2/scoring/rcaeval_metrics.py",
            "registry": args.registry.relative_to(REPO).as_posix() if args.registry.is_relative_to(REPO)
                        else str(args.registry),
        },
        "cross_check_vs_rcaeval_output": check,
        **scored,
    }
    out_path = args.out_dir / args.dataset / f"{args.method}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    o = scored["overall"] or scored["overall_errors_as_miss"]
    status = {True: "OK", None: "n/a"}.get(check["matches"], check.get("mismatches"))
    print(f"{args.method} {args.dataset}: n={o['n'] if scored['overall'] else 0} "
          f"AC@1={o['AC@1']:.4f} AC@3={o['AC@3']:.4f} "
          f"Avg@5={o['Avg@5']:.4f} errors={len(scored['errors'])} cross-check={status} -> {out_path}")
    return 2 if check["matches"] is False else 0

if __name__ == "__main__":
    raise SystemExit(main())
