"""Capa 2 — the System Agent (supervisor) orchestrating the modality specialists.

Pattern: specialists-as-tools. The orchestrator is a ReAct agent whose tools consult the
Topology / Logs / Persistence specialists. It routes by question type, aggregates their
Findings into a shared store (working memory, RF5), and writes the final RCA using ONLY
what the specialists reported — it never queries the graph directly nor invents edges.
"""

from __future__ import annotations

from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from .kg_tools import KGTools
from .specialists import Specialist

ORCH_PROMPT = """\
You are the SYSTEM AGENT for SRE root-cause analysis over a Kubernetes microservices
system (Online Boutique). You do NOT query the graph yourself. You coordinate three
specialists through tools:
- ask_topology_agent  — service call paths, callers/callees, blast radius, RPC methods.
- ask_logs_agent      — the error/causal chain from a fault scenario's observable logs.
- ask_persistence_agent — databases a service owns/uses, engine, schema.

How to route:
- For a FAULT diagnosis, consult at least TWO specialists: the Logs specialist (to see the
  symptoms and the first service to error) AND the Topology specialist (to trace/confirm
  the call path and the blast radius). Add the Persistence specialist when the fault
  involves a database (Redis/PostgreSQL/JSON) or data loss.
- When a fault scenario id is given (e.g. S4), pass it explicitly to ask_logs_agent.

Then AGGREGATE their findings and produce the final RCA stating:
(a) the root-cause service and its mechanism, (b) the blast radius (affected services),
and (c) the call path connecting the symptom to the root cause, citing the services.
Use ONLY what the specialists reported — never invent a service or an edge. Be concise.
"""


def build_orchestrator(llm, kg: KGTools, findings: list[dict], accounting: dict):
    """Compile the supervisor. Each specialist consultation appends a Finding to
    `findings` (working memory) and adds its tokens to `accounting` (in/out)."""
    topo = Specialist("topology", llm, kg)
    logs = Specialist("logs", llm, kg)
    pers = Specialist("persistence", llm, kg)

    def consult(spec: Specialist, question: str) -> str:
        r = spec.run(question)
        findings.append(r.to_finding().as_dict())
        accounting["in"] += r.input_tokens
        accounting["out"] += r.output_tokens
        return r.answer

    @tool
    def ask_topology_agent(question: str) -> str:
        """Consult the Topology specialist (call paths, callers/callees, blast radius, RPC)."""
        return consult(topo, question)

    @tool
    def ask_logs_agent(question: str) -> str:
        """Consult the Logs specialist. Include the fault scenario id (e.g. S4) in the
        question; it extracts the error/causal chain from the observable logs."""
        return consult(logs, question)

    @tool
    def ask_persistence_agent(question: str) -> str:
        """Consult the Persistence specialist (DB a service owns/uses, engine, schema)."""
        return consult(pers, question)

    return create_react_agent(
        llm, [ask_topology_agent, ask_logs_agent, ask_persistence_agent],
        prompt=ORCH_PROMPT,
    )
