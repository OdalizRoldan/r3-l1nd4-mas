"""Run RCAEval ``main.py`` on the cases that have no result file yet (resumable runs, RCE-006).

Executed by ``rcaeval_classical.py`` with the RCAEval virtualenv and the RCAEval clone as the
working directory; every argument is passed to ``main.py`` unchanged. RCAEval itself is not
modified: ``main.py`` takes the case list from ``RCAEval.benchmark.datasets.metric_files``, so
this wrapper replaces that function with one that drops the cases whose
``output/results/<service>_<fault>_<rep>.json`` already exists, then runs ``main.py`` as a
script. The final evaluation printed by ``main.py`` still globs every result file, so the
per-fault Avg@5 it prints covers all cases, earlier segments included, and the cross-check
in ``rcaeval_classical.py`` keeps its meaning.

Per-case failures. RCAEval 1.12.3 ``main.py`` re-raises any exception of a method
(``raise e`` sits before its own code that records ``{"error": ...}``), so one failing case
aborts the whole run; mmBARO on RE2-TT does this (RobustScaler on an empty log window). This
wrapper records such a case the way that unreachable code meant to, ``{"error": msg}`` (under
the regular result name, so the case counts as done), and runs ``main.py`` again on the cases
left. RCAEval's evaluation skips files holding ``"error"``, exactly like this project's scorer
does for ``overall``; ``overall_errors_as_miss`` counts them as misses. If the failing case
was the last one, ``main.py`` is run once more on the last successful case (deterministic
methods reproduce it; the file is overwritten) so that its final evaluation is still printed.

Per-case time limit. A case can also hang: mmCIRCA on RE2-TT ran one case for over ten hours
without finishing, growing in memory until the machine ran short. The wrapper therefore runs
in two processes. The supervisor (no ``R3L1NDA_CHILD`` in the environment) starts a child
that does the work above and announces, in ``output/.r3l1nd4_case.json``, which case it is on
and since when. When a case exceeds ``R3L1NDA_CASE_TIMEOUT_MIN`` minutes (default 60; 0
disables it), the supervisor kills the child, records the case as
``{"error": "Timeout: ...", "timeout_minutes": N}`` and starts a new child on the cases left.
The case is then handled like any other failed case.

Must stay Python 3.8 compatible: RCD runs in a 3.8 virtualenv.
"""
import json
import os
import runpy
import subprocess
import sys
import time
import traceback

RESULT_DIR = os.path.join("output", "results")
CASE_FILE = os.path.join("output", ".r3l1nd4_case.json")
CHILD_ENV, RERUN_ENV, TIMEOUT_ENV = "R3L1NDA_CHILD", "R3L1NDA_RERUN", "R3L1NDA_CASE_TIMEOUT_MIN"
POLL_SECONDS = 15


def result_file(datasets, path):
    service, fault, rep = datasets.case_labels(path)
    return os.path.join(RESULT_DIR, "{}_{}_{}.json".format(service, fault, rep))


def write_json(path, obj):
    tmp = path + ".part"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def last_ok(datasets, paths):
    done_ok = [p for p in sorted(paths) if os.path.exists(result_file(datasets, p))
               and "error" not in (read_json(result_file(datasets, p)) or {"error": 1})]
    return done_ok[-1] if done_ok else None


def restore_backup(state):
    """Put back the result file a re-run overwrote (see ``remaining``)."""
    backup = state.pop("backup", None)
    if backup is not None:
        with open(backup[0], "wb") as fh:
            fh.write(backup[1])


