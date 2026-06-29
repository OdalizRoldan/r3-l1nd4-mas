"""Capa 2 — the System Agent (supervisor) orchestrating the modality specialists.

Pattern: specialists-as-tools. The orchestrator is a ReAct agent whose tools consult the
Topology / Logs / Persistence specialists. It routes by question type, aggregates their
Findings into a shared store (working memory, RF5), and writes the final RCA using ONLY
what the specialists reported — it never queries the graph directly nor invents edges.

When a fault scenario's logs are available and the counterfactual is enabled (Capa 3), a
deterministic `verify_root_cause` tool is added: the orchestrator must validate its
candidate root cause against the observed logs before answering (RF6). Disabling it is the
`--no-counterfactual` ablation.
"""

from __future__ import annotations

from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from .counterfactual import verify_hypothesis
from .kg_tools import KGTools
from .specialists import Specialist

ORCH_PROMPT = """\
You are the SYSTEM AGENT for SRE root-cause analysis over a Kubernetes microservices
system (Online Boutique). You do NOT query the graph yourself. You coordinate specialists
through tools:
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

_COUNTERFACTUAL_NOTE = """
VALIDATION (mandatory for a fault diagnosis): once you have a candidate root-cause service,
call verify_root_cause(service) BEFORE writing your final answer. If it returns REJECTED,
your hypothesis is inconsistent with the observed logs — reconsider using the given reason
and try another candidate. Only finalize on a CONFIRMED root cause.
"""


def build_orchestrator(llm, kg: KGTools, findings: list[dict], accounting: dict,
                       scenario_id: str | None = None, logs: list[str] | None = None,
                       use_counterfactual: bool = True):
    """Compile the supervisor. Each specialist consultation appends a Finding to `findings`
    (working memory) and adds its tokens to `accounting`. With logs + counterfactual on, a
    deterministic `verify_root_cause` validation tool is included."""
    topo = Specialist("topology", llm, kg)
    logs_spec = Specialist("logs", llm, kg)
    pers = Specialist("persistence", llm, kg)
    services = list(kg.kg.service_names())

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
        return consult(logs_spec, question)

    @tool
    def ask_persistence_agent(question: str) -> str:
        """Consult the Persistence specialist (DB a service owns/uses, engine, schema)."""
        return consult(pers, question)

    tools = [ask_topology_agent, ask_logs_agent, ask_persistence_agent]
    prompt = ORCH_PROMPT

    if use_counterfactual and logs:
        @tool
        def verify_root_cause(service: str) -> str:
            """Validate a candidate root-cause SERVICE against the observed fault logs with a
            DETERMINISTIC counterfactual: it simulates that service failing on the graph and
            checks the predicted symptoms against the logs. Returns CONFIRMED or REJECTED
            (with a reason). Call this before your final answer."""
            r = verify_hypothesis(kg, logs, service, services)
            findings.append({"agent": "counterfactual",
                             "claim": f"{r.verdict}: {r.reason}",
                             "edges_cited": [r.as_dict()]})
            accounting["cf_checks"] = accounting.get("cf_checks", 0) + 1
            accounting["cf_rejected"] = accounting.get("cf_rejected", 0) + int(r.rejected)
            return f"{r.verdict.upper()}: {r.reason}"

        tools.append(verify_root_cause)
        prompt = ORCH_PROMPT + _COUNTERFACTUAL_NOTE

    return create_react_agent(llm, tools, prompt=prompt)
