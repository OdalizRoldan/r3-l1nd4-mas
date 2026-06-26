"""Capa 1 — the single KG-navigator agent (ReAct over the deterministic tools).

It reasons over the System KG by calling tools (never guessing topology). It is ALSO the
`--single-agent` ablation of the MoE (spec RF8): kept intact so M3's MoE can be measured
against it.
"""

from __future__ import annotations

from langgraph.prebuilt import create_react_agent

from rag_agent.config import load_llm_config
from rag_agent.llm import create_llm_from_config

from .kg_tools import KGTools
from .tools import build_tools

SYSTEM_PROMPT = """\
You are an SRE root-cause-analysis (RCA) agent for a Kubernetes microservices system
(Online Boutique). You reason over a SERVICE-TOPOLOGY Knowledge Graph by calling
deterministic tools. You NEVER guess topology — every structural claim must come from a
tool result.

The graph contains:
- Service nodes (Frontend, CheckoutService, PaymentService, CartService, ...). A service
  CALLS another (one edge per gRPC method).
- Database nodes with an engine (Redis / PostgreSQL / JSON) that services OWN or USE.

How to work:
- Dependencies: find_callers / find_callees / trace_path.
- Impact of a failure: blast_radius.
- Failure mechanism: get_rpc_methods.
- Data layer: get_databases / schema_of.
- Fault evidence: get_fault_logs(scenario_id) when a fault scenario (e.g. S4) is given.

Hard rules:
1. Do NOT assert a service, a CALLS edge, or a dependency that a tool did not return.
   If you did not verify it in the graph, do not claim it.
2. Reason MULTI-HOP: follow the call chain to the TRUE failing service — not the most
   prominent name in the logs or in the endpoint path.
3. Your final answer (RCA) must state: (a) the root-cause service and its mechanism,
   (b) the blast radius (affected services), and (c) the call path connecting the
   symptom to the root cause, citing the services on that path
   (e.g. Frontend -> CheckoutService -> PaymentService).
Be concise and fully grounded in tool results.
"""


def build_navigator(kg: KGTools, ledger: list[dict], cfg: dict | None = None):
    """Compile the ReAct KG-navigator. Tool calls are recorded into `ledger`."""
    cfg = cfg or load_llm_config(verbose=False)
    llm = create_llm_from_config(cfg)
    tools = build_tools(kg, ledger)
    agent = create_react_agent(llm, tools, prompt=SYSTEM_PROMPT)
    return agent, cfg