def child():
    import RCAEval.benchmark.datasets as datasets
    import tqdm as tqdm_module

    original = datasets.metric_files
    state = {"todo": [], "paths": [], "rerun": os.environ.get(RERUN_ENV) or None}

    def remaining(dataset_dir):
        paths = original(dataset_dir)
        if state["rerun"] is not None:
            todo = [state["rerun"]]
            # The re-run only makes main.py print its evaluation; keep the finished result
            # as it was (an unseeded method would otherwise overwrite it with another run).
            rf = result_file(datasets, state["rerun"])
            if os.path.exists(rf) and state.get("backup") is None:
                with open(rf, "rb") as fh:
                    state["backup"] = (rf, fh.read())
        else:
            todo = [p for p in paths if not os.path.exists(result_file(datasets, p))]
        sys.stderr.write("[resume] {} of {} cases already done, {} to run\n".format(
            len(paths) - len(todo), len(paths), len(todo)))
        sys.stderr.flush()
        state["todo"], state["paths"] = todo, paths
        return todo

    # main.py iterates ``for data_path in tqdm(sorted(data_paths, ...))``: wrap tqdm so each
    # case announces itself to the supervisor before it starts.
    original_tqdm = tqdm_module.tqdm

    class AnnouncingTqdm(original_tqdm):
        def __iter__(self):
            for item in original_tqdm.__iter__(self):
                if isinstance(item, str) and item in state["todo"]:
                    write_json(CASE_FILE, {"path": item, "result": result_file(datasets, item),
                                           "paths": state["paths"], "start": time.time()})
                yield item

    tqdm_module.tqdm = AnnouncingTqdm
    datasets.metric_files = remaining
    argv = ["main.py"] + sys.argv[1:]
    while True:
        sys.argv = list(argv)
        try:
            runpy.run_path("main.py", run_name="__main__")
            restore_backup(state)
            return 0
        except Exception as exc:  # one case failed inside main.py's loop
            restore_backup(state)
            pending = [p for p in sorted(state["todo"]) if not os.path.exists(result_file(datasets, p))]
            if not pending:  # failure outside the per-case loop: not ours to absorb
                raise
            rp = result_file(datasets, pending[0])
            write_json(rp, {"error": "{}: {}".format(type(exc).__name__, exc),
                            "trace": traceback.format_exc(limit=3)})
            sys.stderr.write("[resume] case {} failed ({}: {}); recorded as error, continuing\n".format(
                os.path.basename(rp), type(exc).__name__, exc))
            sys.stderr.flush()
            if len(pending) == 1:  # it was the last case: re-run one finished case to print the evaluation
                state["rerun"] = last_ok(datasets, state["paths"])


def supervisor():
    limit_min = float(os.environ.get(TIMEOUT_ENV, "60"))
    env = dict(os.environ)
    env[CHILD_ENV] = "1"
    while True:
        if os.path.exists(CASE_FILE):
            os.remove(CASE_FILE)
        proc = subprocess.Popen([sys.executable, os.path.abspath(__file__)] + sys.argv[1:], env=env)
        timed_out = None
        while proc.poll() is None:
            time.sleep(POLL_SECONDS)
            case = read_json(CASE_FILE)
            if (limit_min > 0 and case and not os.path.exists(case["result"])
                    and time.time() - case["start"] > limit_min * 60):
                timed_out = case
                proc.kill()
                proc.wait()
        if timed_out is None:
            return proc.returncode
        write_json(timed_out["result"], {
            "error": "Timeout: case exceeded {:g} min; the method was stopped".format(limit_min),
            "timeout_minutes": limit_min})
        sys.stderr.write("[resume] case {} exceeded {:g} min; recorded as error, continuing\n".format(
            os.path.basename(timed_out["result"]), limit_min))
        sys.stderr.flush()
        env.pop(RERUN_ENV, None)
        if all(os.path.exists(r) for r in result_paths(timed_out["paths"])):
            # It was the last case: re-run one finished case so main.py prints the evaluation.
            import RCAEval.benchmark.datasets as datasets
            rerun = last_ok(datasets, timed_out["paths"])
            if rerun is None:
                return 1
            env[RERUN_ENV] = rerun


def result_paths(paths):
    import RCAEval.benchmark.datasets as datasets
    return [result_file(datasets, p) for p in paths]


if __name__ == "__main__":
    sys.exit(child() if os.environ.get(CHILD_ENV) else supervisor())
