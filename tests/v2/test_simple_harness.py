"""Simple-harness baseline B2 (spec 007 FR14, RDS-061). Offline: scripted fake chat model and
synthetic raw tables in a temporary case directory."""
from __future__ import annotations

import json
import re

import pytest

from agent_v2 import runner as R
from agent_v2.agents import prompts as P
from agent_v2.baselines import simple_harness as H
from agent_v2.knowledge.interface import TOOL_SPECS, load_kg
from agent_v2.perturbation.leak_test import rename_tokens
from tests.v2.test_single_agent import (BUDGETS, CASE_ID, FakeModel, FakeProvider, _cfg, _row,
                                        answer, call, make_cache, text)

T0 = 1_700_000_000


def write_case(d, t0=T0):
    """Raw tables around t0: paymentservice cpu jumps at +0 s, its logs turn to errors."""
    d.mkdir(parents=True, exist_ok=True)
    (d / "inject_time.txt").write_text(str(t0))
    rows = ["time,paymentservice_cpu,paymentservice_mem,checkoutservice_cpu"]
    for t in range(-900, 900, 30):
        rows.append(f"{t0 + t},{9.0 if t >= 0 else 1.0},5.0,2.0")
    (d / "metrics.csv").write_text("\n".join(rows) + "\n")
    logs = ["time,timestamp,container_name,message"]
    for t in range(-600, 600, 10):
        msg = "connection refused" if t >= 0 else "payment ok"
        logs.append(f"x,{(t0 + t) * 10**9},paymentservice,{msg}")
    logs.append(f"x,{(t0 - 5000) * 10**9},paymentservice,outside the window")
    (d / "logs.csv").write_text("\n".join(logs) + "\n")
    tr = ["spanID,parentSpanID,serviceName,operationName,startTime,duration,statusCode"]
    for i, t in enumerate(range(-600, 600, 20)):
        dur = 900 if t >= 0 else 100
        tr.append(f"c{i},,checkoutservice,PlaceOrder,{(t0 + t) * 10**6},{dur + 50},0")
        tr.append(f"p{i},c{i},paymentservice,Charge,{(t0 + t) * 10**6},{dur},"
                  f"{'2' if t >= 0 else '0'}")
    (d / "traces.csv").write_text("\n".join(tr) + "\n")
    return d


def harness(script, tmp_path=None, raw=True, cache=None, guard=None, budgets=BUDGETS):
    cache = cache or make_cache()
    case_dir = write_case(tmp_path / "case") if raw else None
    return H.build(FakeModel(script), cache, budgets, case_dir, raw, guard=guard)


# --- tools -----------------------------------------------------------------------------

def test_tool_set_has_no_knowledge_or_l3_tools(tmp_path):
    h = harness([], tmp_path)
    names = [s["name"] for s in h.tool_specs]
    assert names == ["list_services", "get_l0_summary", "query_metrics", "query_logs",
                     "query_traces"]
    assert not {s["name"] for s in TOOL_SPECS} & set(names)
    assert "verify_hypothesis" not in names
    assert [t["function"]["name"] for t in h.model.bound_tools] == names
    l0_only = harness([], raw=False)
    assert [s["name"] for s in l0_only.tool_specs] == ["list_services", "get_l0_summary"]


def test_list_services_and_l0_summary(tmp_path):
    t = harness([], tmp_path).tools
    ls = t.call("list_services", {})
    assert "paymentservice" in ls["candidates"] and ls["entry_service"] == "frontend"
    assert ls["other_entities"] == [{"name": "redis", "kind": "datastore"}]
    s = t.call("get_l0_summary", {"entity": "checkoutservice"})
    assert s["onset"] == 30 and s["log_templates"][0]["id"] == "abcd1234"
    assert s["trace_edges"][0]["dst"] == "paymentservice"
    with pytest.raises(ValueError, match="unknown entity"):
        t.call("get_l0_summary", {"entity": "PaymentService"})


