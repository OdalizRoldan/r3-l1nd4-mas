"""Option C (author's decision 2026-12-16, spec 008 RCE-011 iteration 4): the reduced case
input is the same for every LLM arm, carries no evidence and no pre-ranking, and each
architecture still reaches the removed information through its own tools. Offline."""
from __future__ import annotations

import json

import pytest

from agent_v2 import runner as R
from agent_v2.agents import prompts as P
from agent_v2.agents.evidence_tools import EVIDENCE_SPECS, EvidenceTools
from agent_v2.agents.hierarchical import MODALITY_TOOLS, HierarchicalAgent
from agent_v2.agents.single import SingleAgent
from agent_v2.baselines import simple_harness as H
from agent_v2.knowledge.backends.none import NoneBackend
from tests.v2.test_simple_harness import write_case
from tests.v2.test_single_agent import (BUDGETS, CASE_ID, FakeModel, StubKnowledge, answer,
                                        call, make_cache, text)

REMOVED = ("anomalous_entities", "evidence_only_ranking", "prerank", "onset", '"evidence"')


def _cache_with_modality_onsets() -> dict:
    c = make_cache()
    c["metrics"]["paymentservice"]["onset"] = 0
    c["logs"]["checkoutservice"]["onset"] = 45      # entity onset 30 comes from another modality
    c["traces"]["checkoutservice"]["onset"] = None
    return c


def _initial_inputs(agent) -> str:
    return "\n".join(m.content for m in agent.initial_messages())


def test_case_input_identical_for_every_llm_arm(tmp_path):
    cache = make_cache()
    single = SingleAgent(FakeModel([]), StubKnowledge(), cache, BUDGETS, tol=15.0)
    hier = HierarchicalAgent(FakeModel([]), NoneBackend("OB"), cache, BUDGETS, tol=15.0)
    b2 = H.build(FakeModel([]), cache, BUDGETS, write_case(tmp_path / "case"), True)
    cases = {a.initial_messages()[1].content for a in (single, hier, b2)}
    assert cases == {P.case_message(cache)}
    for word in REMOVED:
        assert word not in P.case_message(cache), word


def test_no_llm_arm_sees_the_pre_ranking(tmp_path):
    cache = make_cache()
    cache["prerank"][0]["service"] = "PRERANK_MARKER"
    agents = [SingleAgent(FakeModel([]), StubKnowledge(), cache, BUDGETS, tol=15.0),
              HierarchicalAgent(FakeModel([]), StubKnowledge(), cache, BUDGETS, tol=15.0),
              H.build(FakeModel([]), cache, BUDGETS, write_case(tmp_path / "case"), True)]
    for a in agents:
        assert "PRERANK_MARKER" not in _initial_inputs(a)
        assert "PRERANK_MARKER" not in json.dumps(a.tool_specs)
    assert "PRERANK_MARKER" not in json.dumps(P.evidence_summary(cache))
    for m in MODALITY_TOOLS:
        assert "PRERANK_MARKER" not in P.evidence_case_message(cache, m)


def test_single_agent_reaches_the_removed_fields_through_get_evidence_summary():
    cache = make_cache()
    t = EvidenceTools(cache, tol=15.0)
    s = t.call("get_evidence_summary", {})
    assert set(s) == {"anomalous_entities", "evidence"}
    assert {e["entity"] for e in s["anomalous_entities"]} == set(cache["anomalous_entities"])
    assert {"entity": "paymentservice", "kind": "service", "onset": 0} in s["anomalous_entities"]
    assert [e["id"] for e in s["evidence"]] == [e["id"] for e in cache["evidence"]]
    with pytest.raises(ValueError, match="no arguments"):
        t.call("get_evidence_summary", {"entity": "paymentservice"})
    assert "get_evidence_summary" in {x["name"] for x in EVIDENCE_SPECS}


def test_single_agent_prompt_points_to_the_summary_tool():
    a = SingleAgent(FakeModel([]), StubKnowledge(), make_cache(), BUDGETS, tol=15.0)
    assert "get_evidence_summary" in a.system_prompt
    assert "get_evidence_summary" in {s["name"] for s in a.tool_specs}
    res = SingleAgent(FakeModel([call("get_evidence_summary", {}),
                                 text(answer(CASE_ID, ["paymentservice"]))]),
                      StubKnowledge(), make_cache(), BUDGETS, tol=15.0).run()
    tool_msg = [m for m in res.transcript if m.get("name") == "get_evidence_summary"][0]
    assert '"anomalous_entities"' in tool_msg["content"]


def test_per_entity_tools_return_their_own_modality_onset():
    t = EvidenceTools(_cache_with_modality_onsets(), tol=15.0)
    assert t.call("get_metric_evidence", {"entity": "paymentservice"})["onset"] == 0
    assert t.call("get_log_evidence", {"entity": "checkoutservice"})["onset"] == 45
    assert t.call("get_trace_evidence", {"entity": "checkoutservice"})["onset"] is None
    # an entity without a block of that modality has no onset in it
    assert t.call("get_metric_evidence", {"entity": "checkoutservice"})["onset"] is None


def test_orchestrator_cannot_read_the_summary_but_its_agents_see_their_modality():
    a = HierarchicalAgent(FakeModel([]), StubKnowledge(), make_cache(), BUDGETS, tol=15.0)
    assert "get_evidence_summary" not in {s["name"] for s in a.tool_specs}
    assert "get_evidence_summary" not in a.system_prompt
    assert a._run_tool("get_evidence_summary", {}, [])["ok"] is False
    for m, tools in MODALITY_TOOLS.items():
        assert "get_evidence_summary" not in tools
        body = json.loads(P.evidence_case_message(make_cache(), m).split("\n", 1)[1])
        assert all(e["modality"] == m for e in body["evidence"])


def test_evidence_agent_cannot_call_the_summary():
    script = [call("ask_metrics_agent", {"question": "Anomalous services?"}, 1),
              call("get_evidence_summary", {}, 2),                 # inside the metrics agent
              text("paymentservice cpu up at t=0"),
              text(answer(CASE_ID, ["paymentservice"]))]
    a = HierarchicalAgent(FakeModel(script), StubKnowledge(), make_cache(), BUDGETS, tol=15.0)
    res = a.run()
    assert res.output["ranking"][0]["service"] == "paymentservice"
    assert res.counters["delegation_log"][0]["tool_calls"] == 1


def test_b2_reaches_the_case_summary_without_an_entity(tmp_path):
    cache = make_cache()
    t = H.build(FakeModel([]), cache, BUDGETS, write_case(tmp_path / "case"), True).tools
    assert t.call("get_l0_summary", {}) == P.evidence_summary(cache) \
        == EvidenceTools(cache, tol=0.0).call("get_evidence_summary", {})
    with pytest.raises(ValueError, match="unexpected arguments"):
        t.call("get_l0_summary", {"entiti": "x"})
    spec = [s for s in H.L0_SPECS if s["name"] == "get_l0_summary"][0]
    assert spec["parameters"]["required"] == []


def test_prompt_hash_covers_the_case_input_and_the_evidence_tools(monkeypatch):
    arm = {"architecture": "single", "knowledge": "kg", "l3": True}
    h = R.config_hashes(arm, "m", {"arms": {}})["prompts"]
    monkeypatch.setattr(P, "CASE_INPUT_KEYS", P.CASE_INPUT_KEYS + ("evidence",))
    assert R.config_hashes(arm, "m", {"arms": {}})["prompts"] != h
