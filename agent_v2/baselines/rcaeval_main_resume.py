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
does for ``overall``; ``overall_errors_as_miss`` counts them as misses. ``main.py`` processes
cases in ``sorted()`` order, so the failing case is the first pending one in that order with no
result file. If the failing case was the last one, ``main.py`` is run once more on the last
successful case (deterministic methods reproduce it; the file is overwritten) so that its
final evaluation is still printed.

Must stay Python 3.8 compatible: RCD runs in a 3.8 virtualenv.
"""
import json
import os
import runpy
import sys
import traceback

RESULT_DIR = os.path.join("output", "results")


def result_file(datasets, path):
    service, fault, rep = datasets.case_labels(path)
    return os.path.join(RESULT_DIR, "{}_{}_{}.json".format(service, fault, rep))


def main():
    import RCAEval.benchmark.datasets as datasets

    original = datasets.metric_files
    state = {"todo": [], "rerun": None}

    def remaining(dataset_dir):
        paths = original(dataset_dir)
        if state["rerun"] is not None:
            todo = [state["rerun"]]
        else:
            todo = [p for p in paths if not os.path.exists(result_file(datasets, p))]
        sys.stderr.write("[resume] {} of {} cases already done, {} to run\n".format(
            len(paths) - len(todo), len(paths), len(todo)))
        sys.stderr.flush()
        state["todo"], state["paths"] = todo, paths
        return todo

    datasets.metric_files = remaining
    argv = ["main.py"] + sys.argv[1:]
    while True:
        sys.argv = list(argv)
        try:
            runpy.run_path("main.py", run_name="__main__")
            return
        except Exception as exc:  # one case failed inside main.py's loop
            pending = [p for p in sorted(state["todo"]) if not os.path.exists(result_file(datasets, p))]
            if not pending:  # failure outside the per-case loop: not ours to absorb
                raise
            failed = pending[0]
            rp = result_file(datasets, failed)
            tmp = rp + ".part"
            with open(tmp, "w") as f:
                json.dump({"error": "{}: {}".format(type(exc).__name__, exc),
                           "trace": traceback.format_exc(limit=3)}, f)
            os.replace(tmp, rp)
            sys.stderr.write("[resume] case {} failed ({}: {}); recorded as error, continuing\n".format(
                os.path.basename(rp), type(exc).__name__, exc))
            sys.stderr.flush()
            if len(pending) == 1:  # it was the last case: re-run one finished case to print the evaluation
                done_ok = [p for p in sorted(state["paths"])
                           if "error" not in json.load(open(result_file(datasets, p)))]
                state["rerun"] = done_ok[-1]


if __name__ == "__main__":
    main()
