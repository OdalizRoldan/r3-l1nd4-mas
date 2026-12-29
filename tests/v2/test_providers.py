"""Providers and admission gate (spec 007 RDS-010, RDS-011). Offline: no network, no keys."""
from __future__ import annotations

import json
import re

import pytest
import requests
from langchain_core.messages import AIMessage

from agent_v2.knowledge.interface import TOOL_SPECS
from agent_v2.providers import admission as adm
from agent_v2.providers import env as envmod
from agent_v2.providers.base import (ChatResult, ModelSpec, Provider, load_models, make_provider,
                                     to_openai_tool)


# --- models.yaml ---------------------------------------------------------------------------

def test_models_yaml_matches_plan():
    m = load_models()
    assert m["sonnet-4.6"].provider == "anthropic" and m["sonnet-4.6"].model == "claude-sonnet-4-6"
    for name, model in [("gpt-oss-120b", "openai/gpt-oss-120b"), ("qwen3.8-27b", "Qwen/Qwen3.8-27B"),
                        ("mistral-small-4", "mistralai/Mistral-Small-4-119B-2603")]:
        assert m[name].provider == "openai_compat" and m[name].model == model
        assert m[name].base_url_env == "VLLM_BASE_URL"
    assert m["apertus-70b"].candidate and not m["gemini"].enabled
    assert all(s.temperature == 0 for s in m.values())


def test_no_endpoint_url_committed():
    text = (envmod.ROOT / "config/v2/models.yaml").read_text(encoding="utf-8")
    assert not re.search(r"https?://", text)
    ex = (envmod.ROOT / ".env.example").read_text(encoding="utf-8")
    line = next(l for l in ex.splitlines() if l.startswith("VLLM_BASE_URL="))
    assert line == "VLLM_BASE_URL="


def test_disabled_and_unknown():
    with pytest.raises(ValueError, match="disabled"):
        make_provider("gemini")
    with pytest.raises(ValueError, match="unknown model"):
        make_provider("nope")


# --- env -----------------------------------------------------------------------------------

def test_env_value_order(tmp_path, monkeypatch):
    monkeypatch.setattr(envmod, "ROOT", tmp_path)
    (tmp_path / ".env").write_text("OTHER=1\nVLLM_BASE_URL=\"http://x.example\"\n", encoding="utf-8")
    monkeypatch.delenv("VLLM_BASE_URL", raising=False)
    assert envmod.env_value("VLLM_BASE_URL") == "http://x.example"
    monkeypatch.setenv("VLLM_BASE_URL", "http://env.example")
    assert envmod.env_value("VLLM_BASE_URL") == "http://env.example"
    assert envmod.env_value("MISSING") is None


def test_base_url_normalised(monkeypatch):
    p = Provider(ModelSpec("m", "openai_compat", "x", base_url_env="VLLM_BASE_URL"))
    monkeypatch.setenv("VLLM_BASE_URL", "https://h.example/")
    assert p.base_url() == "https://h.example/v1"
    monkeypatch.setenv("VLLM_BASE_URL", "https://h.example/v1/")
    assert p.base_url() == "https://h.example/v1"


# --- chat ----------------------------------------------------------------------------------

class FakeChat:
    """Stands in for a LangChain chat model: records the bound tools, returns a fixed reply."""

    def __init__(self, reply: AIMessage):
        self.reply, self.bound, self.seen = reply, None, None

    def bind_tools(self, tools, **kw):
        self.bound = (tools, kw)
        return self

    def invoke(self, messages):
        self.seen = messages
        return self.reply


