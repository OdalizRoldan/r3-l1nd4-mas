"""Statistical primitives for RCE-050 (spec 008 §4, plan §4). Pure functions, no I/O.

- ``mcnemar_exact``: exact (binomial) McNemar test on the discordant pairs of a paired
  binary outcome.
- ``holm``: Holm step-down adjustment of a family of p-values.
- ``cluster_bootstrap``: percentile bootstrap of case means, resampling clusters with
  replacement inside each stratum (clusters = (dataset, system, service, fault), strata =
  (dataset, system, fault); spec 008 §4, preregistration §6.1).
- ``tost_from_bootstrap``: two one-sided tests through the (1 - 2 alpha) bootstrap
  interval of a difference.
- ``rank1_agreement``: per-case agreement of the rank-1 answer across repetitions
  (non-determinism, RCE-026).

Everything is deterministic given the inputs and the seed: clusters and strata are
processed in sorted order and one ``numpy.random.Generator(PCG64(seed))`` is created per
call, so two calls with the same case layout use the same resamples (common random
numbers across arms and metrics).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from math import comb
from typing import Hashable, Sequence

import numpy as np


# ------------------------------------------------------------------------------ McNemar

def binom_tail_le(k: int, n: int) -> Fraction:
    """P(X <= k) for X ~ Binomial(n, 1/2), exact."""
    if k < 0:
        return Fraction(0)
    return Fraction(sum(comb(n, i) for i in range(0, min(k, n) + 1)), 2 ** n)


def mcnemar_exact(b: int, c: int) -> dict:
    """Exact McNemar on discordant counts.

    ``b``: cases where the first arm hits and the second misses; ``c``: the reverse.
    Under H0 b ~ Binomial(b + c, 1/2). Returns the two-sided p-value
    (min(1, 2 P(X <= min(b, c)))) and both one-sided p-values; ``p_greater`` tests
    "first arm better" (P(X >= b)), ``p_less`` tests "first arm worse" (P(X <= b)).
    With no discordant pair every p-value is 1.
    """
    if b < 0 or c < 0:
        raise ValueError("discordant counts must be non-negative")
    n = b + c
    if n == 0:
        return {"b": b, "c": c, "n_discordant": 0, "p_two_sided": 1.0,
                "p_greater": 1.0, "p_less": 1.0}
    two = min(Fraction(1), 2 * binom_tail_le(min(b, c), n))
    greater = 1 - binom_tail_le(b - 1, n)        # P(X >= b)
    less = binom_tail_le(b, n)                    # P(X <= b)
    return {"b": b, "c": c, "n_discordant": n, "p_two_sided": float(two),
            "p_greater": float(greater), "p_less": float(less)}


# --------------------------------------------------------------------------------- Holm

def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm-adjusted p-values (step-down, monotone, capped at 1). Ties broken by label."""
    items = sorted(pvalues.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(items)
    out: dict[str, float] = {}
    running = 0.0
    for i, (label, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        out[label] = running
    return out


# ---------------------------------------------------------------------------- bootstrap

@dataclass
class Bootstrap:
    estimate: np.ndarray        # (n_stats,) observed means over cases
    samples: np.ndarray         # (B, n_stats) resampled means
    n_cases: int
    n_clusters: int
    n_strata: int
    singleton_strata: int       # strata with one cluster (contribute no variance)

    def interval(self, level: float) -> np.ndarray:
        """(2, n_stats) percentile interval at ``level`` (e.g. 0.95)."""
        a = (1.0 - level) / 2.0
        return np.quantile(self.samples, [a, 1.0 - a], axis=0)


def cluster_bootstrap(values: np.ndarray, clusters: Sequence[Hashable],
                      strata: Sequence[Hashable], resamples: int, seed: int) -> Bootstrap:
    """Stratified cluster bootstrap of the mean over cases.

    ``values``: (n_cases, n_stats) per-case values (already averaged over repetitions);
    ``clusters[i]`` / ``strata[i]``: cluster and stratum of case i (a cluster must lie in
    one stratum). In each resample, every stratum draws as many clusters as it has, with
    replacement; the statistic is the mean over all cases of the drawn clusters.
    """
    values = np.asarray(values, dtype=float)
    if values.ndim != 2 or values.shape[0] == 0:
        raise ValueError("values must be a non-empty (n_cases, n_stats) array")
    if not (len(clusters) == len(strata) == values.shape[0]):
        raise ValueError("clusters and strata must have one entry per case")
    if resamples < 1:
        raise ValueError("resamples must be >= 1")
    cl_keys = sorted(set(clusters), key=repr)
    cl_index = {k: i for i, k in enumerate(cl_keys)}
    sums = np.zeros((len(cl_keys), values.shape[1]))
    counts = np.zeros(len(cl_keys))
    cl_stratum: dict[int, Hashable] = {}
    for row, cl, st in zip(values, clusters, strata):
        i = cl_index[cl]
        if cl_stratum.setdefault(i, st) != st:
            raise ValueError(f"cluster {cl!r} spans more than one stratum")
        sums[i] += row
        counts[i] += 1
    by_stratum: dict[Hashable, list[int]] = {}
    for i in range(len(cl_keys)):
        by_stratum.setdefault(cl_stratum[i], []).append(i)
    rng = np.random.Generator(np.random.PCG64(seed))
    tot = np.zeros((resamples, values.shape[1]))
    tot_n = np.zeros(resamples)
    for st in sorted(by_stratum, key=repr):
        idx = np.array(by_stratum[st])
        draw = idx[rng.integers(0, len(idx), size=(resamples, len(idx)))]
        tot += sums[draw].sum(axis=1)
        tot_n += counts[draw].sum(axis=1)
    return Bootstrap(estimate=values.mean(axis=0), samples=tot / tot_n[:, None],
                     n_cases=values.shape[0], n_clusters=len(cl_keys),
                     n_strata=len(by_stratum),
                     singleton_strata=sum(1 for v in by_stratum.values() if len(v) == 1))


# --------------------------------------------------------------------------------- TOST

def tost_from_bootstrap(boot_samples: np.ndarray, margin: float, alpha: float) -> dict:
    """TOST for |difference| < margin at level alpha via the percentile (1 - 2 alpha) CI.

    Equivalence is shown when the whole interval lies strictly inside (-margin, margin);
    otherwise the result is worded "not shown to be equivalent" (spec 008 §4), never
    "equivalent" or "no difference".
    """
    if margin <= 0:
        raise ValueError("margin must be positive")
    lo, hi = np.quantile(np.asarray(boot_samples, dtype=float), [alpha, 1.0 - alpha])
    shown = bool(lo > -margin and hi < margin)
    return {"margin": margin, "alpha": alpha, "ci_level": 1.0 - 2.0 * alpha,
            "ci": [float(lo), float(hi)], "equivalence_shown": shown,
            "wording": (f"equivalent within +-{margin:g}" if shown
                        else "not shown to be equivalent")}


# --------------------------------------------------------------------- non-determinism

def rank1_agreement(per_case: dict[str, Sequence[str | None]]) -> dict:
    """Agreement of rank-1 answers across repetitions.

    ``per_case``: case_id -> rank-1 answer of each repetition, in repetition order (None or
    an outcome label for a case without a ranking; it counts as its own answer, as in
    ``agent_v2.tuning_report``). Every case must have the same number (>= 2) of
    repetitions. Returns the number of cases where all repetitions agree, the
    distribution of the modal share (count of the most frequent answer), the agreement of
    every pair of repetitions and the mean pairwise agreement.
    """
    reps = {len(v) for v in per_case.values()}
    if len(reps) != 1:
        raise ValueError(f"unequal repetitions per case {sorted(reps)}")
    r = reps.pop()
    if r < 2:
        raise ValueError("agreement needs at least two repetitions per case")
    cases = sorted(per_case)
    modal: dict[int, int] = {}
    all_agree = 0
    for cid in cases:
        answers = list(per_case[cid])
        top = max(answers.count(a) for a in answers)
        modal[top] = modal.get(top, 0) + 1
        all_agree += top == r
    pairs = []
    for i, j in combinations(range(r), 2):
        same = sum(1 for cid in cases if per_case[cid][i] == per_case[cid][j])
        pairs.append({"reps": [i + 1, j + 1], "same_rank1": same, "n": len(cases)})
    return {"n_cases": len(cases), "reps": r, "all_agree": all_agree,
            "modal_share_counts": {f"{k}/{r}": modal[k] for k in sorted(modal, reverse=True)},
            "pairwise": pairs,
            "mean_pairwise_agreement": sum(p["same_rank1"] for p in pairs)
            / (len(pairs) * len(cases))}