def test_query_metrics_is_windowed_and_relative(tmp_path):
    r = harness([], tmp_path).tools.call("query_metrics", {"entity": "paymentservice"})
    assert r["n_series"] == 2 and [s["series"] for s in r["series_stats"]] == ["cpu", "mem"]
    cpu = r["series_stats"][0]
    assert cpu["normal"]["mean"] == 1.0 and cpu["anomalous"]["mean"] == 9.0
    ts = [b["t"] for b in cpu["bins"]]
    assert ts[0] == -600 and ts[-1] == 540           # window only, seconds from time 0
    assert str(T0) not in json.dumps(r)              # no absolute timestamps
    r = harness([], tmp_path).tools.call("query_metrics", {"entity": "paymentservice",
                                                           "contains": "MEM"})
    assert [s["series"] for s in r["series_stats"]] == ["mem"]


def test_query_logs_counts_and_messages(tmp_path):
    t = harness([], tmp_path).tools
    r = t.call("query_logs", {"entity": "paymentservice"})
    assert r["line_counts"] == {"normal": 60, "anomalous": 60}
    assert r["messages"] == [{"message": "connection refused", "count": 60, "first_t": 0.0}]
    r = t.call("query_logs", {"entity": "paymentservice", "window": "normal", "limit": 999})
    assert r["messages"][0]["message"] == "payment ok"
    assert "outside the window" not in json.dumps(r)
    with pytest.raises(ValueError):
        t.call("query_logs", {"entity": "paymentservice", "limit": 0})


def test_query_traces_groups_callers_and_callees(tmp_path):
    t = harness([], tmp_path).tools
    pay = t.call("query_traces", {"entity": "paymentservice"})
    inc = pay["incoming"][0]
    assert inc["caller"] == "checkoutservice" and inc["operation"] == "Charge"
    assert inc["normal"]["p50_us"] == 100 and inc["anomalous"]["p50_us"] == 900
    assert inc["normal"]["non_ok"] == 0 and inc["anomalous"]["non_ok"] == 30
    chk = t.call("query_traces", {"entity": "checkoutservice"})
    assert chk["incoming"][0]["caller"] == "(root)"
    assert chk["outgoing"][0]["callee"] == "paymentservice"


def test_missing_raw_table_is_reported_not_crashed(tmp_path):
    h = harness([], tmp_path)
    (tmp_path / "case" / "logs.csv").unlink()
    assert h.tools.call("query_logs", {"entity": "paymentservice"})["available"] is False


def test_raw_tables_require_the_case_directory(tmp_path):
    with pytest.raises(FileNotFoundError):
        H.build(FakeModel([]), make_cache(), BUDGETS, tmp_path / "nope", True)


# --- loop ------------------------------------------------------------------------------

def test_loop_answers_without_l3(tmp_path):
    h = harness([call("query_metrics", {"entity": "paymentservice"}, 0),
                 call("query_logs", {"entity": "paymentservice"}, 1),
                 text(answer(CASE_ID, ["paymentservice", "checkoutservice"]))], tmp_path)
    res = h.run()
    assert res.outcome_hint == "done" and res.output["validation"] == "not_run"
    assert res.output["ranking"][0]["service"] == "paymentservice"
    assert res.verdicts == [] and res.l3_rounds == 0
    assert res.counters["llm_calls"] == 3 and res.counters["tool_calls"] == 2
    assert res.counters["input_tokens"] == 300 and res.counters["output_tokens"] == 30
    tool_msgs = [m for m in res.transcript if m["type"] == "tool"]
    assert all(json.loads(m["content"])["ok"] for m in tool_msgs)


def test_tool_errors_are_results(tmp_path):
    res = harness([call("verify_hypothesis", {"service": "paymentservice"}),
                   call("query_traces", {"entity": "nobody"}, 1),
                   text(answer(CASE_ID, ["paymentservice"]))], tmp_path).run()
    errs = [json.loads(m["content"]) for m in res.transcript if m["type"] == "tool"]
    assert [e["ok"] for e in errs] == [False, False]
    assert "not available" in errs[0]["error"] and res.output is not None


def test_format_failure_is_not_repaired(tmp_path):
    res = harness([text(answer(CASE_ID, ["paymentservice"]) + "\nHope this helps.")],
                  tmp_path).run()
    assert res.outcome_hint == "format_failure" and res.output is None


def test_one_fence_is_removed_like_the_other_arms(tmp_path):
    res = harness([text("```json\n" + answer(CASE_ID, ["paymentservice"]) + "\n```")],
                  tmp_path).run()
    assert res.outcome_hint == "done" and res.counters["envelope"] == {"fence": 1}


