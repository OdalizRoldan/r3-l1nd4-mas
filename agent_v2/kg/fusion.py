"""Fusion of S1-S5 candidates into the v2 KG (rules table: agent_v2/kg/RULES.md).

Edges are keyed by (type, src, dst, method). Each fused edge carries:
- `sources`: sources with evidence at the edge's own granularity
  (for CALLS: method-level evidence only, i.e. S2 / S4 / S5);
- `pair_sources` (CALLS only): sources supporting the service pair, which
  adds S1 configured targets and S4 method-less parent -> child links;
- `rule`: the rule that admitted the edge;
- `confidence`: `high` if >= 2 distinct sources among S1-S4 in `sources`,
  `medium` if 1, `curated` if only S5;
- `evidence`: every supporting artifact (source, kind, ref, detail);
- `flags`: `owner_unknown`, `owner_ambiguous`, `method_not_in_contract`.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from agent_v2.kg.model import Candidate, KgEdge, Profile

AUTO = ("S1", "S2", "S3", "S4")


def _confidence(sources: Iterable[str]) -> str:
    auto = {s for s in sources if s in AUTO}
    if len(auto) >= 2:
        return "high"
    if len(auto) == 1:
        return "medium"
    return "curated"


def _evidence(cands: list[Candidate]) -> list[dict[str, str]]:
    seen, out = set(), []
    for c in sorted(cands, key=lambda c: (c.evidence.source, c.evidence.ref, c.evidence.kind)):
        k = (c.evidence.source, c.evidence.kind, c.evidence.ref)
        if k not in seen:
            seen.add(k)
            out.append(c.evidence.as_dict())
    return out


def fuse(candidates: list[Candidate], profile: Profile, exclude: Iterable[str] = ()) -> dict[str, Any]:
    exclude = set(exclude)
    cands = [c for c in candidates if c.evidence.source not in exclude]
    groups: dict[tuple, list[Candidate]] = defaultdict(list)
    for c in cands:
        groups[c.key()].append(c)

    exposes = {(k[1], k[3]) for k in groups if k[0] == "EXPOSES"}
    edges: list[KgEdge] = []

    # --- EXPOSES (R-EXP) ---------------------------------------------------
    for k, cs in sorted(groups.items()):
        if k[0] != "EXPOSES":
            continue
        srcs = sorted({c.evidence.source for c in cs})
        rule = "R-EXP" if "S3" in srcs else "R-CUR"
        edges.append(KgEdge("EXPOSES", k[1], k[2], k[3], rule, srcs, _confidence(srcs), _evidence(cs)))

    # --- pair-level evidence (S1 targets, method-less S4 links, S5) ----------
    pair_cands: dict[tuple[str, str], list[Candidate]] = defaultdict(list)
    for k, cs in groups.items():
        if k[0] == "DEPENDS_ON":
            pair_cands[(k[1], k[2])].extend(cs)

    # --- CALLS (R-CALL-M) ------------------------------------------------------
    call_pairs: set[tuple[str, str]] = set()
    for k, cs in sorted(groups.items()):
        if k[0] != "CALLS":
            continue
        srcs = sorted({c.evidence.source for c in cs})
        rule = "R-CALL-M" if {"S2", "S4"} & set(srcs) else "R-CUR"
        flags = [] if (k[2], k[3]) in exposes else ["method_not_in_contract"]
        pair_ev = pair_cands.get((k[1], k[2]), [])
        pair_srcs = sorted(set(srcs) | {c.evidence.source for c in pair_ev})
        edges.append(KgEdge("CALLS", k[1], k[2], k[3], rule, srcs, _confidence(srcs),
                            _evidence(cs + pair_ev), flags, pair_srcs))
        call_pairs.add((k[1], k[2]))

    # --- DEPENDS_ON (R-DEP): only where no method evidence exists -------------
    for (a, b), cs in sorted(pair_cands.items()):
        if (a, b) in call_pairs:
            continue
        srcs = sorted({c.evidence.source for c in cs})
        rule = "R-DEP" if set(srcs) & set(AUTO) else "R-CUR"
        edges.append(KgEdge("DEPENDS_ON", a, b, None, rule, srcs, _confidence(srcs), _evidence(cs)))

    # --- OWNS_DB (R-OWNS): never derived from USES_DB --------------------------
    owners: dict[str, list[tuple[str, list[Candidate]]]] = defaultdict(list)
    for k, cs in sorted(groups.items()):
        if k[0] == "OWNS_DB":
            owners[k[2]].append((k[1], cs))
    owned: dict[str, str] = {}
    ambiguous: set[str] = set()
    for ds, lst in owners.items():
        if len(lst) > 1:
            ambiguous.add(ds)
            continue
        svc, cs = lst[0]
        srcs = sorted({c.evidence.source for c in cs})
        rule = "R-OWNS" if set(srcs) & set(AUTO) else "R-CUR"
        edges.append(KgEdge("OWNS_DB", svc, ds, None, rule, srcs, _confidence(srcs), _evidence(cs)))
        owned[ds] = svc

    # --- USES_DB (R-USES) ------------------------------------------------------
    for k, cs in sorted(groups.items()):
        if k[0] != "USES_DB":
            continue
        srcs = sorted({c.evidence.source for c in cs})
        rule = "R-USES" if set(srcs) & set(AUTO) else "R-CUR"
        flags = []
        if k[2] in ambiguous:
            flags.append("owner_ambiguous")
        elif k[2] not in owned:
            flags.append("owner_unknown")
        edges.append(KgEdge("USES_DB", k[1], k[2], None, rule, srcs, _confidence(srcs), _evidence(cs), flags))

    return {"nodes": build_nodes(profile, edges), "edges": edges,
            "owner_ambiguous": sorted(ambiguous), "excluded_sources": sorted(exclude)}


def build_nodes(profile: Profile, edges: list[KgEdge]) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for s in profile.services:
        nodes.append({"label": s["name"], "name": s["name"], "kind": s.get("kind", "service"),
                      "k8s_name": s["k8s"], "language": s.get("language"),
                      "trace_names": s.get("trace_names", []), "proto_service": s.get("proto_service")})
    for d in profile.datastores:
        nodes.append({"label": "Database", "name": d["name"], "kind": "datastore", "k8s_name": d["k8s"],
                      "engine": d["engine"], "metric_entity": d.get("metric_entity")})
    for e in edges:
        if e.type == "EXPOSES":
            nodes.append({"label": "RpcMethod", "name": e.dst, "kind": "rpc_method",
                          "service": e.src, "method": e.method})
    return nodes


def projections(edges: list[KgEdge] | list[dict[str, Any]]) -> dict[str, set[tuple]]:
    """Edge sets at the three validation levels (spec 007 FR9.1)."""
    def g(e, k):
        return e[k] if isinstance(e, dict) else getattr(e, k)
    pairs, methods, ds = set(), set(), set()
    for e in edges:
        t = g(e, "type")
        if t in ("CALLS", "DEPENDS_ON"):
            pairs.add((g(e, "src"), g(e, "dst")))
        if t == "CALLS":
            methods.add((g(e, "src"), g(e, "dst"), g(e, "method")))
        if t in ("USES_DB", "OWNS_DB"):
            ds.add((t, g(e, "src"), g(e, "dst")))
    return {"service_pair": pairs, "method": methods, "datastore": ds}
