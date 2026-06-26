"""Capa 0 — deterministic Knowledge Graph navigation tools for the MAS.

Each tool is a fixed, parametrized Cypher query (**no LLM**). Every call returns a
``ToolResult`` carrying the answer AND the exact Cypher + params that produced it, so
the orchestrator can cite the graph edges behind every RCA claim — traceability is the
core differentiator vs the vector RAG baseline.

Reuses ``rag_agent.kg_client.KGClient`` as the read-only Bolt oracle, so the MAS and the
hallucination detector see one and the same graph.

KG gotchas honored here (see ``specs/constitution.md`` §4):
  - No generic ``:Service`` label — services are matched by the ``name`` property.
  - ``CALLS`` is one edge per RPC method (parallel edges between a pair are expected).
  - Service mentions arrive in lowercase k8s form; every match is case-insensitive.

Schema this layer relies on (verified against the live graph, 2026-06-25):
  - Service nodes: PascalCase label + ``name`` property.
  - ``CALLS`` props: ``{method, k8s_port, k8s_env_var, protocol}``.
  - ``Database`` nodes: ``{name, engine}`` reachable via ``OWNS_DB`` / ``USES_DB``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from rag_agent.kg_client import KGClient


@dataclass
class ToolResult:
    """The answer of a deterministic KG tool plus its provenance (for citation)."""

    tool: str
    data: Any
    cypher: str
    params: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "data": self.data,
            "cypher": " ".join(self.cypher.split()),
            "params": self.params,
        }


class KGTools:
    """Deterministic navigation layer over the service-topology Knowledge Graph."""

    def __init__(self, client: KGClient | None = None):
        self.kg = client or KGClient()

    # -- lifecycle ----------------------------------------------------------
    def close(self) -> None:
        self.kg.close()

    def __enter__(self) -> "KGTools":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- topology -----------------------------------------------------------
    def list_services(self) -> ToolResult:
        """Authoritative service vocabulary (every endpoint of a CALLS edge)."""
        cy = """
        MATCH (a)-[:CALLS]->(b)
        WITH collect(DISTINCT a.name) + collect(DISTINCT b.name) AS names
        UNWIND names AS service
        RETURN DISTINCT service ORDER BY service
        """
        rows = self.kg.run(cy)
        return ToolResult("list_services", [r["service"] for r in rows], cy)

    def find_callers(self, svc: str) -> ToolResult:
        """Services that directly call `svc` (its upstream dependents)."""
        cy = """
        MATCH (a)-[:CALLS]->(b)
        WHERE toLower(b.name) = toLower($svc)
        RETURN DISTINCT a.name AS caller ORDER BY caller
        """
        rows = self.kg.run(cy, svc=svc)
        return ToolResult("find_callers", [r["caller"] for r in rows], cy, {"svc": svc})

    def find_callees(self, svc: str) -> ToolResult:
        """Services that `svc` directly calls (its downstream dependencies)."""
        cy = """
        MATCH (a)-[:CALLS]->(b)
        WHERE toLower(a.name) = toLower($svc)
        RETURN DISTINCT b.name AS callee ORDER BY callee
        """
        rows = self.kg.run(cy, svc=svc)
        return ToolResult("find_callees", [r["callee"] for r in rows], cy, {"svc": svc})

    def get_rpc_methods(self, source: str, target: str) -> ToolResult:
        """The RPC method(s) `source` invokes on `target` (the failure mechanism)."""
        cy = """
        MATCH (a)-[r:CALLS]->(b)
        WHERE toLower(a.name) = toLower($a) AND toLower(b.name) = toLower($b)
        RETURN r.method AS method, r.k8s_port AS port ORDER BY method
        """
        rows = self.kg.run(cy, a=source, b=target)
        return ToolResult("get_rpc_methods", rows, cy, {"a": source, "b": target})

    def trace_path(self, source: str, target: str) -> ToolResult:
        """Shortest directed call path source -> target over CALLS (list of names)."""
        cy = """
        MATCH p = (a)-[:CALLS *BFS]->(b)
        WHERE toLower(a.name) = toLower($a) AND toLower(b.name) = toLower($b)
        RETURN [n IN nodes(p) | n.name] AS path
        LIMIT 1
        """
        rows = self.kg.run(cy, a=source, b=target)
        path = rows[0]["path"] if rows else None
        return ToolResult("trace_path", path, cy, {"a": source, "b": target})

    def blast_radius(self, svc: str) -> ToolResult:
        """Services transitively affected if `svc` fails (its upstream callers)."""
        cy = """
        MATCH (x)-[:CALLS *1..10]->(b)
        WHERE toLower(b.name) = toLower($svc)
        RETURN DISTINCT x.name AS affected ORDER BY affected
        """
        rows = self.kg.run(cy, svc=svc)
        return ToolResult("blast_radius", [r["affected"] for r in rows], cy, {"svc": svc})

    # -- persistence --------------------------------------------------------
    def get_databases(self, svc: str) -> ToolResult:
        """Databases a service owns/uses, with their engine (Redis/PostgreSQL/JSON)."""
        cy = """
        MATCH (s)-[r]->(d:Database)
        WHERE toLower(s.name) = toLower($svc) AND type(r) IN ['OWNS_DB', 'USES_DB']
        RETURN DISTINCT d.name AS db, d.engine AS engine, type(r) AS rel
        ORDER BY db, rel
        """
        rows = self.kg.run(cy, svc=svc)
        return ToolResult("get_databases", rows, cy, {"svc": svc})

    def schema_of(self, db: str) -> ToolResult:
        """The schema attached to a Database node (tables/columns/redis patterns +
        `certainty`), returned generically so it survives schema evolution."""
        cy = """
        MATCH (d:Database)
        WHERE toLower(d.name) = toLower($db)
        OPTIONAL MATCH (d)-[r]->(child)
        RETURN d.name AS db, d.engine AS engine,
               collect(DISTINCT {rel: type(r), label: head(labels(child)),
                                 props: properties(child)}) AS schema
        """
        rows = self.kg.run(cy, db=db)
        return ToolResult("schema_of", rows[0] if rows else None, cy, {"db": db})
