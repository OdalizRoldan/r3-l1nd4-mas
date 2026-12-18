"""L3 fallback mode for cases without traces (spec 008 RCE-041; spec 007 plan §7).

Offline: synthetic caches and topologies, the versioned KG exports, and a scripted fake
chat model for the runner path. No LLM, no Memgraph.
"""
from __future__ import annotations

import copy
import json
import shutil
import tempfile
from pathlib import Path

import pytest

from agent_v2 import runner as R
from agent_v2.agents.evidence_tools import (EVIDENCE_SPECS, VERIFY_SPEC, VERIFY_SPEC_FALLBACK,
                                            EvidenceTools)
from agent_v2.data.rcaeval import discover_cases
from agent_v2.evidence import cache as C
from agent_v2.evidence.entities import CANDIDATES, SLI
from agent_v2.evidence.no_traces import VIEW, drop_traces
from agent_v2.knowledge.interface import load_kg
from agent_v2.validation.consistency import (CONFIRMED, DECLARED, FALLBACK, INCONCLUSIVE,
                                             NO_TOPOLOGY, OBSERVED, REJECTED, TRACE, a8b_ranking,
                                             check, check_cached, declared_edges,
                                             declared_edges_for, select_mode)
from tests.v2.test_evidence_l0 import T_INJ, LogsTest, TracesTest, log_frame, metrics_frame, trace_frame
from tests.v2.test_single_agent import FakeModel, FakeProvider, _cfg, answer, call, text

TOL = 15
# Declared topology of a toy system: fe -> co -> pay ; fe -> cart -> db ; fe -> cur
DECL = [["cart", "db"], ["co", "pay"], ["fe", "cart"], ["fe", "co"], ["fe", "cur"]]


def no_trace_cache(onsets: dict[str, int | None], sli: str = "fe") -> dict:
    """Minimal cache of a system without traces (as RE2-SS is built)."""
    return {"system": "XX", "sli": sli, "candidates": sorted(onsets),
            "availability": {"logs": True, "traces": False, "trace_error_rate": False},
            "entities": {e: {"kind": "service", "onset": t} for e, t in onsets.items()},
            "anomalous_candidates": sorted(e for e, t in onsets.items() if t is not None),
            "g_obs": {"strict": [], "extended": []},
            "prerank": [{"service": s} for s in sorted(onsets)]}


# --- mode selection ---------------------------------------------------------------------

def test_mode_is_selected_from_the_cache_and_recorded():
    traced = no_trace_cache({"fe": 0})
    traced["availability"]["traces"] = True
    assert select_mode(traced) == {"mode": TRACE, "topology": OBSERVED, "g_variant": "strict"}
    # A declared topology never overrides a traced case.
    assert select_mode(traced, declared=DECL)["mode"] == TRACE
    legacy = {k: v for k, v in traced.items() if k != "availability"}
    assert select_mode(legacy)["mode"] == TRACE               # caches without the record
    c = no_trace_cache({"fe": 0})
    assert select_mode(c, declared=DECL) == {"mode": FALLBACK, "topology": DECLARED, "n_edges": 5}
    assert select_mode(c) == {"mode": FALLBACK, "topology": NO_TOPOLOGY}


def test_trace_mode_output_is_unchanged_when_a_declared_topology_is_passed():
    c = no_trace_cache({"fe": 30, "co": None, "pay": 0, "cur": 0, "cart": None})
    c["availability"]["traces"] = True
    c["g_obs"]["strict"] = [["fe", "co"], ["co", "pay"], ["fe", "cart"], ["fe", "cur"]]
    for h in c["candidates"]:
        a = check_cached(h, c, TOL)
        b = check_cached(h, c, TOL, declared=[["cur", "pay"]])
        assert a == b and a.mode == TRACE
        assert set(a.as_dict()) == {"status", "reason", "unexplained", "no_spans"}
    assert a8b_ranking(c, TOL) == a8b_ranking(c, TOL, declared=[["cur", "pay"]])


# --- fallback on the declared topology ------------------------------------------------

def test_s7_like_partial_failure_is_confirmed_without_traces():
    # pay fails; co (its caller) is silent; fe shows the user-visible symptom later.
    c = no_trace_cache({"fe": 30, "co": None, "pay": 0, "cur": None, "cart": None})
    v = check_cached("pay", c, TOL, declared=DECL)
    assert (v.status, v.mode, v.topology) == (CONFIRMED, FALLBACK, DECLARED)
    assert v.unexplained == ()
    d = v.as_dict()
    assert d["mode"] == "fallback" and d["topology"] == "declared"
    assert d["outside_topology"] == [] and "no_spans" not in d


