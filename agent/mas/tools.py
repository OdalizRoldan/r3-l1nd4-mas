"""LangChain tool adapters over the deterministic Capa 0 (kg_tools / log_tools).

Wraps each deterministic tool so a LangGraph agent can call it. Every call is also
appended to a shared `ledger` (the evidence trail) carrying the exact Cypher — that
ledger is the provenance the RCA cites, kept OUT of the LLM's token budget. The LLM only
sees the compact data the tool returns.

`build_tools(kg, ledger, only=...)` returns the tools; `only` selects a subset by name so
each modality specialist (M3) gets just its own tools. The `*_TOOLS` tuples name the
modality groups.
"""

from __future__ import annotations

import json

from langchain_core.tools import BaseTool, tool

from .kg_tools import KGTools
from .log_tools import get_scenario_logs

TOPOLOGY_TOOLS = ("list_services", "find_callers", "find_callees",
                  "get_rpc_methods", "trace_path", "blast_radius")
PERSISTENCE_TOOLS = ("get_databases", "schema_of")
LOGS_TOOLS = ("get_fault_logs",)


def build_tools(kg: KGTools, ledger: list[dict],
                only: tuple[str, ...] | None = None) -> list[BaseTool]:
    """Build LangChain tools bound to `kg`, each logging to `ledger`. If `only` is given,
    return just the tools whose name is in it (used to scope a modality specialist)."""

    def record(tr) -> str:
        ledger.append(tr.as_dict())
        return json.dumps(tr.data, ensure_ascii=False, default=str)

    def safe(produce) -> str:
        """Run a tool, returning a graceful error string instead of crashing the agent if
        the KG call fails (e.g. a transient Bolt hiccup mid-run)."""
        try:
            return record(produce())
        except Exception as e:  # noqa: BLE001 - surface as data, don't kill the run
            return json.dumps({"error": f"tool failed: {type(e).__name__}: {e}"})

    @tool
    def list_services() -> str:
        """List every microservice present in the topology graph."""
        return safe(kg.list_services)

    @tool
    def find_callers(service: str) -> str:
        """Services that directly CALL `service` (its upstream dependents)."""
        return safe(lambda: kg.find_callers(service))

    @tool
    def find_callees(service: str) -> str:
        """Services that `service` directly CALLS (its downstream dependencies)."""
        return safe(lambda: kg.find_callees(service))

    @tool
    def get_rpc_methods(source: str, target: str) -> str:
        """RPC method(s) `source` invokes on `target` — the failure mechanism."""
        return safe(lambda: kg.get_rpc_methods(source, target))

    @tool
    def trace_path(source: str, target: str) -> str:
        """Shortest directed CALL path from `source` to `target` (list of services)."""
        return safe(lambda: kg.trace_path(source, target))

    @tool
    def blast_radius(service: str) -> str:
        """Services transitively affected if `service` fails (its upstream callers)."""
        return safe(lambda: kg.blast_radius(service))

    @tool
    def get_databases(service: str) -> str:
        """Databases a service owns/uses and their engine (Redis/PostgreSQL/JSON)."""
        return safe(lambda: kg.get_databases(service))

    @tool
    def schema_of(database: str) -> str:
        """Schema of a Database node (tables/columns/redis patterns + certainty)."""
        return safe(lambda: kg.schema_of(database))

    @tool
    def get_fault_logs(scenario_id: str) -> str:
        """Observable logs for a fault scenario id (S1..S5)."""
        tr = get_scenario_logs(scenario_id)
        ledger.append(tr.as_dict())
        return json.dumps(tr.data, ensure_ascii=False, default=str)

    tools = [list_services, find_callers, find_callees, get_rpc_methods,
             trace_path, blast_radius, get_databases, schema_of, get_fault_logs]
    if only is not None:
        keep = set(only)
        tools = [t for t in tools if t.name in keep]
    return tools
