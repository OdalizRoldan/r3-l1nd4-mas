"""Leak test: no model input may reveal the case label (spec 007, objection C11).

Two uses, both blocking (a run with hits must not start):

1. Label leak (every run): the case directory key (``RE2-OB/checkoutservice_cpu/1``),
   its ``<dataset>-<system>/<service>_<fault>`` prefix and the data path must not appear
   in anything a model sees. The bare ``<service>_<fault>`` token is NOT a label token:
   RCAEval names metric columns exactly that way for every service
   (``checkoutservice_cpu``, ``emailservice_mem``), so it is legitimate evidence.
2. Rename leak (perturbed runs): after applying a rename map, none of the original
   service names may survive in KG, RAG corpus, telemetry or prompts. Pass the
   original names as ``extra_tokens``.
3. Forbidden inputs: files of a case folder that contain the answer
   (``FORBIDDEN_CASE_FILES``, e.g. RE3-SS ``root_cause.txt``) must never be opened by a
   reader that feeds a model; ``assert_not_forbidden_input`` is the gate.

Matching is case-insensitive, treats ``-``/``_``/whitespace as equivalent and ``/``/``\\``
as equivalent, so ``RE2-OB/checkoutservice_cpu`` also catches ``re2_ob\\CheckoutService-CPU``
(relative Windows paths). A token only matches as a whole: the characters around it must
not be letters or digits, so ``cart`` does not hit ``cartservice`` and
``checkoutservice_cpu/1`` does not hit ``checkoutservice_cpu/12``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from agent_v2.data.rcaeval import Case


@dataclass(frozen=True)
class LeakHit:
    token: str
    where: str      # dotted path inside the scanned object
    excerpt: str


def _norm(s: str) -> str:
    return re.sub(r"[/\\]+", "/", re.sub(r"[-_\s]+", "_", s.lower()))


def _pattern(token: str) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9])" + re.escape(_norm(token)) + r"(?![a-z0-9])")


def label_tokens(case: Case) -> list[str]:
    """Strings that would reveal the answer of ``case`` if a model saw them."""
    return [
        case.key,                                             # RE2-OB/checkoutservice_cpu/1
        f"{case.dataset}-{case.system}/{case.service}_{case.fault}",  # RE2-OB/checkoutservice_cpu
        f"{case.service}_{case.fault}/{case.rep}",            # checkoutservice_cpu/1 (relative path)
        case.path.as_posix(),
        str(case.path),
    ]


# Files of an RCAEval case folder that hold the answer and must never be read by anything
# that feeds a model (L0 cache builder, runner, tools). ``root_cause.txt`` ships in 8 RE3-SS
# cases and holds one log line of the faulty service (experiments/v2/data_schema.md §8.2).
# Every other file name found in the RE1/RE2/RE3 case folders (2026-12-17) is telemetry or
# metadata without a label: inject_time.txt, metrics.csv, simple_metrics.csv, logs.csv,
# traces.csv, metrics.png, metrics_postprocess.log (column list and length warnings),
# data.csv, simple_data.csv, .DS_Store (and, RE2 only, the derived logts/tracets files,
# cluster_info.json, pod-node-*.csv). Readers should also allow-list what they open.
FORBIDDEN_CASE_FILES: frozenset[str] = frozenset({"root_cause.txt"})


def assert_not_forbidden_input(path) -> None:
    """Hard gate for readers of a case folder: refuse an answer-bearing file."""
    name = Path(path).name.lower()
    if name in FORBIDDEN_CASE_FILES:
        raise AssertionError(f"leak test failed: forbidden input file {name!r}")


def _walk(obj: Any, where: str = "$") -> Iterable[tuple[str, str]]:
    if isinstance(obj, str):
        yield where, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(str(k), f"{where}.<key>")
            yield from _walk(v, f"{where}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{where}[{i}]")
    elif obj is not None:
        yield where, str(obj)


def scan(obj: Any, tokens: Iterable[str]) -> list[LeakHit]:
    """Return every occurrence of any token in ``obj`` (str, dict, list, nested)."""
    toks = sorted({t for t in tokens if t}, key=len, reverse=True)
    patterns = [(t, _pattern(t)) for t in toks]
    hits = []
    for where, text in _walk(obj):
        nt = _norm(text)
        for t, pat in patterns:
            m = pat.search(nt)
            if m:
                # _norm may shorten runs of separators, so the excerpt is taken from the
                # normalised text.
                hits.append(LeakHit(t, where, nt[max(0, m.start() - 30): m.end() + 30]))
    return hits


_REST_PREFIX = re.compile(r"^[A-Z]+\s+/api/v\d+/([^/{]+)")

# Package / namespace prefixes that carry service identity in telemetry and code. OB's
# client spans are named ``hipstershop.<Service>/<Method>`` (agent_v2/evidence/traces.py).
PACKAGE_PREFIXES: dict[str, tuple[str, ...]] = {"OB": ("hipstershop",), "TT": (), "SS": ()}


def rename_tokens(kg: dict, system: str) -> list[str]:
    """Original names that must not survive a rename (spec 008 §5, FR15).

    From the KG export (``experiments/v2/kg/<sys>/kg.json``): every service and datastore
    name (PascalCase, k8s name, trace names, proto service), every exposed method (gRPC
    method name; for REST, the service path segment after ``/api/vN/``, e.g.
    ``adminbasicservice``) and the system's package prefixes. Engine names (``redis``,
    ``mongodb``) are technologies, not identities, and are not included. Free log text
    is covered because the gate scans the whole L0 cache, templates included; residual
    semantic leakage (a log line that describes what a service does) is a stated
    limitation, not something this list can catch.
    """
    toks: set[str] = set(PACKAGE_PREFIXES.get(system, ()))
    for n in kg["nodes"]:
        if n.get("kind") in ("service", "datastore", "load_generator"):
            toks.update(t for t in (n.get("name"), n.get("k8s_name"), n.get("proto_service"))
                        if t)
            toks.update(n.get("trace_names") or ())
    for e in kg["edges"]:
        if e.get("type") not in ("EXPOSES", "CALLS") or not e.get("method"):
            continue
        m = e["method"]
        rest = _REST_PREFIX.match(m)
        if rest:
            toks.add(rest.group(1))
        elif " " not in m:
            toks.add(m)
    return sorted(toks)


def assert_no_rename_leak(obj: Any, tokens: Iterable[str]) -> None:
    """Hard gate for perturbed runs: no original name in anything a model sees."""
    hits = scan(obj, tokens)
    if hits:
        shown = "; ".join(f"{h.token!r} at {h.where}" for h in hits[:5])
        raise AssertionError(f"rename leak test failed ({len(hits)} hits): {shown}")


def assert_no_leak(obj: Any, case: Case, extra_tokens: Iterable[str] = ()) -> None:
    hits = scan(obj, [*label_tokens(case), *extra_tokens])
    if hits:
        shown = "; ".join(f"{h.token!r} at {h.where}" for h in hits[:5])
        raise AssertionError(f"leak test failed ({len(hits)} hits): {shown}")