def test_clearly_wrong_hypothesis_is_rejected_without_traces():
    # cur is hypothesised, but pay (not a caller nor a callee of cur) starts 120 s earlier.
    c = no_trace_cache({"fe": 130, "co": None, "pay": 0, "cur": 120, "cart": None})
    v = check_cached("cur", c, TOL, declared=DECL)
    assert v.status == REJECTED and "pay" in v.reason and v.mode == FALLBACK
    # The true cause in the same case is consistent.
    assert check_cached("pay", c, TOL, declared=DECL).status == CONFIRMED
    # A service with no anomaly is rejected by construction.
    assert check_cached("co", c, TOL, declared=DECL).reason == "no anomaly on h"


def test_declared_reachability_and_outside_topology():
    # x is anomalous but absent from the declared topology: it can never reject, it is listed.
    c = no_trace_cache({"fe": 20, "pay": 10, "x": 0, "co": None})
    v = check_cached("pay", c, TOL, declared=DECL)
    assert v.status == CONFIRMED and v.as_dict()["outside_topology"] == ["x"]
    # Quiet entry service: inconclusive, never rejected.
    c = no_trace_cache({"fe": None, "pay": 0})
    v = check_cached("pay", c, TOL, declared=DECL)
    assert (v.status, v.reason) == (INCONCLUSIVE, "no symptomatic entry service")
    # The reason names the declared topology, not the observed one.
    v = check("pay", ["pay", "y"], {"pay": 0, "y": 5}, DECL + [["y", "cur"]], "fe", TOL,
              topology=DECLARED)
    assert (v.status, v.reason) == (INCONCLUSIVE, "h not reachable in declared topology")


def test_fallback_without_any_topology_never_confirms_and_does_not_raise():
    c = no_trace_cache({"fe": 30, "pay": 0, "co": None})
    assert check_cached("pay", c, TOL).as_dict() == {
        "mode": "fallback", "topology": "none", "status": INCONCLUSIVE,
        "reason": "no topology available", "unexplained": [], "outside_topology": []}
    assert check_cached("co", c, TOL).status == REJECTED
    assert a8b_ranking(c, TOL) == ["fe", "pay"]
    # Empty input: no entities, no anomalies.
    empty = no_trace_cache({})
    empty["candidates"] = ["fe"]
    assert check_cached("fe", empty, TOL).status == REJECTED
    assert check_cached("fe", empty, TOL, declared=[]).status == REJECTED


# --- declared topology from the KG -------------------------------------------------------

def _toy_kg():
    def svc(name, k8s):
        return {"name": name, "kind": "service", "k8s_name": k8s}
    nodes = [svc(n, k) for n, k in (("Fe", "fe"), ("Co", "co"), ("Pay", "pay"))]
    nodes += [{"name": "Db", "kind": "datastore", "k8s_name": "db", "metric_entity": "db-1"},
              {"name": "Lg", "kind": "load_generator", "k8s_name": "lg"},
              {"name": "Co.Place", "kind": "rpc_method"}]

    def edge(t, a, b, *srcs):
        return {"type": t, "src": a, "dst": b, "sources": list(srcs),
                "evidence": [{"source": s} for s in srcs]}
    edges = [edge("CALLS", "Fe", "Co", "S2", "S4"), edge("CALLS", "Co", "Pay", "S4"),
             edge("USES_DB", "Pay", "Db", "S1"), edge("DEPENDS_ON", "Lg", "Fe", "S1"),
             edge("EXPOSES", "Co", "Co.Place", "S3"), edge("CALLS", "Fe", "Pay", "S5")]
    return {"system": "RE2-OB", "nodes": nodes, "edges": edges}


def test_declared_edges_drop_trace_only_edges_and_non_entities():
    got = declared_edges(_toy_kg(), frozenset({"fe", "co", "pay"}))
    # Co -> Pay is S4-only (traces): dropped. Lg and the method node are not entities.
    assert got == [["fe", "co"], ["fe", "pay"], ["pay", "db-1"]]


@pytest.mark.parametrize("system", ["OB", "TT"])
def test_declared_edges_of_the_versioned_kgs(system):
    edges = declared_edges_for(system)
    assert edges == declared_edges(load_kg(system)) and edges == sorted(edges)
    srcs = {a for a, _ in edges}
    assert srcs <= set(CANDIDATES[system])
    assert SLI[system] in srcs
    if system == "OB":
        assert ["frontend", "checkoutservice"] in edges
        assert ["checkoutservice", "paymentservice"] in edges


