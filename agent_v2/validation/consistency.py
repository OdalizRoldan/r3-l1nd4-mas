"""L3 structural and temporal consistency check, no LLM (spec 007 plan §7, RDS-051).

Input: a hypothesis ``h`` (a candidate service), the L0 cache of one case (anomalous
candidates and onsets) and the observed topology ``G_obs`` (normal-window traces; an edge
``a -> b`` means ``a`` calls ``b``). Output: CONFIRMED, REJECTED or INCONCLUSIVE with the
reason and the services left unexplained.

Rules (plan §7, contract §11):

- ``h`` without an L0 anomaly is REJECTED.
- Every other anomalous service ``s`` is explained when it is a transitive caller of ``h``
  (the fault propagates upstream) or a transitive callee of ``h`` whose onset is not
  earlier than ``h``'s. An unexplained ``s`` whose onset is earlier than
  ``onset(h) - tol`` rejects ``h``, unless ``s`` has no spans: an entity outside
  ``G_obs`` cannot cause a rejection, only an INCONCLUSIVE verdict.
- Entry services are the SLI entity plus the nodes without incoming edges in ``G_obs``.
  When ``h`` is not an entry service and no anomalous entry service reaches ``h``, the
  verdict is INCONCLUSIVE: "no symptomatic entry service" when no entry service has an
  anomaly, "not reachable in the observed topology" when the anomalous entries do not
  reach ``h``.
- Otherwise CONFIRMED; silent callers are allowed (the v1 S7 lesson).

Fallback mode (spec 008 RCE-040/RCE-041; cases without traces: RE2-SS and arm A9t). The
mode is selected automatically from the case's L0 cache and recorded (:func:`select_mode`):

- ``availability.traces`` true (or absent) -> **trace** mode: the rules above on ``G_obs``,
  unchanged (same function, same verdict dictionary as before RCE-041).
- otherwise -> **fallback** mode, in one of two topologies:
  - ``declared``: the same rules on the *declared* topology ``G_decl`` instead of
    ``G_obs``: the system KG's ``CALLS``, ``DEPENDS_ON`` and ``USES_DB`` edges with at least
    one non-trace source (S1, S2, S3, S5; an S4-only edge is dropped), mapped to canonical
    names (:func:`declared_edges`). Onsets and the anomalous set come from the cache, which
    has no trace modality in this mode. An entity outside ``G_decl`` cannot reject (as an
    entity without spans in trace mode); it is reported in ``outside_topology``.
  - ``none`` (no KG for the system yet): REJECTED when ``h`` has no anomaly, otherwise
    INCONCLUSIVE "no topology available". Nothing is confirmed without a topology.

Fallback verdicts carry ``mode: "fallback"`` and ``topology`` in their dictionary, so they
can never be mixed silently with trace-based verdicts, whose dictionary is unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

CONFIRMED, REJECTED, INCONCLUSIVE = "CONFIRMED", "REJECTED", "INCONCLUSIVE"

# Frozen on dev (RCE-008, approved 2026-12-10, experiments/v2/l0_dev/l3_a8b.md):
# strict G_obs, tol 15 s. To be copied into config/v2/budgets.yaml when it exists.
DEFAULT_G_VARIANT = "strict"
DEFAULT_TOL_S = 15.0

TRACE, FALLBACK = "trace", "fallback"
OBSERVED, DECLARED, NO_TOPOLOGY = "observed", "declared", "none"
# KG relations read as the declared topology (the knowledge tools' call-and-use relations).
DECLARED_RELATIONS = ("CALLS", "DEPENDS_ON", "USES_DB")
TRACE_SOURCE = "S4"


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str
    unexplained: tuple[str, ...] = field(default=())
    no_spans: tuple[str, ...] = field(default=())
    mode: str = TRACE
    topology: str = OBSERVED

    def as_dict(self) -> dict:
        if self.mode == TRACE:      # unchanged since RDS-051 (tool output seen by the model)
            return {"status": self.status, "reason": self.reason,
                    "unexplained": list(self.unexplained), "no_spans": list(self.no_spans)}
        return {"mode": self.mode, "topology": self.topology, "status": self.status,
                "reason": self.reason, "unexplained": list(self.unexplained),
                "outside_topology": list(self.no_spans)}


def _closure(adj: dict[str, set[str]], start: str) -> set[str]:
    seen, stack = set(), [start]
    while stack:
        for n in adj.get(stack.pop(), ()):
            if n not in seen:
                seen.add(n)
                stack.append(n)
    seen.discard(start)
    return seen


def check(h: str, anomalous: list[str] | set[str], onsets: dict[str, int | None],
          edges: list[list[str]] | list[tuple[str, str]], sli: str, tol: float,
          topology: str = OBSERVED) -> Verdict:
    """Consistency verdict for hypothesis ``h`` (see the module docstring).

    ``topology`` only names the graph in the reasons and the verdict; with the default
    (``observed``) the result is the trace-mode verdict of RDS-051."""
    mode = TRACE if topology == OBSERVED else FALLBACK
    if mode == FALLBACK:
        v = check(h, anomalous, onsets, edges, sli, tol)
        reason = v.reason.replace("observed topology", f"{topology} topology")
        return Verdict(v.status, reason, v.unexplained, v.no_spans, mode, topology)
    S = set(anomalous)
    if h not in S or onsets.get(h) is None:
        return Verdict(REJECTED, "no anomaly on h")
    down: dict[str, set[str]] = {}
    up: dict[str, set[str]] = {}
    nodes: set[str] = set()
    for a, b in edges:
        down.setdefault(a, set()).add(b)
        up.setdefault(b, set()).add(a)
        nodes.update((a, b))
    callers, callees = _closure(up, h), _closure(down, h)
    t_h = onsets[h]
    unexplained, no_spans = [], []
    for s in sorted(S - {h}):
        t_s = onsets.get(s)
        explained = s in callers or (s in callees and t_s is not None and t_s >= t_h)
        if explained:
            continue
        if s not in nodes:
            no_spans.append(s)
            continue
        if t_s is not None and t_s < t_h - tol:
            return Verdict(REJECTED, f"earlier unexplained anomaly at {s}",
                           tuple(unexplained + [s]), tuple(no_spans))
        unexplained.append(s)
    entries = {sli} | {n for n in nodes if not up.get(n)}
    if h not in entries:
        sym_entries = entries & S
        if not sym_entries:
            return Verdict(INCONCLUSIVE, "no symptomatic entry service",
                           tuple(unexplained), tuple(no_spans))
        if not any(h in _closure(down, e) for e in sym_entries):
            return Verdict(INCONCLUSIVE, "h not reachable in observed topology",
                           tuple(unexplained), tuple(no_spans))
    return Verdict(CONFIRMED, "consistent", tuple(unexplained), tuple(no_spans))


def check_no_topology(h: str, anomalous: Iterable[str], onsets: dict[str, int | None]) -> Verdict:
    """Fallback without any topology: only the "no anomaly on h" rule can decide."""
    if h not in set(anomalous) or onsets.get(h) is None:
        return Verdict(REJECTED, "no anomaly on h", mode=FALLBACK, topology=NO_TOPOLOGY)
    return Verdict(INCONCLUSIVE, "no topology available", mode=FALLBACK, topology=NO_TOPOLOGY)


def select_mode(cache: dict, g_variant: str = "strict",
                declared: list[list[str]] | None = None) -> dict:
    """L3 mode of one case, chosen from the cache only and recorded with the run.

    Trace mode whenever the cache was built with traces (``availability.traces``; a cache
    without the record counts as traced), whatever ``G_obs`` holds, so that the trace-based
    path is exactly the RDS-051 one; fallback otherwise, on the declared topology when one is
    given, else on none."""
    if cache.get("availability", {}).get("traces", True):
        return {"mode": TRACE, "topology": OBSERVED, "g_variant": g_variant}
    if declared is not None:
        return {"mode": FALLBACK, "topology": DECLARED, "n_edges": len(declared)}
    return {"mode": FALLBACK, "topology": NO_TOPOLOGY}


def check_cached(h: str, cache: dict, tol: float, g_variant: str = "strict",
                 declared: list[list[str]] | None = None) -> Verdict:
    """Run L3 on one L0 cache (``agent_v2.evidence.cache.build`` output), in the mode
    :func:`select_mode` picks. ``declared`` is used only in fallback mode."""
    onsets = {e: v["onset"] for e, v in cache["entities"].items()}
    sel = select_mode(cache, g_variant, declared)
    if sel["mode"] == TRACE:
        return check(h, cache["anomalous_candidates"], onsets, cache["g_obs"][g_variant],
                     cache["sli"], tol)
    if sel["topology"] == DECLARED:
        return check(h, cache["anomalous_candidates"], onsets, declared, cache["sli"], tol,
                     topology=DECLARED)
    return check_no_topology(h, cache["anomalous_candidates"], onsets)


def a8b_ranking(cache: dict, tol: float, g_variant: str = "strict",
                declared: list[list[str]] | None = None) -> list[str]:
    """Arm A8b: the A8 pre-ranking with the services L3 rejects removed (plan §7 arms)."""
    return [r["service"] for r in cache["prerank"]
            if check_cached(r["service"], cache, tol, g_variant, declared).status != REJECTED]


def declared_edges(kg: dict, candidates: frozenset[str] | None = None) -> list[list[str]]:
    """``G_decl`` of a v2 KG export (``experiments/v2/kg/<sys>/kg.json``): caller -> callee
    and service -> datastore pairs, canonical names, sorted and deduplicated.

    Kept: ``CALLS``, ``DEPENDS_ON`` and ``USES_DB`` edges with evidence from at least one
    source other than the normal-window traces (S4), so the graph carries no trace
    information. Endpoints outside the canonical entity set (load generator) are dropped."""
    from agent_v2.knowledge.interface import EntityNames
    canon = EntityNames.from_kg(kg, candidates).to_canonical
    out = set()
    for e in kg["edges"]:
        if e["type"] not in DECLARED_RELATIONS:
            continue
        srcs = {ev["source"] for ev in e.get("evidence", ())} | set(e.get("sources", ())) \
            | set(e.get("pair_sources", ()))
        if not srcs - {TRACE_SOURCE}:
            continue
        a, b = canon.get(e["src"]), canon.get(e["dst"])
        if a is not None and b is not None and a != b:
            out.add((a, b))
    return [list(x) for x in sorted(out)]


def declared_edges_for(system: str) -> list[list[str]] | None:
    """``G_decl`` of a system from its versioned KG export, or None when the system has no
    KG export (``KG_EXPORTS``): L3 then falls back to no topology. RE2-SS has one since
    RCE-040 (2026-12-18), so its fallback mode is ``declared``."""
    from agent_v2.knowledge.interface import KG_EXPORTS, load_kg, short_system
    if short_system(system) not in KG_EXPORTS:
        return None
    return declared_edges(load_kg(system))
