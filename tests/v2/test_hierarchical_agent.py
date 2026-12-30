"""Hierarchical graph (spec 007 RDS-052): delegation, modality restriction, shared budgets,
unchanged final node, prompt parity. Offline: the scripted fake model of the single-agent
tests serves both the orchestrator and the evidence agents (one shared script)."""
from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest

from agent_v2 import runner as R
from agent_v2.agents import prompts as P
from agent_v2.agents.hierarchical import AGENTS, MODALITY_TOOLS, HierarchicalAgent
from agent_v2.agents.single import Budgets
from agent_v2.knowledge.backends.kg import KGBackend
from agent_v2.knowledge.backends.kg_text import KGTextBackend
from agent_v2.knowledge.backends.none import NoneBackend
from agent_v2.knowledge.interface import TOOL_SPECS, load_kg
from agent_v2.perturbation.leak_test import rename_tokens
from tests.v2.test_single_agent import (BUDGETS, CASE_ID, FakeModel, StubKnowledge, _NoExec,
                                        answer, call, make_cache, text)


def hier(script, budgets=BUDGETS, **kw):
    model = FakeModel(script)
    a = HierarchicalAgent(model, kw.pop("knowledge", StubKnowledge()), make_cache(), budgets,
                          tol=15.0, **kw)
    return a, model


def tool_names(bound):
    return {t["function"]["name"] for t in bound}


# --- delegation -------------------------------------------------------------------------

def test_orchestrator_tools_are_knowledge_delegation_and_l3_only():
    a, model = hier([text(answer(CASE_ID, ["paymentservice"]))])
    names = {s["name"] for s in a.tool_specs}
    assert names == {t["name"] for t in TOOL_SPECS} | {"ask_metrics_agent", "ask_logs_agent",
                                                       "ask_traces_agent", "verify_hypothesis"}
    assert not names & {"get_metric_evidence", "get_log_evidence", "get_trace_evidence",
                        "get_observed_topology", "get_evidence_summary"}


def test_delegation_routing_and_confirmed_answer():
    script = [
        call("ask_metrics_agent", {"question": "Which services show CPU anomalies?"}, 1),
        call("get_metric_evidence", {"entity": "paymentservice"}, 2),      # metrics agent
        text("paymentservice cpu up at t=0 (m:paymentservice:container-cpu@0)"),
        call("ask_logs_agent", {"question": "Errors in checkoutservice?"}, 3),
        text("checkoutservice: new template 'connection refused' at t=30 (log:checkoutservice:abcd1234)"),
        call("verify_hypothesis", {"service": "paymentservice"}, 4),
        text(answer(CASE_ID, ["paymentservice", "checkoutservice"])),
    ]
    a, model = hier(script)
    res = a.run()
    assert res.outcome_hint == "done" and res.output["validation"] == "confirmed"
    assert res.counters["delegations"] == {"metrics": 1, "logs": 1, "traces": 0}
    tools = [m for m in res.transcript if m["type"] == "tool"]
    first = json.loads(tools[0]["content"])
    assert first["ok"] and first["agent"] == "metrics" and "paymentservice" in first["reply"]
    # every LLM call (orchestrator and evidence agents) counts against the shared budget
    assert res.counters["llm_calls"] == 7  # 4 orchestrator + 2 metrics agent + 1 logs agent
    assert res.counters["tool_calls"] == 4  # 2 delegations + 1 evidence call + verify


def test_evidence_agent_is_restricted_to_its_modality():
    script = [
        call("ask_metrics_agent", {"question": "q"}, 1),
        call("get_log_evidence", {"entity": "checkoutservice"}, 2),   # other modality
        call("get_dependencies", {"service": "checkoutservice"}, 3),  # knowledge tool
        call("verify_hypothesis", {"service": "paymentservice"}, 4),  # L3
        text("only metrics read"),
        text(answer(CASE_ID, ["paymentservice"])),
    ]
    know = StubKnowledge()
    a, model = hier(script, knowledge=know)
    res = a.run()
    assert know.seen == []                                 # the knowledge tool never ran
    assert res.verdicts == [v for v in res.verdicts if v["by"] == "finalize"]
    log = res.counters["delegation_log"][0]
    assert log["tool_calls"] == 3                           # refused calls still count


