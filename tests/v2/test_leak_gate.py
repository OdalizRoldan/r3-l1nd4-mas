"""Rename leak gate as a hard gate in the runner (spec 007 RDS-064, FR15).

Offline: scripted fake chat model (tests/v2/test_single_agent.py), fake embedder, fake
Memgraph executor. A perturbed case must not reach the model when any channel carries an
original name; tool results are checked during the run; the unperturbed condition is
unaffected.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from agent_v2 import runner as R
from agent_v2.agents import prompts as P
from agent_v2.agents.single import LeakGateError, SingleAgent
from agent_v2.knowledge.backends.kg_text import KGTextBackend
from agent_v2.knowledge.interface import TOOL_SPECS, KnowledgeBackend, ToolResult
from agent_v2.knowledge.rag.index import VectorIndex
from agent_v2.perturbation import apply as A
from agent_v2.perturbation.gate import Perturbation, knowledge_surface
from agent_v2.perturbation.leak_test import scan
from tests.v2.test_rag_backend import FakeEmbedder, _toy_index
from tests.v2.test_single_agent import (BUDGETS, FakeModel, FakeProvider, StubKnowledge, _cfg,
                                        _row, call, make_cache, text)


@pytest.fixture(scope="module")
def pert():
    return Perturbation.load("OB")


def n(pert, name):
    return pert.rmap.forward(name)


def neutral_answer(pert, case_id, ranking):
    names = [n(pert, s) for s in ranking]
    return json.dumps({"case_id": case_id, "status": "incident",
                       "ranking": [{"service": s, "score": 1.0 - i / 10} for i, s in enumerate(names)],
                       "rejected": [], "claimed_edges": [], "affected_services": names,
                       "evidence_ids": [], "validation": "not_run"})


class FakeGraph:
    """Executor over a node/edge list; answers the dump queries of the preflight."""

    def __init__(self, kg):
        self.kg = kg

    def run(self, query, params):
        if query.startswith("MATCH (n {system"):
            return [{"labels": [x["label"]], "props": x} for x in self.kg["nodes"]]
        if query.startswith("MATCH (a {system"):
            return [{"type": e["type"], "props": e} for e in self.kg["edges"]]
        return []


def renamed_rag(pert, extra: str | None = None):
    from agent_v2.knowledge.rag.corpus import chunk_text
    chunks = A.rename_chunks(_toy_index().chunks, pert.rmap, pert.kg)
    if extra:
        chunks += chunk_text("notes.txt", extra, "S2")
    vecs = FakeEmbedder().embed_documents([c.text for c in chunks])
    return pert.backend("rag", index=VectorIndex(chunks, np.asarray(vecs), {"embedder": {"id": "fake"}}),
                        embedder=FakeEmbedder())


def backends(pert):
    return {"none": pert.backend("none"), "kg_text": pert.backend("kg_text"),
            "rag": renamed_rag(pert),
            "kg": pert.backend("kg", executor=FakeGraph(pert.renamed_kg))}


def write_cache(tmp_path, row, **kw):
    (tmp_path / f"{row['case_id']}.json").write_text(json.dumps(make_cache(row["case_id"], **kw)))


def run(tmp_path, pert, model, backend=None, knowledge="none", gate=None, perturbed=True):
    row = _row()
    kc = {} if backend is None else {(knowledge, "OB"): backend}
    return R.run_case(row, {"knowledge": knowledge, "l3": True}, _cfg(), FakeProvider(model),
                      tmp_path / "data", tmp_path, {}, kc,
                      {"OB": pert} if perturbed else None, gate)


# --- the map and its artifacts ----------------------------------------------------------

def test_map_must_match_the_kg_export(pert):
    other = json.loads(json.dumps(pert.kg))
    other["n_edges"] += 1
    with pytest.raises(ValueError, match="another KG export"):
        Perturbation.load("OB", kg=other)


@pytest.mark.parametrize("name", ["none", "kg_text", "rag", "kg"])
def test_every_renamed_backend_surface_is_clean(pert, name):
    b = backends(pert)[name]
    assert scan(knowledge_surface(b), pert.tokens) == []
    pert.check_knowledge(b)


# --- clean renamed case passes ----------------------------------------------------------

@pytest.mark.parametrize("name", ["none", "kg_text", "rag", "kg"])
def test_clean_renamed_case_runs_and_is_scored_in_original_names(tmp_path, pert, name):
    row = _row()
    write_cache(tmp_path, row)
    tool = "get_dependencies" if name in ("rag", "kg") else "get_observed_topology"
    args = {"service": n(pert, "checkoutservice")} if tool == "get_dependencies" else {}
    model = FakeModel([call(tool, args),
                       text(neutral_answer(pert, row["case_id"], ["paymentservice", "checkoutservice"]))])
    rec, transcript = run(tmp_path, pert, model, backends(pert)[name], name)
    assert rec["outcome"] == "scored", rec
    assert rec["ranking"] == ["paymentservice", "checkoutservice"]       # back-mapped
    assert rec["output"]["validation"] == "confirmed"                    # L3 on the neutral name
    assert rec["leak_gate"]["rename_gate"]["state"] == "on"
    assert rec["leak_gate"]["rename_gate"]["hits"] == 0
    assert len(model.calls) == 2
    # nothing the model saw (every message but its own replies) has an original name
    seen = [m["content"] for m in transcript if m["type"] != "ai"]
    assert scan(seen, pert.tokens) == []


# --- an injected leak in each channel is caught before the model -------------------------

def _agent(pert, cache=None, knowledge=None):
    cache = cache if cache is not None else pert.rename_cache(make_cache())
    return SingleAgent(FakeModel([]), knowledge or pert.backend("none"), cache, BUDGETS, 15.0,
                       back_map=pert.back_map)


def test_preflight_passes_a_clean_agent(pert):
    assert _agent(pert).cache["sli"] == n(pert, "frontend")
    assert pert.preflight(_agent(pert)) == {"preflight": ["system_prompt", "case_input",
                                                          "tool_specs", "control_messages",
                                                          "l0_cache", "knowledge"], "hits": 0}


def test_leak_in_system_prompt(pert):
    a = _agent(pert)
    a.system_prompt += "\nThe entry point is frontend."
    with pytest.raises(LeakGateError, match="channel system_prompt"):
        pert.preflight(a)


def test_leak_in_case_input(pert):
    cache = pert.rename_cache(make_cache())
    # Option C: the case input carries no evidence; the entry service is still in it.
    cache["sli"] = "frontend"
    with pytest.raises(LeakGateError, match="channel case_input"):
        pert.preflight(_agent(pert, cache))


def test_leak_in_l0_cache_only(pert):
    cache = pert.rename_cache(make_cache())
    ent = n(pert, "paymentservice")
    cache["metrics"][ent]["series"][0]["metric"] = "paymentservice_cpu"   # not in the case input
    assert scan(P.case_message(cache), pert.tokens) == []
    with pytest.raises(LeakGateError, match="channel l0_cache"):
        pert.preflight(_agent(pert, cache))


def test_leak_in_tool_specs(pert):
    a = _agent(pert)
    a.tool_specs = a.tool_specs + [{"name": "x", "description": "ask checkoutservice",
                                    "parameters": {"type": "object", "properties": {}}}]
    with pytest.raises(LeakGateError, match="channel tool_specs"):
        pert.preflight(a)


def test_leak_in_control_messages(pert, monkeypatch):
    monkeypatch.setattr(P, "BUDGET_NOTE", "Budget nearly used; cartservice is waiting.")
    with pytest.raises(LeakGateError, match="channel control_messages"):
        pert.preflight(_agent(pert))


def test_leak_in_kg_text_context(pert):
    b = KGTextBackend("OB", kg=pert.renamed_kg, candidates=pert.candidates)
    b._text += "\nShippingService CALLS emailservice"
    with pytest.raises(LeakGateError, match="channel knowledge"):
        pert.check_knowledge(b)
    with pytest.raises(LeakGateError, match="channel system_prompt"):   # the text is in it
        pert.preflight(_agent(pert, knowledge=b))


def test_leak_in_rag_chunks(pert):
    with pytest.raises(LeakGateError, match="channel knowledge"):
        pert.check_knowledge(renamed_rag(pert, extra="adservice serves ads"))


def test_leak_in_kg_graph(pert):
    """A kg backend bound to the unperturbed stack (the real names) is caught by the dump."""
    with pytest.raises(LeakGateError, match="channel knowledge"):
        pert.check_knowledge(pert.backend("kg", executor=FakeGraph(pert.kg)))


def test_original_l0_cache_cannot_pass_unrenamed(pert):
    with pytest.raises(LeakGateError, match="channel case_input"):
        pert.preflight(_agent(pert, make_cache()))


# --- the runner ---------------------------------------------------------------------------

def test_runner_blocks_a_leaky_backend_before_the_model(tmp_path, pert):
    write_cache(tmp_path, _row())
    model = FakeModel([text("{}")])
    rec, _ = run(tmp_path, pert, model, renamed_rag(pert, extra="adservice serves ads"), "rag")
    assert rec["outcome"] == "error" and rec["errors"][0].startswith("leak gate: rename leak")
    assert rec["leak_gate"] == {"hits": "blocked", "rename_gate": "on"}
    assert model.calls == []


class LeakyTool(StubKnowledge):
    """Clean surface, but a tool result names an original service (runtime check)."""

    def call(self, tool, args):
        return ToolResult(tool, args, True, lines=["checkoutservice -> paymentservice"], refs=[])


def test_runner_fails_the_case_on_a_leak_in_a_tool_result(tmp_path, pert):
    row = _row()
    write_cache(tmp_path, row)
    model = FakeModel([call("get_dependencies", {"service": n(pert, "checkoutservice")}),
                       text(neutral_answer(pert, row["case_id"], ["paymentservice"]))])
    rec, _ = run(tmp_path, pert, model, LeakyTool(), "kg")
    assert rec["outcome"] == "error" and "leak gate" in rec["errors"][0]
    assert len(model.calls) == 1                 # the leaking result never reached the model


def test_runner_disabled_gate_is_recorded(tmp_path, pert):
    row = _row()
    write_cache(tmp_path, row)
    model = FakeModel([text(neutral_answer(pert, row["case_id"], ["paymentservice"]))])
    rec, _ = run(tmp_path, pert, model, renamed_rag(pert, extra="adservice serves ads"), "rag",
                 gate="debugging the RAG index")
    assert rec["outcome"] == "scored"
    assert rec["leak_gate"]["rename_gate"] == "DISABLED: debugging the RAG index"


def test_unperturbed_condition_is_unaffected(tmp_path, pert):
    row = _row()
    write_cache(tmp_path, row)
    model = FakeModel([call("get_dependencies", {"service": "checkoutservice"}),
                       text(json.dumps({"case_id": row["case_id"], "status": "incident",
                                        "ranking": [{"service": "paymentservice", "score": 1}],
                                        "rejected": [], "claimed_edges": [],
                                        "affected_services": [], "evidence_ids": [],
                                        "validation": "not_run"}))])
    rec, _ = run(tmp_path, pert, model, StubKnowledge(), "kg", perturbed=False)
    assert rec["outcome"] == "scored" and rec["ranking"] == ["paymentservice"]
    assert rec["leak_gate"]["rename_gate"] == "inactive (unperturbed run)"


def _main_args(tmp_path, *extra):
    return ["--arm", "dev-single-none", "--model", "fake", "--system", "OB", "--limit", "1",
            "--run-id", "p", "--runs-dir", str(tmp_path / "runs"),
            "--cache-dir", str(tmp_path / "cache"), *extra]


@pytest.fixture
def fake_provider(monkeypatch):
    import agent_v2.providers.base as pb
    holder = {}

    class Prov(FakeProvider):
        spec = type("S", (), {"provider": "openai_compat"})()

        def describe(self):
            return {"name": "fake"}
    monkeypatch.setattr(pb, "make_provider", lambda name: Prov(holder["model"]))
    return holder


def test_main_perturbed_run_end_to_end(tmp_path, pert, fake_provider):
    row = [r for r in R.read_cases() if r["split"] == "dev" and r["system"] == "OB"][0]
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / f"{row['case_id']}.json").write_text(json.dumps(make_cache(row["case_id"])))
    fake_provider["model"] = model = FakeModel(
        [text(neutral_answer(pert, row["case_id"], ["paymentservice"]))])
    R.main(_main_args(tmp_path, "--perturbation", "neutral"))
    run_json = json.loads((tmp_path / "runs/p/run.json").read_text())
    assert run_json["perturbation"]["rename_gate"] == "on"
    assert "perturbation" in run_json["config_sha256"]
    rec = json.loads((tmp_path / "runs/p/cases.jsonl").read_text().splitlines()[0])
    assert rec["outcome"] == "scored" and rec["ranking"] == ["paymentservice"]
    assert len(model.calls) == 1
    # resuming the same run id with the gate disabled is another configuration: refused
    with pytest.raises(SystemExit, match="another configuration"):
        R.main(_main_args(tmp_path, "--perturbation", "neutral",
                          "--disable-rename-leak-gate", "x"))


@pytest.mark.parametrize("extra, msg", [
    (["--disable-rename-leak-gate", "x"], "only applies to --perturbation"),
    (["--perturbation", "neutral", "--disable-rename-leak-gate", "  "], "non-empty reason"),
    (["--perturbation", "neutral", "--disable-rename-leak-gate", "x", "--split", "test",
      "--allow-test"], "cannot be disabled on the test split"),
])
def test_main_disable_flag_is_guarded(tmp_path, fake_provider, extra, msg):
    fake_provider["model"] = FakeModel([])
    with pytest.raises(SystemExit, match=msg):
        R.main(_main_args(tmp_path, *extra))
