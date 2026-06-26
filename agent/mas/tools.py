"""LangChain tool adapters over the deterministic Capa 0 (kg_tools / log_tools).

Wraps each deterministic tool so a LangGraph agent can call it. Every call is also
appended to a shared `ledger` (the evidence trail) carrying the exact Cypher — that
ledger is the provenance the agent's RCA cites, kept OUT of the LLM's token budget.
The LLM only sees the compact data the tool returns.
"""

from __future__ import annotations

import json

from langchain_core.tools import BaseTool, tool

from .kg_tools import KGTools
from .log_tools import get_scenario_logs


def build_tools(kg: KGTools, ledger: list[dict]) -> list[BaseTool]:
    """Build the LangChain tools bound to `kg`; each call is logged to `ledger`."""

    def record(tr) -> str:
        ledger.append(tr.as_dict())
        return json.dumps(tr.data, ensure_ascii=False, default=str)

    @tool
    def list_services() -> str:
        """List every microservice present in the topology graph."""
        return record(kg.list_services())

    @tool
    def find_callers(service: str) -> str:
        """Services that directly CALL `service` (its upstream dependents)."""
        return record(kg.find_callers(service))

    @tool
    def find_callees(service: str) -> str:
        """Services that `service` directly CALLS (its downstream dependencies)."""
        return record(kg.find_callees(service))

    @tool
    def get_rpc_methods(source: str, target: str) -> str:
        """RPC method(s) `source` invokes on `target` — the failure mechanism."""
        return record(kg.get_rpc_methods(source, target))

    @tool
    def trace_path(source: str, target: str) -> str:
        """Shortest directed CALL path from `source` to `target` (list of services)."""
        return record(kg.trace_path(source, target))

    @tool
    def blast_radius(service: str) -> str:
        """Services transitively affected if `service` fails (its upstream callers)."""
        return record(kg.blast_radius(service))

    @tool
    def get_databases(service: str) -> str:
        """Databases a service owns/uses and their engine (Redis/PostgreSQL/JSON)."""
        return record(kg.get_databases(service))

    @tool
    def schema_of(database: str) -> str:
        """Schema of a Database node (tables/columns/redis patterns + certainty)."""
        return record(kg.schema_of(database))

    @tool
    def get_fault_logs(scenario_id: str) -> str:
        """Observable logs for a fault scenario id (S1..S5)."""
        tr = get_scenario_logs(scenario_id)
        ledger.append(tr.as_dict())
        return json.dumps(tr.data, ensure_ascii=False, default=str)

    return [list_services, find_callers, find_callees, get_rpc_methods,
            trace_path, blast_radius, get_databases, schema_of, get_fault_logs]
