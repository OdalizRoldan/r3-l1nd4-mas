"""L0 evidence tools and the L3 tool, read from one case's L0 cache (contract §3-9).

The agent sees the L0 evidence of its case only, under canonical names. Every tool takes a
canonical entity name (a candidate service or a datastore entity of the cache) and returns
plain JSON-able data; an unknown name is an error, never fuzzy-matched (contract §2).

``verify_hypothesis`` runs L3 (``agent_v2.validation.consistency``) on a candidate service
with the frozen parameters (strict ``G_obs``, ``tol`` from ``config/v2/arms.yaml``). In a
case without traces (RE2-SS, or the A9t view of ``agent_v2.evidence.no_traces``) L3 runs in
its fallback mode on the declared topology passed as ``declared`` (``l3_mode`` records which
mode was selected); the tool's description then names that topology.

Tool names and descriptions name no system and no knowledge backend (tested).
"""
from __future__ import annotations

from typing import Any

from agent_v2.validation.consistency import CONFIRMED, TRACE, check_cached, select_mode

_ENTITY = {"type": "string", "description": "Canonical entity name, as in the case input."}
_SERVICE = {"type": "string", "description": "Canonical candidate service name."}


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required,
            "additionalProperties": False}


EVIDENCE_SPECS: list[dict[str, Any]] = [
    {"name": "get_metric_evidence",
     "description": "Anomalous metric series of an entity: metric, direction, first crossing "
                    "time (s from time 0), max |z|, normal and anomalous medians.",
     "parameters": _obj({"entity": _ENTITY}, ["entity"])},
    {"name": "get_log_evidence",
     "description": "Log templates of an entity with normal and anomalous counts, first "
                    "crossing time, whether the template is new and whether it has an error "
                    "keyword.",
     "parameters": _obj({"entity": _ENTITY}, ["entity"])},
    {"name": "get_trace_evidence",
     "description": "Observed call edges into and out of an entity, with call counts and "
                    "p50/p99 latency (us) in the normal and anomalous windows, and whether "
                    "the edge disappeared.",
     "parameters": _obj({"entity": _ENTITY}, ["entity"])},
    {"name": "get_observed_topology",
     "description": "Caller -> callee edges observed in the traces of the normal window.",
     "parameters": _obj({}, [])},
]
VERIFY_SPEC: dict[str, Any] = {
    "name": "verify_hypothesis",
    "description": "Structural and temporal consistency check of a root-cause hypothesis "
                   "against the observed topology and the anomaly onsets. Returns CONFIRMED, "
                   "REJECTED or INCONCLUSIVE with the reason and the anomalous services it "
                   "leaves unexplained.",
    "parameters": _obj({"service": _SERVICE}, ["service"]),
}
# Fallback mode (no traces, RCE-041): same tool, the topology it checks against is declared.
VERIFY_SPEC_FALLBACK: dict[str, Any] = {
    **VERIFY_SPEC,
    "description": "Structural and temporal consistency check of a root-cause hypothesis "
                   "against the declared call topology of the system and the anomaly onsets "
                   "(no traces are available). Returns CONFIRMED, REJECTED or INCONCLUSIVE "
                   "with the reason and the anomalous services it leaves unexplained.",
}


class EvidenceTools:
    def __init__(self, cache: dict, tol: float, g_variant: str = "strict",
                 declared: list[list[str]] | None = None):
        """``declared``: the system's declared topology (``consistency.declared_edges``),
        used by L3 only when the case has no traces."""
        self.cache, self.tol, self.g_variant = cache, tol, g_variant
        self.declared = declared
        self.entities = set(cache["entities"])
        self.candidates = set(cache["candidates"])
        self._confirmable: bool | None = None
        self.l3_mode = {**select_mode(cache, g_variant, declared), "tol_s": tol}

    @property
    def verify_spec(self) -> dict[str, Any]:
        return VERIFY_SPEC if self.l3_mode["mode"] == TRACE else VERIFY_SPEC_FALLBACK

    def specs(self, with_l3: bool) -> list[dict[str, Any]]:
        return EVIDENCE_SPECS + ([self.verify_spec] if with_l3 else [])

    def names(self, with_l3: bool) -> set[str]:
        return {s["name"] for s in self.specs(with_l3)}

    def _entity(self, args: dict) -> str:
        if set(args) != {"entity"}:
            raise ValueError("expected exactly one argument 'entity'")
        e = args["entity"]
        if not isinstance(e, str) or e not in self.entities:
            raise ValueError(f"unknown entity {e!r}: use a canonical name from the case input")
        return e

    def call(self, tool: str, args: dict) -> Any:
        c = self.cache
        if tool == "get_metric_evidence":
            e = self._entity(args)
            m = c["metrics"].get(e)
            return {"entity": e, "onset": c["entities"][e]["onset"],
                    "series": [] if m is None else m["series"]}
        if tool == "get_log_evidence":
            e = self._entity(args)
            lg = c["logs"].get(e)
            return {"entity": e, "available": bool(c["availability"].get("logs")),
                    "templates": [] if lg is None else lg["templates"]}
        if tool == "get_trace_evidence":
            e = self._entity(args)
            edges = [ed for t in c["traces"].values() for ed in t["edges"]
                     if e in (ed["src"], ed["dst"])]
            edges = sorted({(ed["src"], ed["dst"]): ed for ed in edges}.values(),
                           key=lambda ed: (ed["src"], ed["dst"]))
            return {"entity": e, "available": bool(c["availability"].get("traces")),
                    "edges": edges}
        if tool == "get_observed_topology":
            if args:
                raise ValueError("get_observed_topology takes no arguments")
            return {"edges": [list(x) for x in c["g_obs"][self.g_variant]]}
        if tool == "verify_hypothesis":
            if set(args) != {"service"}:
                raise ValueError("expected exactly one argument 'service'")
            s = args["service"]
            if not isinstance(s, str) or s not in self.candidates:
                raise ValueError(f"unknown candidate {s!r}: use a candidate service name")
            return self.verify(s)
        raise ValueError(f"unknown tool {tool!r}")

    def verify(self, service: str) -> dict:
        return check_cached(service, self.cache, self.tol, self.g_variant,
                            self.declared).as_dict()

    def confirmable(self) -> bool:
        """Whether L3 can CONFIRM any candidate of this case. Control flow only: the
        finalize node uses it to skip L3 rounds that cannot succeed; never shown to the
        model (RCE-011)."""
        if self._confirmable is None:
            self._confirmable = any(
                check_cached(c, self.cache, self.tol, self.g_variant,
                             self.declared).status == CONFIRMED
                for c in sorted(self.candidates))
        return self._confirmable