def test_same_budget_rules_as_single_agent(tmp_path):
    from agent_v2.agents.single import Budgets
    b = Budgets(max_llm_calls=3, max_tool_calls=10, max_input_tokens=10**6,
                max_output_tokens=10**6, max_wall_clock_s=10**6, max_l3_rounds=2)
    m = [call("list_services", {}, 0), call("list_services", {}, 1),
         text(answer(CASE_ID, ["paymentservice"]))]
    h = harness(m, tmp_path, budgets=b)
    res = h.run()
    assert h.model.calls[-1]["tools"] is False and P.BUDGET_NOTE in h.model.calls[-1]["last"]
    assert res.output is not None and res.counters["llm_calls"] == 3


def test_guard_sees_raw_tool_results(tmp_path):
    seen = []
    harness([call("query_logs", {"entity": "paymentservice"}),
             text(answer(CASE_ID, ["paymentservice"]))], tmp_path, guard=seen.append).run()
    assert seen[0] == H.system_prompt(True) and "Case input" in seen[1]
    assert any("connection refused" in str(s) for s in seen)


# --- prompt ----------------------------------------------------------------------------

def test_prompt_is_minimal_and_shares_the_answer_contract():
    p = H.system_prompt(True)
    single = P.system_prompt("none", with_l3=False)
    assert p.endswith(single[single.index("Answer."):])
    assert "Validation." not in p and "Structural knowledge" not in p
    assert "raw metrics" not in H.system_prompt(False)
    assert len(p) < len(P.system_prompt("kg", with_l3=True))


def test_prompt_and_tools_name_no_system_backend_or_service():
    tokens = set(rename_tokens(load_kg("OB"), "OB")) | set(rename_tokens(load_kg("TT"), "TT"))
    tokens |= {"memgraph", "cypher", "neo4j", "rag", "kg", "vector", "embedding",
               "retrieval", "knowledge graph", "online boutique", "train ticket", "sock shop",
               "rcaeval"}
    texts = [H.system_prompt(True), H.system_prompt(False)] + \
        [json.dumps(s) for s in H.L0_SPECS + H.RAW_SPECS]
    for t in texts:
        low = t.lower()
        hit = [k for k in tokens
               if re.search(rf"(?<![a-z0-9]){re.escape(k.lower())}(?![a-z0-9])", low)]
        assert not hit, f"{hit} in {t[:60]!r}"


# --- runner ----------------------------------------------------------------------------

def test_b2_arm_is_registered():
    arm = R.load_arms()["arms"]["B2"]
    assert arm == {"architecture": "simple_harness", "knowledge": "none", "l3": False,
                   "raw_tables": True}


def test_runner_runs_b2_and_hashes_its_prompt(tmp_path):
    row = _row()
    data = tmp_path / "data"
    write_case(data / "RE2-OB" / "paymentservice_cpu" / "1")
    (tmp_path / f"{row['case_id']}.json").write_text(json.dumps(make_cache(row["case_id"])))
    model = FakeModel([call("query_traces", {"entity": "paymentservice"}),
                       text(answer(row["case_id"], ["paymentservice"]))])
    arm = R.load_arms()["arms"]["B2"]
    rec, transcript = R.run_case(row, arm, _cfg(), FakeProvider(model), data, tmp_path, {}, {})
    assert rec["outcome"] == "scored" and rec["ranking"][0] == "paymentservice"
    assert rec["leak_gate"]["label_scans"] == 4 and rec["output"]["validation"] == "not_run"
    assert all("paymentservice_cpu/1" not in json.dumps(m) for m in transcript)
    h_b2 = R.config_hashes(arm, "m", {"arms": {}})["prompts"]
    h_a1 = R.config_hashes({"architecture": "single", "knowledge": "kg", "l3": True}, "m",
                           {"arms": {}})["prompts"]
    assert h_b2 != h_a1


def test_runner_b2_without_raw_tables_is_an_error(tmp_path):
    row = _row()
    (tmp_path / f"{row['case_id']}.json").write_text(json.dumps(make_cache(row["case_id"])))
    model = FakeModel([text(answer(row["case_id"], ["paymentservice"]))])
    rec, _ = R.run_case(row, R.load_arms()["arms"]["B2"], _cfg(), FakeProvider(model),
                        tmp_path / "missing", tmp_path, {}, {})
    assert rec["outcome"] == "error" and "case directory" in rec["errors"][0]
    assert model.calls == []
