"""Service-level AC@k and Avg@k, identical to RCAEval's Evaluator (spec 008 plan section 4).

RCAEval scores a ranking of candidates such as ``redis_diskio`` or ``checkoutservice_cpu``
at service level: each candidate maps to its service (text before the first ``_``, with a
``-db`` suffix folded into the service), duplicates are dropped keeping the first
occurrence, and

    AC@k  = mean over cases of [true service in top-k services]
    Avg@k = (AC@1 + ... + AC@k) / k

This is a dependency-free reimplementation of ``RCAEval.benchmark.scoring.to_service`` /
``service_ranks`` and ``RCAEval.benchmark.evaluation.Evaluator.accuracy_service`` /
``average_service`` (RCAEval 1.12.3), so v2 arms and classical baselines are scored by
the same code. ``tests/v2/test_rcaeval_metrics.py`` pins its behaviour, and
``agent_v2/baselines/rcaeval_classical.py`` cross-checks it against the numbers RCAEval
prints for every run.

The ``-db`` fold is RCAEval's rule and is kept as is (it does not fold ``-mongo`` or
``-mysql``) so that the B1 numbers stay comparable with RCAEval's Table 6. The LLM arms do
not depend on it: their rankings are validated against a closed candidate set of
canonical service names before scoring, and a datastore or unknown name is a
``format_failure`` (``specs/007-redesign-v2/contracts/l0_and_interface.md`` §2).
"""
from __future__ import annotations

from typing import Iterable, Sequence


def to_service(candidate: str) -> str:
    return candidate.split("_")[0].replace("-db", "")


def service_ranks(ranks: Sequence[str]) -> list[str]:
    out: list[str] = []
    for c in ranks:
        s = to_service(c)
        if s not in out:
            out.append(s)
    return out


def hits_at(service_ranking: Sequence[str], answer: str, max_k: int = 5) -> list[int]:
    """[hit@1, ..., hit@max_k] for one case (1 if the answer is in the top-k services)."""
    return [int(answer in service_ranking[:k]) for k in range(1, max_k + 1)]


def summarize(case_hits: Iterable[Sequence[int]], max_k: int = 5) -> dict:
    """AC@1..AC@max_k and Avg@max_k over cases, unrounded."""
    rows = [list(h) for h in case_hits]
    if not rows:
        raise ValueError("no cases to summarize")
    if any(len(h) < max_k for h in rows):
        raise ValueError(f"every case needs {max_k} hit flags")
    n = len(rows)
    ac = {f"AC@{k}": sum(h[k - 1] for h in rows) / n for k in range(1, max_k + 1)}
    return {"n": n, **ac, f"Avg@{max_k}": sum(ac.values()) / max_k}