def test_chat_normalises_tool_calls_and_usage():
    reply = AIMessage(content="", tool_calls=[{"name": "get_dependencies", "args": {"service": "a"}, "id": "c1"}],
                      usage_metadata={"input_tokens": 10, "output_tokens": 3, "total_tokens": 13},
                      response_metadata={"finish_reason": "tool_calls"},
                      additional_kwargs={"reasoning_content": "think"})
    fake = FakeChat(reply)
    p = Provider(ModelSpec("m", "openai_compat", "x"), chat_model=fake)
    r = p.chat([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}], tools=TOOL_SPECS)
    assert r == ChatResult("", [{"name": "get_dependencies", "args": {"service": "a"}, "id": "c1"}],
                           {"input_tokens": 10, "output_tokens": 3, "total_tokens": 13},
                           "tool_calls", "think")
    assert [t["function"]["name"] for t in fake.bound[0]] == [t["name"] for t in TOOL_SPECS]
    assert [type(m).__name__ for m in fake.seen] == ["SystemMessage", "HumanMessage"]


def test_anthropic_content_blocks_to_text():
    reply = AIMessage(content=[{"type": "text", "text": "{\"a\": 1}"}, {"type": "tool_use", "id": "x"}])
    p = Provider(ModelSpec("m", "anthropic", "claude-x"), chat_model=FakeChat(reply))
    assert p.chat([{"role": "user", "content": "u"}]).text == "{\"a\": 1}"


def test_to_openai_tool():
    t = to_openai_tool(TOOL_SPECS[0])
    assert t["type"] == "function" and t["function"]["parameters"] == TOOL_SPECS[0]["parameters"]


def test_describe_never_records_backend_address(monkeypatch):
    monkeypatch.setenv("VLLM_BASE_URL", "https://tunnel.example")

    class R:
        def __init__(self, d):
            self.d = d

        def json(self):
            return self.d

    def fake_get(url, **kw):
        if url.endswith("/models"):
            return R({"data": [{"id": "org/M-1", "max_input_tokens": 100}]})
        return R({"data": [{"model_name": "org/M-1", "litellm_params": {
            "model": "openai/Org/M-1-quantized.w4a16", "api_base": "http://internal-host:8443/v1"},
            "model_info": {"max_input_tokens": 100}}]})

    monkeypatch.setattr(requests, "get", fake_get)
    d = Provider(ModelSpec("m", "openai_compat", "org/M-1", base_url_env="VLLM_BASE_URL")).describe()
    blob = json.dumps(d)
    assert "internal-host" not in blob and "tunnel.example" not in blob
    assert d["upstream_model"] == "Org/M-1-quantized.w4a16" and d["quantization"] == "w4a16"
    assert d["models_entry"]["id"] == "org/M-1"


# --- admission gate ------------------------------------------------------------------------

def test_prompts_use_only_synthetic_names():
    from agent_v2.evidence.entities import CANDIDATES
    real = set().union(*CANDIDATES.values())
    blob = json.dumps([adm.TOOL_SYSTEM, adm.TOOL_PROMPTS, adm.SCHEMA_SYSTEM, adm.SCHEMA_PROMPTS]).lower()
    leaked = [n for n in real if n.lower() in blob]
    assert not leaked, leaked
    assert len(adm.TOOL_PROMPTS) == 10 and len(adm.SCHEMA_PROMPTS) == 10
    assert {t for _, t, _ in adm.TOOL_PROMPTS} == {t["name"] for t in TOOL_SPECS}


@pytest.mark.parametrize("calls,ok", [
    ([{"name": "get_paths", "args": {"source": "svc-gamma", "target": "store-one", "max_hops": 3}}], True),
    ([{"name": "get_paths", "args": {"source": "svc-gamma", "target": "store-one"}}], False),
    ([{"name": "get_dependents", "args": {"service": "svc-gamma"}}], False),
    ([], False),
])
def test_check_tool_call(calls, ok):
    assert adm.check_tool_call(calls, "get_paths",
                               {"source": "svc-gamma", "target": "store-one", "max_hops": 3})[0] is ok


