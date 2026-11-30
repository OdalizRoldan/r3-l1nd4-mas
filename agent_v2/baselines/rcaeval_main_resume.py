"""Run RCAEval ``main.py`` on the cases that have no result file yet (resumable runs, RCE-006).

Executed by ``rcaeval_classical.py`` with the RCAEval virtualenv and the RCAEval clone as the
working directory; every argument is passed to ``main.py`` unchanged. RCAEval itself is not
modified: ``main.py`` takes the case list from ``RCAEval.benchmark.datasets.metric_files``, so
this wrapper replaces that function with one that drops the cases whose
``output/results/<service>_<fault>_<rep>.json`` already exists, then runs ``main.py`` as a
script. The final evaluation printed by ``main.py`` still globs every result file, so the
per-fault Avg@5 it prints covers all cases, earlier segments included, and the cross-check
in ``rcaeval_classical.py`` keeps its meaning.

Must stay Python 3.8 compatible: RCD runs in a 3.8 virtualenv.
"""
import os
import runpy
import sys


def main():
    import RCAEval.benchmark.datasets as datasets

    result_dir = os.path.join("output", "results")
    original = datasets.metric_files

    def remaining(dataset_dir):
        paths = original(dataset_dir)
        todo = []
        for path in paths:
            service, fault, rep = datasets.case_labels(path)
            if not os.path.exists(os.path.join(result_dir, "{}_{}_{}.json".format(service, fault, rep))):
                todo.append(path)
        sys.stderr.write("[resume] {} of {} cases already done, {} to run\n".format(
            len(paths) - len(todo), len(paths), len(todo)))
        sys.stderr.flush()
        return todo

    datasets.metric_files = remaining
    sys.argv = ["main.py"] + sys.argv[1:]
    runpy.run_path("main.py", run_name="__main__")


if __name__ == "__main__":
    main()