def test_system_without_kg_has_no_declared_topology(monkeypatch):
    from agent_v2.knowledge import interface
    monkeypatch.setattr(interface, "KG_EXPORTS", {k: v for k, v in interface.KG_EXPORTS.items() if k != "SS"})
    assert declared_edges_for("SS") is None


def test_sock_shop_declared_topology_from_its_kg():
    """RCE-040/RCE-041: RE2-SS (no traces) gets G_decl from its static KG."""
    edges = declared_edges_for("SS")
    assert edges == declared_edges(load_kg("SS")) and edges == sorted(edges)
    assert {a for a, _ in edges} <= set(CANDIDATES["SS"])
    assert SLI["SS"] in {a for a, _ in edges}
    for e in (["front-end", "orders"], ["orders", "payment"], ["orders", "shipping"],
              ["shipping", "rabbitmq"], ["queue-master", "rabbitmq"], ["user", "user-db"]):
        assert e in edges


# --- the no-traces view of a cache (A9t) ----------------------------------------------

@pytest.fixture(scope="module")
def two_cases():
    """The same synthetic OB case built with and without traces.csv."""
    tmp = Path(tempfile.mkdtemp())
    d = tmp / "RE2-OB" / "checkoutservice_cpu" / "1"
    d.mkdir(parents=True)
    (d / "inject_time.txt").write_text(str(T_INJ))
    metrics_frame({"checkoutservice": (1.0, 5.0, 120), "cartservice": (1.0, 0.0, 0),
                   "frontend": (2.0, 3.0, 150)}).to_csv(d / "metrics.csv", index=False)
    log_frame(LogsTest().rows()).to_csv(d / "logs.csv", index=False)
    trace_frame(TracesTest().spans()).to_csv(d / "traces.csv", index=False)
    d2 = tmp / "RE2-OB" / "checkoutservice_cpu" / "2"
    shutil.copytree(d, d2)
    (d2 / "traces.csv").unlink()
    cases = sorted(discover_cases(tmp), key=lambda c: c.path.name)
    with_t, without_t = (json.loads(C.dumps(C.build(c))) for c in cases)
    yield with_t, without_t
    shutil.rmtree(tmp, ignore_errors=True)


def _strip(c: dict) -> dict:
    c = copy.deepcopy(c)
    c.pop("case_id")
    c.pop("provenance")
    return c


def test_drop_traces_equals_a_cache_built_without_traces(two_cases):
    with_t, without_t = two_cases
    assert with_t["traces"] and with_t["g_obs"]["strict"]
    orig = copy.deepcopy(with_t)
    view = drop_traces(with_t)
    assert with_t == orig                                   # input not modified
    assert _strip(view) == _strip(without_t)
    assert view["provenance"]["view"] == VIEW
    assert not any(e["id"].startswith("tr:") for e in view["evidence"])
    assert select_mode(view)["mode"] == FALLBACK and select_mode(with_t)["mode"] == TRACE


def test_drop_traces_refuses_a_renamed_cache(two_cases):
    c = copy.deepcopy(two_cases[0])
    c["candidates"] = ["svc-a"]
    with pytest.raises(ValueError):
        drop_traces(c)


# --- evidence tools, agents and runner ------------------------------------------------------

def test_evidence_tools_select_the_fallback_and_describe_it(two_cases):
    with_t, _ = two_cases
    ev = EvidenceTools(with_t, TOL, declared=declared_edges_for("OB"))
    assert ev.l3_mode["mode"] == TRACE and ev.verify_spec is VERIFY_SPEC
    view = drop_traces(with_t)
    ev = EvidenceTools(view, TOL, declared=declared_edges_for("OB"))
    assert ev.l3_mode == {"mode": FALLBACK, "topology": DECLARED,
                          "n_edges": len(declared_edges_for("OB")), "tol_s": TOL}
    assert ev.verify_spec is VERIFY_SPEC_FALLBACK
    assert [s["name"] for s in ev.specs(True)] == [s["name"] for s in EVIDENCE_SPECS + [VERIFY_SPEC]]
    out = ev.call("verify_hypothesis", {"service": "checkoutservice"})
    assert out["mode"] == "fallback" and out["topology"] == "declared"
    assert ev.call("get_observed_topology", {}) == {"edges": []}
    assert isinstance(ev.confirmable(), bool)
    none = EvidenceTools(view, TOL)                         # no KG for the system
    assert none.l3_mode["topology"] == NO_TOPOLOGY and none.confirmable() is False


