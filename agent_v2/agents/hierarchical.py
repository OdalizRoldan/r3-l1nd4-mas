"""Hierarchical graph (RDS-052): an orchestrator and three evidence agents.

Plan §6. The orchestrator is the single-agent graph of ``single.py`` with a different tool
set: the knowledge tools of the arm's backend, one delegation tool per evidence agent
(``ask_metrics_agent``, ``ask_logs_agent``, ``ask_traces_agent``) and ``verify_hypothesis``.
It has no direct evidence tool. Its ``agent``, ``tools`` and ``finalize`` nodes, the strict
output check, finalize-only-on-confirmed and the budget rules are those of ``SingleAgent``
unchanged.

Evidence agents. Each is a short tool loop restricted to one L0 modality (contract §3-9):

- metrics: ``get_metric_evidence``;
- logs: ``get_log_evidence``;
- traces: ``get_trace_evidence``, ``get_observed_topology``.

An evidence agent gets the candidate list, the entities with their kind, its own modality's
evidence items and availability, and the orchestrator's question. Its per-entity tools
return the onset of its own modality only. It never sees the knowledge tools, the other
modalities' evidence, onsets aggregated over modalities, or the pre-ranking (both mix
modalities).

Since option C (2026-12-16) the orchestrator's case input carries no evidence (no items, no
anomalous entities, no onsets, no pre-ranking; ``prompts.case_message``), so the evidence
reaches it only through the evidence agents (and the L3 verdicts). A call to any tool outside its modality returns an error
result. It answers in free text, citing evidence ids; that text is the delegation tool's
result. Its reply is not validated: only the orchestrator's final answer is (FR5).

Budgets are shared by the whole graph: one counter set, checked before every LLM call and
every tool call in the orchestrator and in any evidence agent. A delegation counts as one
tool call of the orchestrator; each LLM and tool call inside the evidence agent counts too.
An evidence agent never takes the orchestrator's last LLM call (it stops while two calls
remain), and one delegation may use at most ``max_subagent_llm_calls`` LLM calls; its last
one is made without tools.

Prompts. The orchestrator prompt is the single-agent template with the evidence sentence
replaced by the delegation sentence (so it is identical across knowledge backends modulo the
knowledge block, RDS-043). Evidence-agent prompts depend only on the modality, never on the
arm or the knowledge backend.
"""
from __future__ import annotations

import json
from typing import Any

from agent_v2.agents import prompts as P
from agent_v2.agents.evidence_tools import EVIDENCE_SPECS
from agent_v2.agents.single import SingleAgent, State, _openai_tool, _text, _usage

MODALITY_TOOLS = {"metrics": ("get_metric_evidence",),
                  "logs": ("get_log_evidence",),
                  "traces": ("get_trace_evidence", "get_observed_topology")}
AGENTS = tuple(MODALITY_TOOLS)
_SPEC_BY_NAME = {s["name"]: s for s in EVIDENCE_SPECS}


def ask_spec(modality: str) -> dict:
    return {"name": f"ask_{modality}_agent",
            "description": P.ASK_DESCRIPTIONS[modality],
            "parameters": {"type": "object",
                           "properties": {"question": {"type": "string",
                                                       "description": "What to look up, naming "
                                                       "the entities by canonical name."}},
                           "required": ["question"], "additionalProperties": False}}


