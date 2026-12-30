"""Single-agent graph, budgets, finalize-only-on-confirmed, runner and prompt parity
(spec 007 RDS-053, RDS-054, RDS-050, RDS-064, RDS-043). Offline: a scripted fake chat model."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from agent_v2 import runner as R
from agent_v2.agents import prompts as P
from agent_v2.agents.evidence_tools import EVIDENCE_SPECS, VERIFY_SPEC
from agent_v2.agents.single import Budgets, LeakGateError, SingleAgent
from agent_v2.evidence.entities import CANDIDATES, SLI
from agent_v2.knowledge.backends.kg import KGBackend
from agent_v2.knowledge.backends.kg_text import KGTextBackend
from agent_v2.knowledge.backends.none import NoneBackend
from agent_v2.knowledge.interface import TOOL_SPECS, KnowledgeBackend, ToolResult, load_kg
from agent_v2.perturbation.leak_test import rename_tokens

BUDGETS = Budgets(max_llm_calls=8, max_tool_calls=10, max_input_tokens=10**6,
                  max_output_tokens=10**6, max_wall_clock_s=10**6, max_l3_rounds=2)
CASE_ID = "cTEST000001"


def make_cache(case_id: str = CASE_ID, extra_template: str = "connection refused") -> dict:
    """Synthetic OB cache: frontend -> checkoutservice -> paymentservice; payment first."""
    onsets = {"paymentservice": 0, "checkoutservice": 30, "frontend": 32}
    ents = {c: {"kind": "service", "onset": onsets.get(c)} for c in CANDIDATES["OB"]}
    ents["redis"] = {"kind": "datastore", "onset": None}
    edge = {"src": "checkoutservice", "dst": "paymentservice", "count_normal": 100,
            "count_anomalous": 0, "disappeared": True, "p50_normal": 1.0, "p50_anomalous": None,
            "p99_normal": 2.0, "p99_anomalous": None, "p99_ratio": None}
    return {
        "case_id": case_id, "system": "OB", "variant": "main",
        "window": {"w_n": 600, "w_a": 600, "anchor": 0, "time_unit": "s"},
        "candidates": sorted(CANDIDATES["OB"]), "sli": SLI["OB"],
        "availability": {"logs": True, "traces": True, "trace_error_rate": True},
        "entities": ents,
        "anomalous_entities": sorted(onsets), "anomalous_candidates": sorted(onsets),
        "metrics": {"paymentservice": {"series": [{"metric": "container-cpu", "direction": "up",
                                                   "first_crossing": 0, "max_abs_z": 50.0,
                                                   "median_normal": 1, "median_anomalous": 9,
                                                   "appeared": False}]}},
        "logs": {"checkoutservice": {"templates": [{"id": "abcd1234", "template": extra_template,
                                                    "count_normal": 0, "count_anomalous": 40,
                                                    "first_crossing": 30, "max_abs_z": 9.0,
                                                    "new": True, "error_keyword": True}]}},
        "traces": {"checkoutservice": {"edges": [edge]}},
        "g_obs": {"strict": [["frontend", "checkoutservice"], ["checkoutservice", "paymentservice"]],
                  "extended": []},
        "prerank": [{"service": "checkoutservice", "score": 1.0, "onset": 30, "rank": 1},
                    {"service": "paymentservice", "score": 0.9, "onset": 0, "rank": 2}],
        "evidence": [{"id": "m:paymentservice:container-cpu@0", "entity": "paymentservice",
                      "modality": "metrics", "max_abs_z": 50.0},
                     {"id": "log:checkoutservice:abcd1234", "entity": "checkoutservice",
                      "modality": "logs", "template": extra_template}],
    }


def answer(case_id: str, ranking: list[str], status: str = "incident") -> str:
    return json.dumps({"case_id": case_id, "status": status,
                       "ranking": [{"service": s, "score": 1.0 - i / 10} for i, s in enumerate(ranking)],
                       "rejected": [], "claimed_edges": [["checkoutservice", "paymentservice"]],
                       "affected_services": ranking, "evidence_ids": [], "validation": "not_run"})


def call(name: str, args: dict, i: int = 0) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"t{i}"}],
                     usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110})


def text(t: str) -> AIMessage:
    return AIMessage(content=t, usage_metadata={"input_tokens": 100, "output_tokens": 10,
                                                "total_tokens": 110})


class FakeModel:
    """Scripted chat model: a list of replies, or a policy(messages) -> AIMessage."""

    def __init__(self, script):
        self.script = script
        self.calls: list[dict] = []
        self.bound_tools: list = []

    def bind_tools(self, tools, **kw):
        self.bound_tools = tools
        outer = self

        class Bound:
            def invoke(self, messages):
                return outer._next(messages, tools=True)
        return Bound()

    def invoke(self, messages):
        return self._next(messages, tools=False)

    def _next(self, messages, tools):
        self.calls.append({"n_messages": len(messages), "tools": tools,
                           "last": getattr(messages[-1], "content", "")})
        if callable(self.script):
            return self.script(messages)
        return self.script.pop(0)


class StubKnowledge(KnowledgeBackend):
    name = "kg"

    def __init__(self):
        super().__init__("OB")
        self.seen = []

    def tool_specs(self):
        return TOOL_SPECS

    def call(self, tool, args):
        self.seen.append((tool, args))
        return ToolResult(tool, args, True, lines=["paymentservice -> (none)"], refs=["q"])


def agent(script, knowledge=None, budgets=BUDGETS, with_l3=True, guard=None, cache=None, clock=None):
    kw = {"clock": clock} if clock else {}
    return SingleAgent(FakeModel(script), knowledge or StubKnowledge(), cache or make_cache(),
                       budgets, tol=15.0, with_l3=with_l3, guard=guard, **kw)


# --- routing and finalize --------------------------------------------------------------

def test_tool_routing_and_confirmed_answer():
    k = StubKnowledge()
    a = agent([call("get_dependencies", {"service": "paymentservice"}, 0),
               call("get_metric_evidence", {"entity": "paymentservice"}, 1),
               call("verify_hypothesis", {"service": "paymentservice"}, 2),
               text(answer(CASE_ID, ["paymentservice", "checkoutservice"]))], knowledge=k)
    r = a.run()
    assert r.outcome_hint == "done" and r.output["validation"] == "confirmed"
    assert k.seen == [("get_dependencies", {"service": "paymentservice"})]
    assert r.counters["tool_calls"] == 3 and r.counters["llm_calls"] == 4
    assert [v["by"] for v in r.verdicts] == ["agent", "finalize"]
    tool_msgs = [m for m in r.transcript if m["type"] == "tool"]
    assert json.loads(tool_msgs[1]["content"])["result"]["series"][0]["metric"] == "container-cpu"
    assert {t["function"]["name"] for t in a.model.bound_tools} == \
        {s["name"] for s in TOOL_SPECS + EVIDENCE_SPECS + [VERIFY_SPEC]}


def test_unknown_entity_is_an_error_result_not_a_crash():
    r = agent([call("get_log_evidence", {"entity": "CheckoutService"}),
               text(answer(CASE_ID, ["paymentservice"]))]).run()
    err = json.loads([m for m in r.transcript if m["type"] == "tool"][0]["content"])
    assert err["ok"] is False and "unknown entity" in err["error"]


def test_finalize_only_on_confirmed_loops_then_accepts():
    a = agent([text(answer(CASE_ID, ["checkoutservice"])),        # REJECTED by L3
               text(answer(CASE_ID, ["paymentservice"]))])        # CONFIRMED
    r = a.run()
    assert r.output["validation"] == "confirmed" and r.l3_rounds == 1
    assert r.output["ranking"][0]["service"] == "paymentservice"
    assert "was not confirmed" in a.model.calls[1]["last"]
    assert r.verdicts[0]["status"] == "REJECTED"


def test_unconfirmed_after_l3_rounds_exhausted():
    r = agent([text(answer(CASE_ID, ["checkoutservice"]))] * 3).run()
    assert r.output["validation"] == "unconfirmed" and r.l3_rounds == 3
    assert r.output["ranking"][0]["service"] == "checkoutservice"


def test_no_l3_round_when_no_candidate_is_confirmable():
    # Entry service without anomaly: every non-entry hypothesis is INCONCLUSIVE at best, so a
    # round cannot reach confirmation; the first valid answer is kept, unconfirmed.
    cache = make_cache()
    cache["anomalous_entities"] = cache["anomalous_candidates"] = ["checkoutservice",
                                                                   "paymentservice"]
    cache["entities"]["frontend"]["onset"] = None
    a = agent([text(answer(CASE_ID, ["paymentservice"]))], cache=cache)
    r = a.run()
    assert r.output["validation"] == "unconfirmed" and r.l3_rounds == 0
    assert r.verdicts[-1]["status"] == "INCONCLUSIVE" and len(a.model.calls) == 1


def test_not_confirmed_note_advice_depends_on_status():
    a = agent([text(answer(CASE_ID, ["checkoutservice"])),        # REJECTED by L3
               text(answer(CASE_ID, ["paymentservice"]))])
    a.run()
    assert P.ADVICE_REJECTED in a.model.calls[1]["last"]


def test_no_l3_accepts_first_valid_answer():
    a = agent([text(answer(CASE_ID, ["checkoutservice"]))], with_l3=False)
    r = a.run()
    assert r.output["validation"] == "not_run" and r.verdicts == []
    assert "verify_hypothesis" not in {t["function"]["name"] for t in a.model.bound_tools}
    assert "Validation." not in a.system_prompt


def test_abstain_is_not_validated():
    r = agent([text(answer(CASE_ID, [], status="abstain"))]).run()
    assert r.output["status"] == "abstain" and r.output["validation"] == "not_run"


# --- strict output (RDS-050) -----------------------------------------------------------

@pytest.mark.parametrize("reply", [
    answer(CASE_ID, ["paymentservice"]) + "\nHope this helps.",          # text after the JSON
    "```json\n" + answer(CASE_ID, ["paymentservice"]) + "\n```\nDone.",  # text after a fence
    "```json\n" + answer(CASE_ID, ["paymentservice"])[:-1] + "\n```",  # broken JSON in a fence
    "Here is my answer: " + answer(CASE_ID, ["paymentservice"])[:-1],  # prose + broken JSON
    "I think it is paymentservice.",                                   # no JSON at all
    answer(CASE_ID, ["CheckoutService"]),                              # not canonical
    answer(CASE_ID, ["redis"]),                                        # datastore
    answer("cOTHER", ["paymentservice"]),                              # wrong case id
])
def test_format_failures_are_never_repaired(reply):
    a = agent([text(reply)])
    r = a.run()
    assert r.outcome_hint == "format_failure" and r.errors
    assert len(a.model.calls) == 1          # the model is not asked to fix its output
    assert R.classify(r, "OB", CASE_ID).outcome == "format_failure"


@pytest.mark.parametrize("reply,kind", [
    ("```json\n" + answer(CASE_ID, ["paymentservice"]) + "\n```", "fence"),
    ("```\n" + answer(CASE_ID, ["paymentservice"]) + "\n```", "fence"),
    ("\n\n```JSON\n" + answer(CASE_ID, ["paymentservice"]) + "\n```\n", "fence"),
    ("The emailservice is the cause:\n- earliest onset {t=0}\n\n"
     + answer(CASE_ID, ["paymentservice"]), "prose"),
    ("Reasoning first.\n```json\n" + answer(CASE_ID, ["paymentservice"]) + "\n```", "prose+fence"),
])
def test_envelope_around_the_final_json_is_removed(reply, kind):
    """Envelope rule (author's decisions 2026-12-28/29): same for every model and arm."""
    a = agent([text(reply)])
    r = a.run()
    assert r.outcome_hint == "done" and r.output["validation"] == "confirmed"
    assert r.counters["envelope"] == {kind: 1}
    assert len(a.model.calls) == 1


def test_bare_reply_counts_no_fence():
    r = agent([text(answer(CASE_ID, ["paymentservice"]))]).run()
    assert "envelope" not in r.counters


# --- budgets (RDS-054) -----------------------------------------------------------------

def test_llm_budget_forces_a_tool_free_last_call():
    b = Budgets(3, 10, 10**6, 10**6, 10**6, 2)
    script = [call("get_observed_topology", {}, i) for i in range(2)] + \
             [text(answer(CASE_ID, ["paymentservice"]))]
    a = agent(script, budgets=b)
    r = a.run()
    assert r.output["validation"] == "confirmed"
    assert [c["tools"] for c in a.model.calls] == [True, True, False]
    assert a.model.calls[-1]["last"] == P.BUDGET_NOTE


def test_tool_budget_blocks_extra_calls():
    b = Budgets(10, 1, 10**6, 10**6, 10**6, 2)
    a = agent([AIMessage(content="", tool_calls=[
                   {"name": "get_observed_topology", "args": {}, "id": "a"},
                   {"name": "get_observed_topology", "args": {}, "id": "b"}]),
               text(answer(CASE_ID, ["paymentservice"]))], budgets=b)
    r = a.run()
    assert r.counters["tool_calls"] == 1
    tool_msgs = [m for m in r.transcript if m["type"] == "tool"]
    assert "tool budget exhausted" in tool_msgs[1]["content"]
    assert a.model.calls[-1]["tools"] is False


def test_token_budget_without_answer_is_an_error():
    b = Budgets(10, 10, 150, 10**6, 10**6, 2)
    r = agent([call("get_observed_topology", {}, i) for i in range(5)], budgets=b).run()
    assert r.output is None and r.outcome_hint == "budget_exhausted"
    assert any("input tokens" in e for e in r.errors)
    assert R.classify(r, "OB", CASE_ID).outcome == "error"


def test_budget_exhaustion_keeps_last_valid_ranking_unconfirmed():
    b = Budgets(2, 10, 10**6, 10**6, 10**6, 5)
    r = agent([text(answer(CASE_ID, ["checkoutservice"])),
               text(answer(CASE_ID, ["checkoutservice"]))], budgets=b).run()
    assert r.output["validation"] == "unconfirmed"
    assert R.classify(r, "OB", CASE_ID).outcome == "scored"


def test_wall_clock_budget():
    t = iter(range(0, 10**6, 100))
    b = Budgets(10, 10, 10**6, 10**6, 150, 2)
    r = agent([call("get_observed_topology", {}, i) for i in range(5)], budgets=b,
              clock=lambda: next(t)).run()
    assert any("wall clock" in e for e in r.errors)


# --- leak gate (RDS-064) ---------------------------------------------------------------

def test_guard_sees_every_model_input_and_can_stop_the_case():
    seen = []
    agent([call("get_observed_topology", {}),
           text(answer(CASE_ID, ["paymentservice"]))], guard=seen.append).run()
    assert P.SYSTEM_TEMPLATE.split("\n")[0] in seen[0] and "Case input" in seen[1]
    assert any('"edges"' in s for s in seen)

    def guard(obj):
        if "SECRET" in str(obj):
            raise LeakGateError("hit")
    with pytest.raises(LeakGateError):
        agent([text("{}")], guard=guard, cache=make_cache(extra_template="SECRET")).run()


def _row(case_id="c3"):
    return {"case_id": case_id, "dataset": "RE2", "system": "OB", "service": "paymentservice",
            "fault": "cpu", "rep": "1", "split": "dev"}


def _cfg():
    return {"budgets": BUDGETS.__dict__, "l3": {"tol_s": 15, "g_variant": "strict"}}


class FakeProvider:
    def __init__(self, model):
        self.model = model

    def chat_model(self):
        return self.model


def test_runner_leak_gate_blocks_case_label(tmp_path):
    row = _row()
    key = "RE2-OB/paymentservice_cpu/1"
    cache = make_cache(row["case_id"], extra_template=f"loaded {key} ok")
    (tmp_path / f"{row['case_id']}.json").write_text(json.dumps(cache))
    model = FakeModel([text(answer(row["case_id"], ["paymentservice"]))])
    rec, _ = R.run_case(row, {"knowledge": "none", "l3": True}, _cfg(), FakeProvider(model),
                        tmp_path / "data", tmp_path, {}, {})
    assert rec["outcome"] == "error" and rec["errors"][0].startswith("leak gate")
    assert model.calls == []                 # the model never saw the case


def test_runner_refuses_test_split_and_unknown_perturbations():
    with pytest.raises(SystemExit):
        R.select_cases([_row()], "test", None, "RE2", None, None, allow_test=False)
    with pytest.raises(SystemExit):
        R.main(["--arm", "A1", "--model", "gpt-oss-120b", "--run-id", "x",
                "--perturbation", "plausible"])


def test_runner_is_resumable(tmp_path, monkeypatch):
    rows = [r for r in R.read_cases() if r["split"] == "dev" and r["system"] == "OB"][:2]
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    for r in rows:
        (cache_dir / f"{r['case_id']}.json").write_text(json.dumps(make_cache(r["case_id"])))

    def policy(messages):
        cid = re.search(r'"case_id": "(c[0-9a-f]+)"', messages[1].content).group(1)
        return text(answer(cid, ["paymentservice"]))
    model = FakeModel(policy)
    import agent_v2.providers.base as pb

    class Prov(FakeProvider):
        spec = type("S", (), {"provider": "openai_compat"})()

        def describe(self):
            return {"name": "fake"}
    monkeypatch.setattr(pb, "make_provider", lambda name: Prov(model))
    args = ["--arm", "dev-single-none", "--model", "fake", "--system", "OB", "--limit", "2",
            "--run-id", "t", "--runs-dir", str(tmp_path / "runs"), "--cache-dir", str(cache_dir)]
    R.main(args)
    assert len(model.calls) == 2
    R.main(args)                               # resumed: nothing new
    assert len(model.calls) == 2
    lines = (tmp_path / "runs/t/cases.jsonl").read_text().splitlines()
    assert len(lines) == 2 and all(json.loads(l)["outcome"] == "scored" for l in lines)
    summary = json.loads((tmp_path / "runs/t/summary.json").read_text())
    assert summary["primary"]["n_cases"] == 2
    R.main(args + ["--fresh"])
    assert len(model.calls) == 4
    R.main(args + ["--fresh", "--workers", "2"])  # concurrent cases: same records
    assert len(model.calls) == 6
    lines = (tmp_path / "runs/t/cases.jsonl").read_text().splitlines()
    assert sorted(json.loads(l)["case_id"] for l in lines) == sorted(r["case_id"] for r in rows)


# --- prompt parity (RDS-043) -----------------------------------------------------------

class _NoExec:
    def run(self, *a, **k):
        raise AssertionError("no query expected")


def _backends():
    from agent_v2.knowledge.backends.rag import RAGBackend
    from tests.v2.test_rag_backend import FakeEmbedder, _toy_index
    return {"kg": KGBackend("OB", executor=_NoExec()),
            "rag": RAGBackend("OB", embedder=FakeEmbedder(), index=_toy_index()),
            "kg_text": KGTextBackend("OB"), "none": NoneBackend("OB")}


def test_prompts_identical_except_the_knowledge_block():
    bs = _backends()
    prompts = {n: P.system_prompt(n, b.context()) for n, b in bs.items()}
    stripped = {n: p.replace(P.knowledge_block(n, bs[n].context()), "<K>")
                for n, p in prompts.items()}
    assert len(set(stripped.values())) == 1
    assert prompts["kg"] == prompts["rag"]
    assert bs["kg_text"].context() and bs["kg_text"].context() in prompts["kg_text"]


def test_tool_schemas_identical_across_backends():
    bs = _backends()
    assert bs["kg"].tool_specs() == bs["rag"].tool_specs() == TOOL_SPECS
    assert bs["none"].tool_specs() == [] and bs["kg_text"].tool_specs() == []
    tools = {n: [s["name"] for s in SingleAgent(FakeModel([]), b, make_cache(), BUDGETS, 15.0).tool_specs]
             for n, b in bs.items()}
    ev = [s["name"] for s in EVIDENCE_SPECS + [VERIFY_SPEC]]
    assert all(t[-len(ev):] == ev for t in tools.values())


def test_prompts_name_no_system_backend_or_service():
    tokens = set(rename_tokens(load_kg("OB"), "OB")) | set(rename_tokens(load_kg("TT"), "TT"))
    tokens |= {"memgraph", "cypher", "neo4j", "rag", "kg", "vector", "embedding",
               "retrieval", "knowledge graph", "online boutique", "train ticket", "sock shop"}
    texts = [P.SYSTEM_TEMPLATE, P.KNOWLEDGE_TOOLS, P.KNOWLEDGE_TEXT, P.KNOWLEDGE_NONE,
             P.BUDGET_NOTE, P.NOT_CONFIRMED_NOTE, P.ADVICE_REJECTED, P.ADVICE_INCONCLUSIVE] + \
        [s["description"] for s in EVIDENCE_SPECS + [VERIFY_SPEC]]
    for t in texts:
        low = t.lower()
        hit = [k for k in tokens
               if re.search(rf"(?<![a-z0-9]){re.escape(k.lower())}(?![a-z0-9])", low)]
        assert not hit, f"{hit} in {t[:60]!r}"


def test_case_message_carries_contract_inputs_only():
    msg = P.case_message(make_cache())
    body = json.loads(msg.split("\n", 1)[1])
    # Option C (2026-12-16): reduced input, no evidence, onsets, anomalous set or pre-ranking.
    assert list(body) == list(P.CASE_INPUT_KEYS) == [
        "case_id", "time_0", "window_s", "candidates", "entry_service", "entities",
        "availability"]
    assert body["candidates"] == sorted(CANDIDATES["OB"])
    assert {"name": "redis", "kind": "datastore", "candidate": False} in body["entities"]
    assert all(set(e) == {"name", "kind", "candidate"} for e in body["entities"])
    for word in ("onset", "evidence", "anomalous_entities", "prerank", "ranking", "score"):
        assert word not in msg, word