def test_fallback_tool_description_names_no_system_or_backend():
    d = VERIFY_SPEC_FALLBACK["description"].lower()
    for word in ("graph", "knowledge", "retriev", " kg", "rag"):
        assert word not in d
    assert not any(s in d for sys in CANDIDATES for s in CANDIDATES[sys])


def test_arms_yaml_defines_a9t():
    arms = R.load_arms()["arms"]
    for name, knowledge in (("A9t-A2", "kg"), ("A9t-A4", "rag")):
        assert arms[name] == {"architecture": "hierarchical", "knowledge": knowledge,
                              "l3": True, "evidence_agents": ["metrics", "logs"],
                              "drop_modality": "traces"}


def test_runner_drops_traces_and_records_the_fallback(two_cases, tmp_path):
    with_t, _ = two_cases
    row = {"case_id": with_t["case_id"], "dataset": "RE2", "system": "OB",
           "service": "checkoutservice", "fault": "cpu", "rep": "1", "split": "dev"}
    (tmp_path / f"{row['case_id']}.json").write_text(json.dumps(with_t))
    arm = {"architecture": "single", "knowledge": "none", "l3": True, "drop_modality": "traces"}
    seen: list[str] = []

    def policy(messages):
        # Option C: the case input carries no evidence; read it with get_evidence_summary.
        if messages[-1].type != "tool":
            assert '"evidence"' not in messages[1].content
            return call("get_evidence_summary", {})
        seen.append(messages[1].content + messages[-1].content)
        return text(answer(row["case_id"], ["checkoutservice"]))
    rec, _ = R.run_case(row, arm, _cfg(), FakeProvider(FakeModel(policy)), tmp_path / "data",
                        tmp_path, {}, {})
    assert rec["outcome"] != "error", rec.get("errors")
    assert rec["l3_mode"]["mode"] == FALLBACK and rec["l3_mode"]["topology"] == DECLARED
    assert rec["verdicts"] and all(v["mode"] == "fallback" for v in rec["verdicts"])
    assert '"tr:' not in seen[0] and '"traces": false' in seen[0]   # no trace evidence shown
    # Same case, trace arm: trace mode, verdict dictionary without a mode key.
    seen.clear()
    rec, _ = R.run_case(row, {k: v for k, v in arm.items() if k != "drop_modality"}, _cfg(),
                        FakeProvider(FakeModel(policy)), tmp_path / "data", tmp_path, {}, {})
    assert rec["l3_mode"]["mode"] == TRACE
    assert rec["verdicts"] and all("mode" not in v for v in rec["verdicts"])
    assert '"tr:' in seen[0]
    # Only the trace modality can be dropped.
    rec, _ = R.run_case(row, {**arm, "drop_modality": "logs"}, _cfg(),
                        FakeProvider(FakeModel(policy)), tmp_path / "data", tmp_path, {}, {})
    assert rec["outcome"] == "error" and "drop_modality" in rec["errors"][0]


def test_fallback_uses_its_own_tol(two_cases, tmp_path):
    """tol_fallback_s (approved 2026-12-16) applies only without traces; tol_s stays for traces."""
    with_t, _ = two_cases
    l3 = {"tol_s": 15, "tol_fallback_s": 30, "g_variant": "strict"}
    assert R.l3_tol(l3, with_t) == 15.0
    assert R.l3_tol(l3, drop_traces(with_t)) == 30.0
    assert R.l3_tol({"tol_s": 15, "g_variant": "strict"}, drop_traces(with_t)) == 15.0
    assert R.load_arms()["l3"]["tol_fallback_s"] == 30 and R.load_arms()["l3"]["tol_s"] == 15
    row = {"case_id": with_t["case_id"], "dataset": "RE2", "system": "OB",
           "service": "checkoutservice", "fault": "cpu", "rep": "1", "split": "dev"}
    (tmp_path / f"{row['case_id']}.json").write_text(json.dumps(with_t))
    arm = {"architecture": "single", "knowledge": "none", "l3": True, "drop_modality": "traces"}
    cfg = {**_cfg(), "l3": l3}
    policy = lambda messages: text(answer(row["case_id"], ["checkoutservice"]))
    rec, _ = R.run_case(row, arm, cfg, FakeProvider(FakeModel(policy)), tmp_path / "data",
                        tmp_path, {}, {})
    assert rec["l3_mode"]["tol_s"] == 30.0
    rec, _ = R.run_case(row, {k: v for k, v in arm.items() if k != "drop_modality"}, cfg,
                        FakeProvider(FakeModel(policy)), tmp_path / "data", tmp_path, {}, {})
    assert rec["l3_mode"]["tol_s"] == 15.0
