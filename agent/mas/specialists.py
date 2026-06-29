"""Capa 2 — modality specialists (TrioXpert MoE): Topology / Logs / Persistence.

Each specialist is a ReAct sub-agent restricted to the tools of ONE modality, so its
reasoning stays grounded in that signal type:
  - Topology    -> CALLS graph (callers/callees/path/blast_radius/rpc methods).
  - Logs        -> observable fault logs (the error/causal chain).
  - Persistence -> the data layer (OWNS_DB/USES_DB + schemas + certainty).

The Topology specialist is the M2 navigator narrowed to topology tools. Specialists are
invoked by the orchestrator (orchestrator.py). A specialist run keeps its own evidence
ledger so each Finding cites exactly the edges that back it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage
from langgraph.prebuilt import create_react_agent

from .kg_tools import KGTools
from .llm_util import sum_tokens, text_of
from .state import Finding
from .tools import LOGS_TOOLS, PERSISTENCE_TOOLS, TOPOLOGY_TOOLS, build_tools

_PROMPTS = {
    "topology": """\
You are the TOPOLOGY specialist. You answer ONLY about the service CALL graph, using your
tools (find_callers, find_callees, trace_path, blast_radius, get_rpc_methods,
list_services). Never invent a service or an edge a tool did not return. Report the
relevant services, the call path, the blast radius, and the RPC method when asked — concise
and grounded in tool results.""",
    "logs": """\
You are the LOGS specialist. Call get_fault_logs(scenario_id) for the scenario under
investigation and extract the CAUSAL CHAIN from the observable logs: which service errored
FIRST (the origin), how the error propagated upstream (gRPC codes, timestamps), and which
endpoints/services stayed healthy. Do not reason about topology you cannot see in the logs.
Report the chain concisely (e.g. paymentservice OOMKilled -> checkoutservice Charge failed
-> frontend HTTP 500; /cart stayed 200 OK).""",
    "persistence": """\
You are the PERSISTENCE specialist. Using get_databases and schema_of, report the data
layer: which database a service owns or uses, its engine (Redis/PostgreSQL/JSON), and the
relevant schema, ALWAYS noting the `certainty` flag (live/inferred/static). Never invent a
database or schema a tool did not return. Concise and grounded.""",
}

_TOOLSETS = {
    "topology": TOPOLOGY_TOOLS,
    "logs": LOGS_TOOLS,
    "persistence": PERSISTENCE_TOOLS,
}


@dataclass
class SpecialistResult:
    agent: str
    answer: str
    evidence: list[dict] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0

    def to_finding(self) -> Finding:
        return Finding(agent=self.agent, claim=self.answer, edges_cited=self.evidence)


class Specialist:
    """A modality sub-agent. Compiled once; the evidence ledger is reset per `run`."""

    def __init__(self, name: str, llm, kg: KGTools, recursion_limit: int = 12):
        self.name = name
        self.recursion_limit = recursion_limit
        self._ledger: list[dict] = []
        tools = build_tools(kg, self._ledger, only=_TOOLSETS[name])
        self._agent = create_react_agent(llm, tools, prompt=_PROMPTS[name])

    def run(self, question: str) -> SpecialistResult:
        self._ledger.clear()
        result = self._agent.invoke(
            {"messages": [HumanMessage(content=question)]},
            config={"recursion_limit": self.recursion_limit},
        )
        msgs = result["messages"]
        answer = text_of(msgs[-1].content) if msgs else ""
        in_tok, out_tok = sum_tokens(msgs)
        return SpecialistResult(self.name, answer, list(self._ledger), in_tok, out_tok)