@pytest.mark.parametrize("modality", AGENTS)
def test_each_agent_is_offered_only_its_modality_tools(modality):
    offered = {}

    class Recorder(FakeModel):
        def bind_tools(self, tools, **kw):
            names = {t["function"]["name"] for t in tools}
            offered.setdefault("calls", []).append(names)
            return super().bind_tools(tools, **kw)

    script = [call(f"ask_{modality}_agent", {"question": "q"}, 1), text("findings"),
              text(answer(CASE_ID, ["paymentservice"]))]
    model = Recorder(script)
    a = HierarchicalAgent(model, StubKnowledge(), make_cache(), BUDGETS, tol=15.0)
    a.run()
    assert set(MODALITY_TOOLS[modality]) in offered["calls"]


def test_evidence_agent_input_has_only_its_modality():
    msg = P.evidence_case_message(make_cache(), "metrics")
    body = json.loads(msg.split("\n", 1)[1])
    assert {e["modality"] for e in body["evidence"]} == {"metrics"}
    assert "evidence_only_ranking" not in body and "onset" not in json.dumps(body["entities"])


# --- shared budgets ---------------------------------------------------------------------

def test_shared_llm_budget_across_subagents_keeps_the_last_call_for_the_answer():
    b = replace(BUDGETS, max_llm_calls=5, max_subagent_llm_calls=10)

    def policy(messages):
        last = messages[-1].content if hasattr(messages[-1], "content") else ""
        sys0 = messages[0].content
        if sys0.startswith("You are an evidence analyst"):
            return call("get_metric_evidence", {"entity": "paymentservice"}, 9)
        if "Budget:" in str(last):
            return text(answer(CASE_ID, ["paymentservice"]))
        return call("ask_metrics_agent", {"question": "q"}, 1)

    a, model = hier(policy, budgets=b)
    res = a.run()
    assert res.counters["llm_calls"] <= 5
    stopped = [d for d in res.counters["delegation_log"] if d["stopped"]]
    assert stopped, "an evidence agent must be stopped by the shared budget"
    assert res.output is not None and res.output["ranking"][0]["service"] == "paymentservice"


def test_subagent_cap_forces_a_tool_free_answer():
    b = replace(BUDGETS, max_llm_calls=20, max_subagent_llm_calls=2)
    script = [call("ask_traces_agent", {"question": "q"}, 1),
              call("get_trace_evidence", {"entity": "checkoutservice"}, 2),
              call("get_observed_topology", {}, 3),     # last sub call: tools stripped
              text(answer(CASE_ID, ["paymentservice"]))]
    a, model = hier(script, budgets=b)
    res = a.run()
    log = res.counters["delegation_log"][0]
    assert log["llm_calls"] == 2 and log["tool_calls"] == 1
    assert res.output["validation"] == "confirmed"


def test_shared_tool_budget_counts_subagent_calls():
    b = replace(BUDGETS, max_tool_calls=3, max_subagent_llm_calls=6)
    script = [call("ask_metrics_agent", {"question": "q"}, 1),
              call("get_metric_evidence", {"entity": "paymentservice"}, 2),
              call("get_metric_evidence", {"entity": "checkoutservice"}, 3),
              text("sub answer"),     # the sub-agent's next call is tool-free (tool budget hit)
              text(answer(CASE_ID, ["paymentservice"]))]
    a, model = hier(script, budgets=b)
    res = a.run()
    assert res.counters["tool_calls"] == 3


# --- final node unchanged ---------------------------------------------------------------

def test_strict_json_failure_is_not_repaired():
    a, _ = hier([text(answer(CASE_ID, ["paymentservice"]) + "\nHope this helps.")])
    res = a.run()
    assert res.outcome_hint == "format_failure"


def test_one_fence_is_removed_in_the_orchestrator_too():
    a, _ = hier([text("```json\n" + answer(CASE_ID, ["paymentservice"]) + "\n```")])
    res = a.run()
    assert res.outcome_hint == "done" and res.counters["envelope"] == {"fence": 1}


