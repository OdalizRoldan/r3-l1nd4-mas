"""Capa 0 — deterministic access to the injected-fault scenario logs.

These are the SAME ``observable_logs`` the RAG corpus indexed
(``rag_corpus.scenarios``), so the MAS and the baseline reason over identical fault
evidence (fairness invariant #2, ``specs/constitution.md`` §3). No LLM here — pure
lookup, returning a ``ToolResult`` for uniformity with the KG tools.
"""

from __future__ import annotations

# ALL_FAULT_SCENARIOS = v1 (S1-S5, congelados) + v2 (spec 004). Cambio de DATOS,
# no de logica (RNF2 de spec 004): el lookup es identico y las consultas v1 solo
# refieren S1-S5. Ambos sistemas ven el mismo registro (fairness #2).
from rag_corpus.scenarios import ALL_FAULT_SCENARIOS

from .kg_tools import ToolResult

_BY_ID = {s["scenario_id"]: s for s in ALL_FAULT_SCENARIOS}


def get_scenario_logs(scenario_id: str) -> ToolResult:
    """The observable logs for a registered fault scenario, case-insensitive on the id."""
    sid = scenario_id.upper()
    scenario = _BY_ID.get(sid)
    data = scenario["observable_logs"] if scenario else None
    return ToolResult("get_scenario_logs", data, "<FAULT_SCENARIOS lookup>",
                      {"scenario_id": sid})


def list_scenarios() -> ToolResult:
    """Catalogue of available fault scenarios (id, name, injected fault)."""
    data = [
        {"scenario_id": s["scenario_id"], "name": s["scenario_name"],
         "injected_fault": s["injected_fault"]}
        for s in ALL_FAULT_SCENARIOS
    ]
    return ToolResult("list_scenarios", data, "<FAULT_SCENARIOS lookup>")
