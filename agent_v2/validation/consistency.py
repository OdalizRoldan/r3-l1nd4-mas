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
"""
from __future__ import annotations

from dataclasses import dataclass, field

CONFIRMED, REJECTED, INCONCLUSIVE = "CONFIRMED", "REJECTED", "INCONCLUSIVE"

# Frozen on dev (RCE-008, approved 2026-12-10, experiments/v2/l0_dev/l3_a8b.md):
# strict G_obs, tol 15 s. To be copied into config/v2/budgets.yaml when it exists.
DEFAULT_G_VARIANT = "strict"
DEFAULT_TOL_S = 15.0


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str
    unexplained: tuple[str, ...] = field(default=())
    no_spans: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict:
        return {"status": self.status, "reason": self.reason,
                "unexplained": list(self.unexplained), "no_spans": list(self.no_spans)}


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
          edges: list[list[str]] | list[tuple[str, str]], sli: str, tol: float) -> Verdict:
    """Consistency verdict for hypothesis ``h`` (see the module docstring)."""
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


def check_cached(h: str, cache: dict, tol: float, g_variant: str = "strict") -> Verdict:
    """Run :func:`check` on one L0 cache (``agent_v2.evidence.cache.build`` output)."""
    onsets = {e: v["onset"] for e, v in cache["entities"].items()}
    return check(h, cache["anomalous_candidates"], onsets, cache["g_obs"][g_variant],
                 cache["sli"], tol)


def a8b_ranking(cache: dict, tol: float, g_variant: str = "strict") -> list[str]:
    """Arm A8b: the A8 pre-ranking with the services L3 rejects removed (plan §7 arms)."""
    return [r["service"] for r in cache["prerank"]
            if check_cached(r["service"], cache, tol, g_variant).status != REJECTED]