class HierarchicalAgent(SingleAgent):
    def __init__(self, chat_model: Any, knowledge, cache: dict, budgets, tol: float,
                 g_variant: str = "strict", with_l3: bool = True, guard=None, clock=None,
                 evidence_agents: tuple[str, ...] = AGENTS, back_map=None, declared=None):
        unknown = set(evidence_agents) - set(AGENTS)
        if unknown or not evidence_agents:
            raise ValueError(f"evidence agents must be a non-empty subset of {AGENTS}")
        self.agents = tuple(a for a in AGENTS if a in evidence_agents)
        kw = {"clock": clock} if clock else {}
        super().__init__(chat_model, knowledge, cache, budgets, tol, g_variant, with_l3,
                         guard, back_map=back_map, declared=declared, **kw)
        self.delegations: list[dict] = []

    # The parent's __init__ calls this through _setup_tools; see single.SingleAgent.
    def _setup_tools(self, knowledge, with_l3: bool) -> None:
        k_specs = knowledge.tool_specs()
        self.knowledge_names = {s["name"] for s in k_specs}
        self.ask_names = {f"ask_{a}_agent": a for a in self.agents}
        self.tool_specs = list(k_specs) + [ask_spec(a) for a in self.agents] \
            + ([self.evidence.verify_spec] if with_l3 else [])
        self.system_prompt = P.orchestrator_prompt(knowledge.name, knowledge.context(),
                                                   self.agents, with_l3)
        self._sub_bound: dict[str, Any] = {}

    # --- orchestrator tools node (adds delegation, passes the shared counters) ------------
    def _tools(self, s: State) -> State:
        from langchain_core.messages import ToolMessage
        c = dict(s["counters"])
        msgs = list(s["messages"])
        verdicts = list(s["verdicts"])
        for call in s["messages"][-1].tool_calls:
            name, args = call["name"], call.get("args") or {}
            if c["tool_calls"] >= self.budgets.max_tool_calls:
                content = json.dumps({"error": "tool budget exhausted; answer now"})
            else:
                c["tool_calls"] += 1
                if name in self.ask_names:
                    out = self._delegate(self.ask_names[name], args, c)
                else:
                    out = self._run_tool(name, args, verdicts)
                content = json.dumps(out, ensure_ascii=False)
            self.guard(content)
            msgs.append(ToolMessage(content=content, tool_call_id=call.get("id") or name,
                                    name=name))
        return {"messages": msgs, "counters": c, "verdicts": verdicts}

    def _run_tool(self, name: str, args: dict, verdicts: list) -> dict:
        # The orchestrator has no direct evidence tool: only knowledge tools and L3.
        if name in self.evidence.names(False):
            return {"ok": False, "error": f"tool {name!r} is not available"}
        return super()._run_tool(name, args, verdicts)

    # --- evidence agents --------------------------------------------------------------
    def _sub_room(self, c: dict) -> str | None:
        """Why an evidence agent may not make another LLM call, or None."""
        why = self._exhausted(c)
        if why:
            return why
        if c["llm_calls"] >= self.budgets.max_llm_calls - 2:
            return "llm calls (the last ones are kept for the final answer)"
        return None

    def _delegate(self, modality: str, args: dict, c: dict) -> dict:
        from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
        if set(args) != {"question"} or not isinstance(args.get("question"), str):
            return {"ok": False, "error": "expected exactly one string argument 'question'"}
        rec = {"agent": modality, "llm_calls": 0, "tool_calls": 0, "stopped": None}
        self.delegations.append(rec)
        allowed = MODALITY_TOOLS[modality]
        if modality not in self._sub_bound:
            self._sub_bound[modality] = self.model.bind_tools(
                [_openai_tool(_SPEC_BY_NAME[t]) for t in allowed])
        system = P.evidence_agent_prompt(modality)
        case = P.evidence_case_message(self.cache, modality) \
            + "\n\nQuestion from the orchestrator:\n" + args["question"]
        self.guard(system)
        self.guard(case)
        msgs = [SystemMessage(content=system), HumanMessage(content=case)]
        cap = self.budgets.max_subagent_llm_calls
        while True:
            why = self._sub_room(c)
            if why:
                rec["stopped"] = why
                return {"ok": False, "agent": modality,
                        "error": f"evidence agent stopped by the budget ({why}); "
                                 "continue with what you have"}
            last = (rec["llm_calls"] >= cap - 1 or c["tool_calls"] >= self.budgets.max_tool_calls)
            if last:
                self.guard(P.SUB_BUDGET_NOTE)
                msgs.append(HumanMessage(content=P.SUB_BUDGET_NOTE))
                reply = self.model.invoke(msgs)
            else:
                reply = self._sub_bound[modality].invoke(msgs)
            i, o = _usage(reply)
            c.update(llm_calls=c["llm_calls"] + 1, input_tokens=c["input_tokens"] + i,
                     output_tokens=c["output_tokens"] + o)
            rec["llm_calls"] += 1
            calls = [] if last else (getattr(reply, "tool_calls", None) or [])
            if not calls:
                return {"ok": True, "agent": modality, "reply": _text(reply.content).strip()}
            msgs.append(reply)
            for call in calls:
                name, cargs = call["name"], call.get("args") or {}
                if c["tool_calls"] >= self.budgets.max_tool_calls:
                    out = {"ok": False, "error": "tool budget exhausted; answer now"}
                elif name not in allowed:
                    c["tool_calls"] += 1
                    rec["tool_calls"] += 1
                    out = {"ok": False, "error": f"tool {name!r} is not available to this agent"}
                else:
                    c["tool_calls"] += 1
                    rec["tool_calls"] += 1
                    try:
                        out = {"ok": True, "result": self.evidence.call(name, cargs)}
                    except (ValueError, KeyError, TypeError) as e:
                        out = {"ok": False, "error": str(e)}
                content = json.dumps(out, ensure_ascii=False)
                self.guard(content)
                msgs.append(ToolMessage(content=content, tool_call_id=call.get("id") or name,
                                        name=name))

    def run(self):
        res = super().run()
        res.counters["delegations"] = {a: sum(1 for d in self.delegations if d["agent"] == a)
                                       for a in self.agents}
        res.counters["delegation_log"] = list(self.delegations)
        return res