def test_finalize_only_on_confirmed_loop():
    script = [text(answer(CASE_ID, ["frontend"])),            # not confirmed
              text(answer(CASE_ID, ["paymentservice"]))]
    a, _ = hier(script)
    res = a.run()
    assert res.l3_rounds == 1 and res.output["validation"] == "confirmed"


def test_without_l3_no_verify_tool_and_no_validation_paragraph():
    a, _ = hier([text(answer(CASE_ID, ["frontend"]))], with_l3=False)
    assert "verify_hypothesis" not in {s["name"] for s in a.tool_specs}
    assert "Validation." not in a.system_prompt
    assert a.run().output["validation"] == "not_run"


def test_guard_sees_subagent_inputs():
    seen = []
    script = [call("ask_logs_agent", {"question": "q"}, 1), text("findings"),
              text(answer(CASE_ID, ["paymentservice"]))]
    a, _ = hier(script, guard=seen.append)
    a.run()
    assert any(isinstance(s, str) and s.startswith("You are an evidence analyst") for s in seen)
    assert any(isinstance(s, str) and '"modality": "logs"' in s for s in seen)


def test_evidence_agents_subset():
    a, _ = hier([text(answer(CASE_ID, ["paymentservice"]))], evidence_agents=("metrics", "logs"))
    assert "ask_traces_agent" not in {s["name"] for s in a.tool_specs}
    assert "ask_traces_agent" not in a.system_prompt
    with pytest.raises(ValueError):
        hier([], evidence_agents=())


# --- prompt parity (RDS-043 extended) ---------------------------------------------------

def _backends():
    return {"kg": KGBackend("OB", executor=_NoExec()), "kg_text": KGTextBackend("OB"),
            "none": NoneBackend("OB")}


def test_orchestrator_prompts_identical_except_the_knowledge_block():
    bs = _backends()
    stripped = {n: P.orchestrator_prompt(n, b.context()).replace(
        P.knowledge_block(n, b.context()), "<K>") for n, b in bs.items()}
    stripped["rag"] = P.orchestrator_prompt("rag").replace(P.knowledge_block("rag"), "<K>")
    assert len(set(stripped.values())) == 1


def test_orchestrator_prompt_is_the_single_prompt_with_one_sentence_replaced():
    single = P.system_prompt("kg")
    orch = P.orchestrator_prompt("kg")
    assert single.replace(P.SINGLE_EVIDENCE_SENTENCE, "") == orch.replace(
        P.DELEGATION_SENTENCE.format(agents=", ".join(P.AGENT_PHRASES[a] for a in AGENTS)), "")


def test_evidence_agent_prompts_and_specs_do_not_depend_on_the_arm():
    prompts = {m: P.evidence_agent_prompt(m) for m in AGENTS}
    tokens = set(rename_tokens(load_kg("OB"), "OB")) | set(rename_tokens(load_kg("TT"), "TT"))
    for m, p in prompts.items():
        low = p.lower()
        for word in ("knowledge", "graph", "retriev", "kg", "rag"):
            assert not re.search(rf"(?<![a-z]){word}", low), (m, word)
        hit = [t for t in tokens if re.search(rf"(?<![a-z0-9]){re.escape(t.lower())}(?![a-z0-9])", low)]
        assert not hit, (m, hit)
    for m in AGENTS:
        d = P.ASK_DESCRIPTIONS[m].lower()
        assert "graph" not in d and "retriev" not in d


# --- arms config and runner -------------------------------------------------------------

def test_arms_yaml_has_the_hierarchical_arms():
    cfg = R.load_arms()
    arms = cfg["arms"]
    assert arms["A2"] == {"architecture": "hierarchical", "knowledge": "kg", "l3": True}
    assert arms["A4"] == {"architecture": "hierarchical", "knowledge": "rag", "l3": True}
    assert arms["A7"]["l3"] is False and arms["A7"]["knowledge"] == "kg"
    assert Budgets.from_dict(cfg["budgets"]).max_subagent_llm_calls >= 2


def test_prompt_hash_differs_between_architectures():
    cfg = R.load_arms()
    h1 = R.config_hashes(cfg["arms"]["A1"], "m", cfg)["prompts"]
    h2 = R.config_hashes(cfg["arms"]["A2"], "m", cfg)["prompts"]
    assert h1 != h2
