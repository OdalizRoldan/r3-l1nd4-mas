"""Single-agent graph (RDS-053) with budgets and finalize-only-on-confirmed (RDS-054).

LangGraph, three nodes:

- ``agent``: one LLM call. Before it, the budget is checked. With room for only one more
  call (or no tool calls left) the model is called without tools and told to answer now.
- ``tools``: runs the tool calls of the last message (knowledge tools of the backend, L0
  evidence tools, ``verify_hypothesis``). Each call counts against the tool budget; a call
  beyond it returns an error message instead of running.
- ``finalize``: strict output check. The reply must be one JSON object (``json.loads`` of
  the text after ``closed_set.extract_reply_json``: one code fence wrapping the reply
  and/or text before a JSON object that ends it are removed, decisions of 2026-12-28/29,
  same for every model; no other repair; ``counters["envelope"]`` counts them by kind). It is validated with
  ``agent_v2.scoring.closed_set.validate``; any failure ends the case as
  ``format_failure`` (FR5: never repaired, and the model is not asked to fix it, which
  would be a repair by an LLM). For ``status == incident`` the code runs L3 on rank 1 itself
  (finalize-only-on-confirmed is enforced in code, spec 007 "Architecture v2"). CONFIRMED
  ends the case with ``validation: confirmed``. Otherwise, if budget remains and L3 can
  confirm some candidate of the case, the L3 reason goes back to the agent (with advice that
  depends on REJECTED vs INCONCLUSIVE); when no candidate is confirmable (for example no
  anomalous entry service) or on exhaustion, the ranking is emitted with
  ``validation: unconfirmed`` (RCE-011). ``abstain`` and ``no_incident`` end with ``not_run``. The
  model writes ``validation: not_run``; the code sets the final value.

Without L3 (arm A7) ``verify_hypothesis`` is not offered and ``finalize`` accepts the first
valid answer with ``validation: not_run``.

Every text that reaches the model (system prompt, case input, tool results, control
messages) passes through ``guard`` first; the runner sets it to the leak gate, which raises
and stops the case (RDS-064).
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Mapping, TypedDict

from agent_v2.agents import prompts as P
from agent_v2.agents.evidence_tools import EvidenceTools
from agent_v2.knowledge.interface import KnowledgeBackend
from agent_v2.scoring.closed_set import extract_reply_json, validate
from agent_v2.validation.consistency import CONFIRMED


@dataclass(frozen=True)
class Budgets:
    max_llm_calls: int
    max_tool_calls: int
    max_input_tokens: int     # cumulative over the case's LLM calls
    max_output_tokens: int    # cumulative
    max_wall_clock_s: float
    max_l3_rounds: int        # finalize attempts that may return to the agent
    max_subagent_llm_calls: int = 4   # per delegation, hierarchical graph only (RDS-052)

    @classmethod
    def from_dict(cls, d: dict) -> "Budgets":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


class LeakGateError(RuntimeError):
    """Raised by the guard when a model input fails the leak gate."""


class State(TypedDict, total=False):
    messages: list
    counters: dict
    last_valid: dict | None
    final: dict | None
    outcome: str | None          # format_failure | budget_exhausted | done
    errors: list
    l3_rounds: int
    verdicts: list
    force_answer: bool


@dataclass
class CaseResult:
    output: dict | None
    outcome_hint: str            # done | format_failure | budget_exhausted
    errors: list = field(default_factory=list)
    counters: dict = field(default_factory=dict)
    verdicts: list = field(default_factory=list)
    l3_rounds: int = 0
    transcript: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _usage(msg: Any) -> tuple[int, int]:
    um = getattr(msg, "usage_metadata", None) or {}
    return int(um.get("input_tokens", 0)), int(um.get("output_tokens", 0))


def _add_usage(c: dict, msg: Any) -> None:
    """Count one LLM call in the case counters (shared by the orchestrator and sub-agents).

    ``input_tokens`` is LangChain's ``usage_metadata.input_tokens``: every prompt token of the
    call, i.e. uncached + cache writes + cache reads for Anthropic (Anthropic's raw
    ``input_tokens`` field is only the uncached part). It is the same quantity with prompt
    caching on or off and across providers, and it is what the budget checks.
    ``cache_read_input_tokens`` and ``cache_creation_input_tokens`` (subsets of
    ``input_tokens``) are accumulated only when the provider reports them."""
    from agent_v2.providers.base import cache_usage
    i, o = _usage(msg)
    c.update(llm_calls=c["llm_calls"] + 1, input_tokens=c["input_tokens"] + i,
             output_tokens=c["output_tokens"] + o)
    for k, v in cache_usage(msg).items():
        c[k] = c.get(k, 0) + v


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content
                       if isinstance(b, dict) and b.get("type") == "text")
    return str(content)


def _openai_tool(spec: dict) -> dict:
    return {"type": "function", "function": {"name": spec["name"],
                                             "description": spec["description"],
                                             "parameters": spec["parameters"]}}


class SingleAgent:
    def __init__(self, chat_model: Any, knowledge: KnowledgeBackend, cache: dict,
                 budgets: Budgets, tol: float, g_variant: str = "strict", with_l3: bool = True,
                 guard: Callable[[Any], None] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 back_map: Mapping[str, str] | None = None,
                 declared: list[list[str]] | None = None):
        """``back_map`` (perturbed runs): neutral -> original names; the reply is validated
        through it and L3 runs on the neutral rank-1 name the renamed cache knows.
        ``declared``: declared topology for L3's fallback mode (cases without traces)."""
        self.back_map = back_map
        self.model, self.knowledge, self.cache = chat_model, knowledge, cache
        self.budgets, self.with_l3, self.clock = budgets, with_l3, clock
        self.guard = guard or (lambda obj: None)
        self.evidence = EvidenceTools(cache, tol, g_variant, declared)
        self.system = cache["system"]
        self.case_id = cache["case_id"]
        self._setup_tools(knowledge, with_l3)
        self._bound = chat_model.bind_tools([_openai_tool(s) for s in self.tool_specs])
        self._t0: float | None = None
        self.graph = self._build()

    def _setup_tools(self, knowledge: KnowledgeBackend, with_l3: bool) -> None:
        """Tool set and system prompt; the hierarchical orchestrator overrides this."""
        k_specs = knowledge.tool_specs()
        self.knowledge_names = {s["name"] for s in k_specs}
        self.tool_specs = list(k_specs) + self.evidence.specs(with_l3)
        self.system_prompt = P.system_prompt(knowledge.name, knowledge.context(), with_l3)

    # --- budget ------------------------------------------------------------------------
    def _exhausted(self, c: dict) -> str | None:
        b = self.budgets
        if c["llm_calls"] >= b.max_llm_calls:
            return "llm calls"
        if c["input_tokens"] >= b.max_input_tokens:
            return "input tokens"
        if c["output_tokens"] >= b.max_output_tokens:
            return "output tokens"
        if self.clock() - self._t0 >= b.max_wall_clock_s:
            return "wall clock"
        return None

    # --- nodes -------------------------------------------------------------------------
    def _agent(self, s: State) -> State:
        from langchain_core.messages import HumanMessage
        c = dict(s["counters"])
        why = self._exhausted(c)
        if why:
            return {"outcome": "budget_exhausted", "errors": s["errors"] + [f"budget: {why}"]}
        msgs = list(s["messages"])
        last_call = (c["llm_calls"] == self.budgets.max_llm_calls - 1
                     or c["tool_calls"] >= self.budgets.max_tool_calls or s.get("force_answer"))
        if last_call:
            self.guard(P.BUDGET_NOTE)
            msgs.append(HumanMessage(content=P.BUDGET_NOTE))
            reply = self.model.invoke(msgs)
        else:
            reply = self._bound.invoke(msgs)
        _add_usage(c, reply)
        if last_call and getattr(reply, "tool_calls", None):
            reply = reply.model_copy(update={"tool_calls": [], "invalid_tool_calls": []})
        return {"messages": msgs + [reply], "counters": c, "force_answer": False}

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
                content = json.dumps(self._run_tool(name, args, verdicts), ensure_ascii=False)
            self.guard(content)
            msgs.append(ToolMessage(content=content, tool_call_id=call.get("id") or name,
                                    name=name))
        return {"messages": msgs, "counters": c, "verdicts": verdicts}

    def _run_tool(self, name: str, args: dict, verdicts: list) -> dict:
        try:
            if name in self.knowledge_names:
                r = self.knowledge.call(name, args)
                return {"ok": r.ok, "lines": r.lines, "refs": r.refs} if r.ok \
                    else {"ok": False, "error": r.error}
            if name in self.evidence.names(self.with_l3):
                out = self.evidence.call(name, args)
                if name == "verify_hypothesis":
                    verdicts.append({"service": args["service"], "by": "agent", **out})
                return {"ok": True, "result": out}
            return {"ok": False, "error": f"tool {name!r} is not available"}
        except (ValueError, KeyError, TypeError) as e:
            return {"ok": False, "error": str(e)}

    def _finalize(self, s: State) -> State:
        text, envelope = extract_reply_json(_text(s["messages"][-1].content))
        upd = self._finalize_text(s, text)
        if envelope:  # counted per final reply and kind, e.g. {"prose": 2}
            c = upd.get("counters", s["counters"])
            env = dict(c.get("envelope", {}))
            env[envelope] = env.get(envelope, 0) + 1
            upd["counters"] = {**c, "envelope": env}
        return upd

    def _finalize_text(self, s: State, text: str) -> State:
        from langchain_core.messages import HumanMessage
        try:
            out = json.loads(text)
        except json.JSONDecodeError as e:
            return {"outcome": "format_failure", "final": None,
                    "errors": s["errors"] + [f"reply is not a JSON object: {e.msg}"]}
        res = validate(out, self.system, self.case_id, back_map=self.back_map)
        if res.outcome == "format_failure":
            return {"outcome": "format_failure", "final": out, "errors": s["errors"] + list(res.errors)}
        if out["status"] != "incident" or not self.with_l3:
            return {"outcome": "done", "final": {**out, "validation": "not_run"}}
        rank1 = res.ranking[0] if self.back_map is None else out["ranking"][0]["service"]
        v = self.evidence.verify(rank1)
        verdicts = s["verdicts"] + [{"service": rank1, "by": "finalize", **v}]
        if v["status"] == CONFIRMED:
            return {"outcome": "done", "final": {**out, "validation": "confirmed"},
                    "verdicts": verdicts}
        unconfirmed = {**out, "validation": "unconfirmed"}
        if not self.evidence.confirmable():
            # No candidate of this case can be CONFIRMED (e.g. no anomalous entry service):
            # another round cannot reach confirmation and only invites a worse rank 1
            # (RCE-011, issue 2). Accepted as unconfirmed without spending an L3 round.
            return {"outcome": "done", "final": unconfirmed, "verdicts": verdicts}
        rounds = s["l3_rounds"] + 1
        if rounds > self.budgets.max_l3_rounds or self._exhausted(s["counters"]):
            return {"outcome": "done", "final": unconfirmed, "verdicts": verdicts,
                    "l3_rounds": rounds}
        note = P.NOT_CONFIRMED_NOTE.format(service=rank1, status=v["status"],
                                           reason=v["reason"],
                                           unexplained=v["unexplained"] or "none",
                                           advice=P.ADVICE[v["status"]])
        self.guard(note)
        return {"messages": s["messages"] + [HumanMessage(content=note)], "last_valid": unconfirmed,
                "verdicts": verdicts, "l3_rounds": rounds}

    # --- routing -----------------------------------------------------------------------
    @staticmethod
    def _after_agent(s: State) -> str:
        if s.get("outcome"):
            return "end"
        return "tools" if getattr(s["messages"][-1], "tool_calls", None) else "finalize"

    @staticmethod
    def _after_finalize(s: State) -> str:
        return "end" if s.get("outcome") else "agent"

    def _build(self):
        from langgraph.graph import END, START, StateGraph
        g = StateGraph(State)
        g.add_node("agent", self._agent)
        g.add_node("tools", self._tools)
        g.add_node("finalize", self._finalize)
        g.add_edge(START, "agent")
        g.add_conditional_edges("agent", self._after_agent,
                                {"tools": "tools", "finalize": "finalize", "end": END})
        g.add_edge("tools", "agent")
        g.add_conditional_edges("finalize", self._after_finalize, {"agent": "agent", "end": END})
        return g.compile()

    # --- run ---------------------------------------------------------------------------
    def initial_messages(self) -> list:
        from langchain_core.messages import HumanMessage, SystemMessage
        case = P.case_message(self.cache)
        self.guard(self.system_prompt)
        self.guard(case)
        # Option C: the evidence is no longer in the case input but reaches the model through
        # tool results (each guarded when it is returned). Scanning the evidence summary here
        # keeps the label gate a preflight on everything the old case input carried, so a
        # leaking cache stops the case before the first LLM call.
        self.guard(P.evidence_summary(self.cache))
        return [SystemMessage(content=self.system_prompt), HumanMessage(content=case)]

    def run(self) -> CaseResult:
        self._t0 = self.clock()
        state: State = {"messages": self.initial_messages(),
                        "counters": {"llm_calls": 0, "tool_calls": 0, "input_tokens": 0,
                                     "output_tokens": 0},
                        "last_valid": None, "final": None, "outcome": None, "errors": [],
                        "l3_rounds": 0, "verdicts": [], "force_answer": False}
        limit = 4 * (self.budgets.max_llm_calls + self.budgets.max_l3_rounds) + 10
        s = self.graph.invoke(state, {"recursion_limit": limit})
        counters = {**s["counters"], "wall_clock_s": round(self.clock() - self._t0, 3)}
        outcome, final = s.get("outcome"), s.get("final")
        if outcome == "budget_exhausted" and s.get("last_valid"):
            final, outcome = s["last_valid"], "done"
        return CaseResult(final, outcome or "done", s["errors"], counters, s["verdicts"],
                          s["l3_rounds"], [_dump(m) for m in s["messages"]])


def _dump(m: Any) -> dict:
    d = {"type": m.type, "content": _text(m.content)}
    if getattr(m, "tool_calls", None):
        d["tool_calls"] = [{"name": c["name"], "args": c.get("args")} for c in m.tool_calls]
    if getattr(m, "name", None):
        d["name"] = m.name
    um = getattr(m, "usage_metadata", None)
    if um:
        from agent_v2.providers.base import cache_usage
        d["usage"] = {**{k: um[k] for k in ("input_tokens", "output_tokens") if k in um},
                      **cache_usage(m)}
    return d
