"""The L0 cache of a case as it would be without traces (spec 008 arm A9t, RCE-041).

``drop_traces(cache)`` removes the trace modality from a cache built with traces and
recomputes everything derived from it, exactly as ``agent_v2.evidence.cache.build`` does
when ``traces.csv`` is absent (RE2-SS):

- ``traces`` empty, ``g_obs`` empty in both variants, ``availability.traces`` and
  ``availability.trace_error_rate`` false;
- entities = those with metric or log evidence; onsets = earliest first crossing over
  metrics and logs only; anomalous entities and candidates recomputed from those onsets;
- the A8 pre-ranking and the evidence items recomputed without traces.

The view is marked in ``provenance.view = "drop_traces"``. With ``availability.traces``
false, L3 selects its fallback mode by itself (``agent_v2.validation.consistency``), so the
trace ablation and a system without traces go through the same code path.
"""
from __future__ import annotations

import copy

from agent_v2.evidence.cache import MODALITIES, canonical, evidence_items, prerank
from agent_v2.evidence.entities import CANDIDATES

VIEW = "drop_traces"


def drop_traces(cache: dict) -> dict:
    """A new cache without the trace modality (the input is not modified)."""
    system = cache["system"]
    if set(cache["candidates"]) != set(CANDIDATES[system]):
        raise ValueError("drop_traces needs the cache under canonical names (apply it before "
                         "any renaming)")
    out = copy.deepcopy(cache)
    per = {"metrics": out["metrics"], "logs": out["logs"], "traces": {}}
    entities = sorted(set(per["metrics"]) | set(per["logs"]))
    onsets: dict[str, int | None] = {}
    for e in entities:
        ts = [per[m][e]["onset"] for m in MODALITIES
              if e in per[m] and per[m][e]["onset"] is not None]
        onsets[e] = min(ts) if ts else None
    anomalous = sorted(e for e in entities if onsets[e] is not None)
    cands = set(out["candidates"])
    out.update({
        "availability": {**out["availability"], "traces": False, "trace_error_rate": False},
        "entities": {e: {"kind": next(per[m][e]["kind"] for m in MODALITIES if e in per[m]),
                         "onset": onsets[e]} for e in entities},
        "anomalous_entities": anomalous,
        "anomalous_candidates": [e for e in anomalous if e in cands],
        "traces": {},
        "g_obs": {"strict": [], "extended": []},
        "prerank": prerank(system, per, onsets),
        "evidence": evidence_items(per["metrics"], per["logs"], {}, onsets),
    })
    out["provenance"] = {**out.get("provenance", {}), "view": VIEW}
    return canonical(out)
