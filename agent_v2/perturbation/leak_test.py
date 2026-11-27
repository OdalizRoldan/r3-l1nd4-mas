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

Matching is case-insensitive and treats ``-``/``_``/whitespace as equivalent, so
``RE2-OB/checkoutservice_cpu`` also catches ``re2_ob/CheckoutService-CPU``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from agent_v2.data.rcaeval import Case


@dataclass(frozen=True)
class LeakHit:
    token: str
    where: str      # dotted path inside the scanned object
    excerpt: str


def _norm(s: str) -> str:
    return re.sub(r"[-_\s]+", "_", s.lower())


def label_tokens(case: Case) -> list[str]:
    """Strings that would reveal the answer of ``case`` if a model saw them."""
    return [
        case.key,                                             # RE2-OB/checkoutservice_cpu/1
        f"{case.dataset}-{case.system}/{case.service}_{case.fault}",  # RE2-OB/checkoutservice_cpu
        case.path.as_posix(),
        str(case.path),
    ]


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
    normed = [(t, _norm(t)) for t in toks]
    hits = []
    for where, text in _walk(obj):
        nt = _norm(text)
        for t, n in normed:
            i = nt.find(n)
            if i >= 0:
                hits.append(LeakHit(t, where, text[max(0, i - 30): i + len(n) + 30]))
    return hits


def assert_no_leak(obj: Any, case: Case, extra_tokens: Iterable[str] = ()) -> None:
    hits = scan(obj, [*label_tokens(case), *extra_tokens])
    if hits:
        shown = "; ".join(f"{h.token!r} at {h.where}" for h in hits[:5])
        raise AssertionError(f"leak test failed ({len(hits)} hits): {shown}")
