"""Data-quality flag per RCAEval case (spec 008 plan section 2, task RCE-003).

Author's decision of 2026-12-01: cases with degraded telemetry are KEPT in the main
analysis and ALSO analysed separately (sensitivity analysis: all cases vs ``ok`` only).
The flag is computed from the data by the deterministic rule below, never hand-listed.

Rule (precedence: ``truncated`` > ``reduced_workload`` > ``ok``):

``truncated``
    Some modality does not cover the observation window. RE2 cases span
    ``inject_time - 720 s .. inject_time + 720 s``. For each modality file present,

    - metrics: ``metrics.csv`` rows with a non-empty ``time``,
    - logs:    ``logts.csv`` (15 s bins of log lines),
    - traces:  ``tracets_lat.csv`` (15 s bins of spans; absent in RE2-SS),

    take the first and last ``time`` relative to ``inject_time``. The case is
    truncated if any modality starts later than ``-MIN_COVERAGE_S`` or ends earlier
    than ``+MIN_COVERAGE_S`` (600 s, i.e. more than 120 s of the 720 s half-window
    missing). In complete cases the 15 s binning alone leaves the last bin at
    +696 .. +720 s, so the margin only catches real gaps.

``reduced_workload``
    The set of services that emit spans (entity prefix of the ``tracets_lat.csv``
    columns, text before the first ``_``) is much smaller than usual for the system.
    Reference set = services present in more than half of the cases of the same
    (dataset, system); the case is flagged if it contains fewer than
    ``MIN_TRACE_SERVICE_SHARE`` (90 %) of the reference set. Systems without traces
    (RE2-SS) cannot be flagged by this rule.

Only small derived files and the ``time`` column of ``metrics.csv`` are read, with the
``csv`` module; nothing from the data tree is imported or executed (data is untrusted).
"""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from agent_v2.data.rcaeval import Case, read_inject_time

OK, TRUNCATED, REDUCED = "ok", "truncated", "reduced_workload"
FLAGS = (OK, TRUNCATED, REDUCED)
MIN_COVERAGE_S = 600.0
MIN_TRACE_SERVICE_SHARE = 0.9
MODALITY_FILES = {"metrics": "metrics.csv", "logs": "logts.csv", "traces": "tracets_lat.csv"}


def _time_range(path: Path) -> tuple[float, float] | None:
    """(first, last) value of the ``time`` column, ignoring empty cells; None if none."""
    lo = hi = None
    with path.open(newline="", encoding="utf-8", errors="replace") as fh:
        rd = csv.reader(fh)
        header = next(rd, None)
        if not header or "time" not in header:
            return None
        i = header.index("time")
        for row in rd:
            if i >= len(row) or not row[i].strip():
                continue
            try:
                t = float(row[i])
            except ValueError:
                continue
            lo = t if lo is None or t < lo else lo
            hi = t if hi is None or t > hi else hi
    return None if lo is None else (lo, hi)


def modality_spans(case_dir: Path, inject_time: int | None = None) -> dict[str, tuple[float, float] | None]:
    """First/last timestamp per modality, relative to the injection time (seconds).

    Modalities whose file is absent are omitted; a present file without timed rows maps
    to None (counted as truncated).
    """
    case_dir = Path(case_dir)
    inj = read_inject_time(case_dir) if inject_time is None else inject_time
    out: dict[str, tuple[float, float] | None] = {}
    for modality, name in MODALITY_FILES.items():
        p = case_dir / name
        if not p.is_file():
            continue
        r = _time_range(p)
        out[modality] = None if r is None else (r[0] - inj, r[1] - inj)
    return out


def truncation_reasons(spans: dict[str, tuple[float, float] | None],
                       min_coverage_s: float = MIN_COVERAGE_S) -> list[str]:
    reasons = []
    for modality, r in spans.items():
        if r is None:
            reasons.append(f"{modality}: no timed rows")
            continue
        first, last = r
        if first > -min_coverage_s:
            reasons.append(f"{modality}: starts at {first:+.0f} s")
        if last < min_coverage_s:
            reasons.append(f"{modality}: ends at {last:+.0f} s")
    return reasons


def trace_services(case_dir: Path) -> frozenset[str] | None:
    """Services with span columns in ``tracets_lat.csv``; None if the file is absent."""
    p = Path(case_dir) / MODALITY_FILES["traces"]
    if not p.is_file():
        return None
    with p.open(newline="", encoding="utf-8", errors="replace") as fh:
        header = next(csv.reader(fh), [])
    return frozenset(c.split("_", 1)[0] for c in header if c != "time")


def reference_services(service_sets: list[frozenset[str]]) -> frozenset[str]:
    """Services present in more than half of the given cases."""
    counts = Counter(s for ss in service_sets for s in ss)
    return frozenset(s for s, n in counts.items() if n > len(service_sets) / 2)


def is_reduced(services: frozenset[str] | None, reference: frozenset[str],
               min_share: float = MIN_TRACE_SERVICE_SHARE) -> bool:
    if services is None or not reference:
        return False
    return len(services & reference) < min_share * len(reference)


def compute_quality(cases: list[Case]) -> dict[str, dict]:
    """Flag every case. Returns ``{case.key: {"flag", "reasons"}}``.

    The reduced-workload reference is computed per (dataset, system) over the cases
    given, so the whole system must be passed at once.
    """
    spans = {c.key: modality_spans(c.path) for c in cases}
    services = {c.key: trace_services(c.path) for c in cases}
    groups: dict[tuple[str, str], list[Case]] = {}
    for c in cases:
        groups.setdefault((c.dataset, c.system), []).append(c)
    refs = {g: reference_services([services[c.key] for c in cs if services[c.key] is not None])
            for g, cs in groups.items()}
    out = {}
    for c in cases:
        reasons = truncation_reasons(spans[c.key])
        if reasons:
            out[c.key] = {"flag": TRUNCATED, "reasons": reasons}
            continue
        ref = refs[(c.dataset, c.system)]
        svc = services[c.key]
        if is_reduced(svc, ref):
            out[c.key] = {"flag": REDUCED,
                          "reasons": [f"traces: {len(svc & ref)} of {len(ref)} usual services emit spans"]}
        else:
            out[c.key] = {"flag": OK, "reasons": []}
    return out
