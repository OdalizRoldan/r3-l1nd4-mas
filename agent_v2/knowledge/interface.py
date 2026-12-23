"""Knowledge interface shared by every knowledge backend (spec 007 FR1, plan §5, RDS-040).

One interface, four backends, so that swapping the knowledge source changes nothing else
in a run:

- ``kg``: the five tools below, answered by parameterised Cypher over the system's Memgraph
  stack; each result cites the query it ran.
- ``rag``: the same five tools answered by retrieval over the raw artifacts (RDS-041).
- ``kg_text``: no tools; the whole KG serialised as text is placed in the context and counted
  against the input budget (contract §11, A5).
- ``none``: no tools and no context.

Names (contract §2): every argument and every name in a result is a canonical name, the
cAdvisor container name used by L0 (``checkoutservice``, ``redis``, ``ts-order-mongo``).
Services map to the KG's ``k8s_name``, datastores to its ``metric_entity``. An unknown name
returns an error result; there is no fuzzy matching. Tool names and descriptions are the
same for every backend and name no backend and no system (tested).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from agent_v2.evidence.entities import CANDIDATES

ROOT = Path(__file__).resolve().parents[2]
KG_EXPORTS = {"OB": ROOT / "experiments/v2/kg/ob/kg.json",
              "SS": ROOT / "experiments/v2/kg/ss/kg.json",   # RCE-040; static KG, no S4
              "TT": ROOT / "experiments/v2/kg/tt/kg.json"}
PROFILES = {"OB": ROOT / "config/v2/profiles/ob_upstream.yaml",
            "SS": ROOT / "config/v2/profiles/ss_upstream.yaml",
            "TT": ROOT / "config/v2/profiles/tt_v010.yaml"}
BACKENDS = ("kg", "rag", "kg_text", "none")
MAX_HOPS = 4
MAX_PATHS = 20

_ENTITY = {"type": "string", "description": "Canonical entity name, as in the candidate list."}
TOOL_SPECS: list[dict[str, Any]] = [
    {"name": "get_dependencies",
     "description": "Entities that the given entity calls or uses, with the relation and, "
                    "when known, the operation invoked.",
     "parameters": {"type": "object", "properties": {"service": _ENTITY},
                    "required": ["service"], "additionalProperties": False}},
    {"name": "get_dependents",
     "description": "Entities that call or use the given entity, with the relation and, "
                    "when known, the operation invoked.",
     "parameters": {"type": "object", "properties": {"service": _ENTITY},
                    "required": ["service"], "additionalProperties": False}},
    {"name": "get_paths",
     "description": "Dependency paths from source to target, following call and use "
                    f"relations, up to max_hops edges (1 to {MAX_HOPS}).",
     "parameters": {"type": "object",
                    "properties": {"source": _ENTITY, "target": _ENTITY,
                                   "max_hops": {"type": "integer", "minimum": 1,
                                                "maximum": MAX_HOPS}},
                    "required": ["source", "target"], "additionalProperties": False}},
    {"name": "get_datastores",
     "description": "Datastores that the given entity uses.",
     "parameters": {"type": "object", "properties": {"service": _ENTITY},
                    "required": ["service"], "additionalProperties": False}},
    {"name": "describe_service",
     "description": "Kind, implementation language and exposed operations of an entity.",
     "parameters": {"type": "object", "properties": {"service": _ENTITY},
                    "required": ["service"], "additionalProperties": False}},
]
TOOL_NAMES = tuple(t["name"] for t in TOOL_SPECS)


@dataclass(frozen=True)
class ToolResult:
    """Same shape for every backend: text lines plus references (Cypher text, chunk paths)."""
    tool: str
    args: dict
    ok: bool
    lines: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def short_system(system: str) -> str:
    """``RE2-OB`` or ``OB`` -> ``OB``."""
    s = system.split("-")[-1].upper()
    if s not in CANDIDATES:
        raise ValueError(f"unknown system {system!r}")
    return s


def load_kg(system: str) -> dict:
    return json.loads(KG_EXPORTS[short_system(system)].read_text(encoding="utf-8"))


@dataclass(frozen=True)
class EntityNames:
    """Bijection canonical name <-> KG node name for services and datastores."""
    system: str
    to_node: dict[str, str]
    to_canonical: dict[str, str]
    kinds: dict[str, str]

    @classmethod
    def from_kg(cls, kg: dict, candidates: frozenset[str] | None = None) -> "EntityNames":
        """``candidates``: the closed set to check against; default CANDIDATES[system].
        A renamed KG (perturbation, RDS-063) passes the renamed candidate set."""
        system = short_system(kg["system"])
        to_node, kinds = {}, {}
        for n in kg["nodes"]:
            if n["kind"] == "service":
                canon = n["k8s_name"]
            elif n["kind"] == "datastore":
                canon = n.get("metric_entity") or n["k8s_name"]
            else:
                continue
            if canon in to_node:
                raise ValueError(f"canonical name {canon!r} maps to two KG nodes")
            to_node[canon], kinds[canon] = n["name"], n["kind"]
        cands = CANDIDATES[system] if candidates is None else frozenset(candidates)
        missing = cands - {c for c, k in kinds.items() if k == "service"}
        extra = {c for c, k in kinds.items() if k == "service"} - cands
        if missing or extra:
            raise ValueError(f"KG services differ from the candidate set: "
                             f"missing {sorted(missing)}, extra {sorted(extra)}")
        return cls(system, to_node, {v: k for k, v in to_node.items()}, kinds)

    def check(self, name: Any) -> str | None:
        """Error message for a name that is not a canonical entity, else None."""
        if not isinstance(name, str) or name not in self.to_node:
            return (f"unknown entity {name!r}: use a canonical name from the candidate "
                    "list or the evidence")
        return None


class KnowledgeBackend:
    """Base class. ``tool_specs`` is either TOOL_SPECS or empty; ``context`` is text or ''."""
    name = "base"

    def __init__(self, system: str):
        self.system = short_system(system)

    def tool_specs(self) -> list[dict[str, Any]]:
        return []

    def context(self) -> str:
        return ""

    def call(self, tool: str, args: dict) -> ToolResult:
        return ToolResult(tool, dict(args), False,
                          error=f"tool {tool!r} is not available in this configuration")


def validate_args(names: EntityNames, tool: str, args: dict) -> str | None:
    """Shared argument check for tool backends (kg, rag)."""
    spec = next((t for t in TOOL_SPECS if t["name"] == tool), None)
    if spec is None:
        return f"unknown tool {tool!r}"
    props = spec["parameters"]["properties"]
    if not isinstance(args, dict):
        return "arguments must be an object"
    extra = set(args) - set(props)
    if extra:
        return f"unknown arguments {sorted(extra)}"
    for req in spec["parameters"]["required"]:
        if req not in args:
            return f"missing argument {req!r}"
    for k, v in args.items():
        if k == "max_hops":
            if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_HOPS:
                return f"max_hops must be an integer from 1 to {MAX_HOPS}"
        else:
            err = names.check(v)
            if err:
                return err
    return None


def make_backend(name: str, system: str, **kw) -> KnowledgeBackend:
    if name == "none":
        from agent_v2.knowledge.backends.none import NoneBackend
        return NoneBackend(system)
    if name == "kg_text":
        from agent_v2.knowledge.backends.kg_text import KGTextBackend
        return KGTextBackend(system)
    if name == "kg":
        from agent_v2.knowledge.backends.kg import KGBackend
        return KGBackend(system, **kw)
    if name == "rag":
        from agent_v2.knowledge.backends.rag import RAGBackend
        return RAGBackend(system, **kw)
    raise ValueError(f"unknown backend {name!r}; expected one of {BACKENDS}")