def test_check_tool_call_optional_hops_and_extra_args():
    exp = {"source": "svc-alpha", "target": "svc-eta"}
    assert adm.check_tool_call([{"name": "get_paths", "args": {**exp, "max_hops": 2}}], "get_paths", exp)[0]
    assert not adm.check_tool_call([{"name": "get_paths", "args": {**exp, "max_hops": 9}}], "get_paths", exp)[0]
    assert not adm.check_tool_call([{"name": "get_datastores", "args": {"service": "svc-alpha", "x": 1}}],
                                   "get_datastores", {"service": "svc-alpha"})[0]


GOOD = {"case_id": "gate-01", "status": "incident", "ranking": [{"service": "svc-gamma", "score": 0.9}],
        "rejected": [], "claimed_edges": [["svc-alpha", "svc-gamma"]], "affected_services": ["svc-alpha"],
        "evidence_ids": ["m:svc-gamma:cpu@t3"], "validation": "confirmed"}


def test_check_schema_strict_and_lenient():
    good = json.dumps(GOOD)
    r = adm.check_schema(good, "gate-01")
    assert r["strict"]["pass"] and r["lenient"]["pass"]
    fenced = "```json\n" + good + "\n```"
    r = adm.check_schema(fenced, "gate-01")
    assert not r["strict"]["pass"] and r["lenient"]["pass"]
    assert adm.check_schema("Answer:\n" + fenced, "gate-01")["lenient"]["pass"]
    assert not adm.check_schema(fenced + "\nthanks", "gate-01")["lenient"]["pass"]
    bad = json.dumps({**GOOD, "ranking": [{"service": "checkoutservice", "score": 1}]})
    assert not adm.check_schema(bad, "gate-01")["strict"]["pass"]   # real name, not a candidate here
    assert not adm.check_schema(json.dumps({**GOOD, "case_id": "gate-02"}), "gate-01")["strict"]["pass"]


class ScriptedProvider:
    """Answers every tool prompt correctly and every schema prompt with valid JSON."""

    def describe(self):
        return {"name": "fake", "provider": "openai_compat", "model": "fake"}

    def chat(self, messages, tools=None, tool_choice=None):
        user = messages[-1]["content"]
        if tools:
            _, tool, exp = next(p for p in adm.TOOL_PROMPTS if p[0] == user)
            return ChatResult("", [{"name": tool, "args": exp, "id": "1"}], {"input_tokens": 5, "output_tokens": 1})
        cid = user.split("\n", 1)[0].split(": ")[1]
        exp = next(s for c, _, s in adm.SCHEMA_PROMPTS if c == cid)
        out = {**GOOD, "case_id": cid, "status": exp}
        if exp != "incident":
            out["ranking"] = []
        return ChatResult(json.dumps(out), [], {"input_tokens": 5, "output_tokens": 9})


def test_run_gate_and_write(tmp_path):
    res = adm.run_gate(ScriptedProvider(), log=lambda *_: None)
    assert res["tool_pass_rate"] == 1 and res["schema_pass_rate"] == 1 and res["admitted"]
    assert res["status_match"] == 10 and res["usage"] == {"input_tokens": 100, "output_tokens": 100}
    out = {"gate": {}, "models": {"fake": res, "sonnet-4.6": {"status": "not_run", "reason": "billing"}}}
    adm.write_results(out, tmp_path / "a.json", tmp_path / "a.md")
    data = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert data["gate"]["prompts_sha256"] == adm.prompts_sha256()
    md = (tmp_path / "a.md").read_text(encoding="utf-8")
    assert "| fake |" in md and "not run: billing" in md


def test_provider_errors_count_as_failures():
    class Boom(ScriptedProvider):
        def chat(self, *a, **k):
            raise ConnectionError("tunnel closed")
    res = adm.run_gate(Boom(), log=lambda *_: None)
    assert res["tool_pass_rate"] == 0 and not res["admitted"]
    assert res["tool"][0]["reason"].startswith("error: ConnectionError")
