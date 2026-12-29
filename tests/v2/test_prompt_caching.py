"""Optional Anthropic prompt caching (billing only). Offline: the real ChatAnthropic builds the
request payload, but ``ChatAnthropic._create`` is replaced, so no request leaves the process
and no token is billed. Checks: caching off sends exactly today's payload; caching on adds only
the top-level ``cache_control``; the cache counters and the cost helper."""
from __future__ import annotations

import copy
import json

import pytest
from anthropic.types import Message, TextBlock, ToolUseBlock, Usage
from langchain_anthropic import ChatAnthropic

from agent_v2.agents.hierarchical import HierarchicalAgent
from agent_v2.agents.single import SingleAgent
from agent_v2.providers import base as B
from agent_v2.providers.base import ModelSpec, Provider, cache_control, cache_ttl, cache_usage
from agent_v2.reporting import cost as C
from tests.v2.test_single_agent import BUDGETS, CASE_ID, StubKnowledge, answer, make_cache

SONNET = ModelSpec("sonnet-4.6", "anthropic", "claude-sonnet-4-6")


def _msg(content, stop, usage: Usage) -> Message:
    return Message(id="msg_x", type="message", role="assistant", model="claude-sonnet-4-6",
                   content=content, stop_reason=stop, stop_sequence=None, usage=usage)


class Recorder:
    """Replaces ChatAnthropic._create: records every payload, replies from a script."""

    def __init__(self, script):
        self.script, self.payloads = list(script), []

    def create(self, model_self, payload):
        self.payloads.append(copy.deepcopy(payload))
        content, stop, usage = self.script.pop(0)
        return _msg(content, stop, usage)


def _patched(rec: Recorder):
    def _create(self, payload):          # a plain function, so it binds as a method
        return rec.create(self, payload)
    return _create


def _use(name, args, i):
    return [ToolUseBlock(type="tool_use", id=f"toolu_{i}", name=name, input=args)]


def _txt(t):
    return [TextBlock(type="text", text=t)]


def _script(cached: bool):
    """Four calls of a single-agent case; cache fields as the API would report them."""
    def u(i, w, r):
        return Usage(input_tokens=i, output_tokens=20,
                     cache_creation_input_tokens=w if cached else 0,
                     cache_read_input_tokens=r if cached else 0)
    return [(_use("get_dependencies", {"service": "paymentservice"}, 0), "tool_use", u(50, 2000, 0)),
            (_use("get_metric_evidence", {"entity": "paymentservice"}, 1), "tool_use", u(40, 300, 2000)),
            (_use("verify_hypothesis", {"service": "paymentservice"}, 2), "tool_use", u(30, 200, 2300)),
            (_txt(answer(CASE_ID, ["paymentservice", "checkoutservice"])), "end_turn", u(20, 150, 2500))]


def _today_chat_model() -> ChatAnthropic:
    """The constructor call of Provider.chat_model() before prompt caching existed."""
    return ChatAnthropic(model=SONNET.model, temperature=SONNET.temperature,
                         max_tokens=SONNET.max_tokens, api_key="sk-test-offline",
                         max_retries=B.MAX_RETRIES, timeout=B.TIMEOUT_S)


def _run(monkeypatch, chat_model, cached: bool, agent_cls=SingleAgent):
    rec = Recorder(_script(cached))
    monkeypatch.setattr(ChatAnthropic, "_create", _patched(rec))
    a = agent_cls(chat_model, StubKnowledge(), make_cache(), BUDGETS, tol=15.0)
    return a.run(), rec.payloads


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-offline")


# --- config -------------------------------------------------------------------------------

def test_caching_is_on_only_for_sonnet_with_5m():
    """Author's decision 2026-12-28 (preregistered): Sonnet 4.6 at 5m, every other model off."""
    for name, spec in B.load_models().items():
        if name == "sonnet-4.6":
            assert cache_ttl(spec) == "5m" and cache_control(spec) == {"type": "ephemeral"}
        else:
            assert cache_ttl(spec) is None and cache_control(spec) is None


@pytest.mark.parametrize("v", [None, False, "off", "OFF"])
def test_off_spellings(v):
    assert cache_control(ModelSpec("m", "anthropic", "x", prompt_caching=v)) is None


def test_ttls_and_validation():
    assert cache_control(ModelSpec("m", "anthropic", "x", prompt_caching="5m")) == {"type": "ephemeral"}
    assert cache_control(ModelSpec("m", "anthropic", "x", prompt_caching="1h")) == \
        {"type": "ephemeral", "ttl": "1h"}
    with pytest.raises(ValueError, match="off, 5m or 1h"):
        cache_ttl(ModelSpec("m", "anthropic", "x", prompt_caching="10m"))
    with pytest.raises(ValueError, match="only supported for the anthropic"):
        Provider(ModelSpec("m", "openai_compat", "x", prompt_caching="5m"))


def test_models_yaml_key_parsed(tmp_path):
    p = tmp_path / "models.yaml"
    p.write_text("models:\n  s:\n    provider: anthropic\n    model: x\n    prompt_caching: 5m\n"
                 "  o:\n    provider: openai_compat\n    model: y\n    prompt_caching: off\n",
                 encoding="utf-8")
    m = B.load_models(p)
    assert cache_ttl(m["s"]) == "5m" and cache_ttl(m["o"]) is None
    p.write_text("models:\n  o:\n    provider: openai_compat\n    model: y\n    prompt_caching: 1h\n",
                 encoding="utf-8")
    with pytest.raises(ValueError, match="anthropic"):
        B.load_models(p)


def test_openai_compat_client_untouched(monkeypatch):
    monkeypatch.setenv("VLLM_BASE_URL", "https://h.example")
    cm = Provider(ModelSpec("g", "openai_compat", "openai/gpt-oss-120b",
                            base_url_env="VLLM_BASE_URL")).chat_model()
    assert "cache_control" not in (cm.model_kwargs or {})


def test_describe_records_caching_only_when_on():
    assert "prompt_caching" not in Provider(SONNET).describe()
    on = Provider(ModelSpec("s", "anthropic", "x", prompt_caching="1h")).describe()
    assert on["prompt_caching"]["ttl"] == "1h"


# --- payloads -----------------------------------------------------------------------------

def test_off_payload_is_byte_identical_to_today(monkeypatch):
    _, today = _run(monkeypatch, _today_chat_model(), cached=False)
    res, off = _run(monkeypatch, Provider(SONNET).chat_model(), cached=False)
    assert len(off) == 4
    assert json.dumps(off, sort_keys=True, default=str) == json.dumps(today, sort_keys=True, default=str)
    assert all("cache_control" not in json.dumps(p, default=str) for p in off)
    assert res.output["validation"] == "confirmed"


@pytest.mark.parametrize("ttl,cc", [("5m", {"type": "ephemeral"}),
                                    ("1h", {"type": "ephemeral", "ttl": "1h"})])
def test_on_payload_adds_only_top_level_cache_control(monkeypatch, ttl, cc):
    res_off, off = _run(monkeypatch, Provider(SONNET).chat_model(), cached=False)
    spec = ModelSpec("sonnet-4.6", "anthropic", "claude-sonnet-4-6", prompt_caching=ttl)
    res_on, on = _run(monkeypatch, Provider(spec).chat_model(), cached=True)
    assert len(on) == len(off)
    for p_off, p_on in zip(off, on):
        assert p_on["cache_control"] == cc
        rest = {k: v for k, v in p_on.items() if k != "cache_control"}
        # Messages, tools, system and sampling parameters are unchanged; no block-level marker.
        assert json.dumps(rest, sort_keys=True, default=str) == \
            json.dumps(p_off, sort_keys=True, default=str)
    assert res_on.output == res_off.output and res_on.verdicts == res_off.verdicts


def test_hierarchical_off_and_on(monkeypatch):
    """Sub-agent calls go through the same client: same rule (off identical, on top-level)."""
    def script(cached):
        u = lambda w, r: Usage(input_tokens=10, output_tokens=5,   # noqa: E731
                               cache_creation_input_tokens=w if cached else 0,
                               cache_read_input_tokens=r if cached else 0)
        return [(_use("ask_metrics_agent", {"question": "cpu?"}, 0), "tool_use", u(1500, 0)),
                (_use("get_metric_evidence", {"entity": "paymentservice"}, 1), "tool_use", u(1100, 0)),
                (_txt("paymentservice cpu up"), "end_turn", u(100, 1100)),
                (_txt(answer(CASE_ID, ["paymentservice"])), "end_turn", u(200, 1500))]
    outs = {}
    for name, spec, cached in [("today", None, False), ("off", SONNET, False),
                               ("on", ModelSpec("s", "anthropic", "claude-sonnet-4-6",
                                                prompt_caching="5m"), True)]:
        rec = Recorder(script(cached))
        monkeypatch.setattr(ChatAnthropic, "_create", _patched(rec))
        cm = _today_chat_model() if spec is None else Provider(spec).chat_model()
        res = HierarchicalAgent(cm, StubKnowledge(), make_cache(), BUDGETS, tol=15.0).run()
        outs[name] = (res, rec.payloads)
    dump = lambda ps: json.dumps(ps, sort_keys=True, default=str)   # noqa: E731
    assert dump(outs["off"][1]) == dump(outs["today"][1])
    stripped = [{k: v for k, v in p.items() if k != "cache_control"} for p in outs["on"][1]]
    assert all(p["cache_control"] == {"type": "ephemeral"} for p in outs["on"][1])
    assert dump(stripped) == dump(outs["off"][1])
    c = outs["on"][0].counters
    assert c["llm_calls"] == 4
    assert c["cache_creation_input_tokens"] == 1500 + 1100 + 100 + 200
    assert c["cache_read_input_tokens"] == 1100 + 1500
    assert c["input_tokens"] == 40 + 2900 + 2600          # uncached + writes + reads
    assert outs["off"][0].counters["input_tokens"] == 40   # the mocked usage differs per arm


# --- counters -----------------------------------------------------------------------------

def test_counters_with_caching(monkeypatch):
    spec = ModelSpec("s", "anthropic", "claude-sonnet-4-6", prompt_caching="5m")
    res, _ = _run(monkeypatch, Provider(spec).chat_model(), cached=True)
    c = res.counters
    assert c["cache_creation_input_tokens"] == 2000 + 300 + 200 + 150
    assert c["cache_read_input_tokens"] == 0 + 2000 + 2300 + 2500
    # input_tokens = every prompt token: uncached + writes + reads (LangChain's total).
    assert c["input_tokens"] == (50 + 40 + 30 + 20) + 2650 + 6800
    assert c["output_tokens"] == 80
    assert res.transcript[2]["usage"]["cache_read_input_tokens"] == 0


def test_counters_off_report_zero_cache(monkeypatch):
    res, _ = _run(monkeypatch, Provider(SONNET).chat_model(), cached=False)
    c = res.counters
    assert c["cache_creation_input_tokens"] == 0 and c["cache_read_input_tokens"] == 0
    assert c["input_tokens"] == 140


def test_cache_usage_shapes():
    class M:
        def __init__(self, um):
            self.usage_metadata = um
    assert cache_usage(M({"input_tokens": 5})) == {}
    assert cache_usage(M(None)) == {}
    assert cache_usage(M({"input_token_details": {"cache_read": 7, "cache_creation": 3}})) == \
        {"cache_read_input_tokens": 7, "cache_creation_input_tokens": 3}
    # LangChain splits writes by TTL and zeroes the generic key.
    det = {"cache_read": 1, "cache_creation": 0, "ephemeral_5m_input_tokens": 4,
           "ephemeral_1h_input_tokens": 2}
    assert cache_usage(M({"input_token_details": det})) == \
        {"cache_read_input_tokens": 1, "cache_creation_input_tokens": 6}
    # openai_compat style: cached prefix reported as cache_read only.
    assert cache_usage(M({"input_token_details": {"cache_read": 9}})) == {"cache_read_input_tokens": 9}


# --- cost ---------------------------------------------------------------------------------

def test_pricing_yaml_sonnet():
    p = C.load_prices()["sonnet-4.6"]
    assert (p["input_per_mtok"], p["output_per_mtok"]) == (3.0, 15.0)
    assert (p["cache_write_5m_multiplier"], p["cache_write_1h_multiplier"],
            p["cache_read_multiplier"]) == (1.25, 2.0, 0.1)


def test_case_cost():
    p = C.load_prices()["sonnet-4.6"]
    c = {"input_tokens": 1_000_000, "cache_creation_input_tokens": 200_000,
         "cache_read_input_tokens": 700_000, "output_tokens": 100_000}
    r = C.case_cost(c, p, "5m")
    assert r["uncached_input_tokens"] == 100_000
    assert r["usd"] == pytest.approx(0.3 + 0.2 * 3 * 1.25 + 0.7 * 3 * 0.1 + 1.5)
    assert r["usd_no_cache"] == pytest.approx(3.0 + 1.5)
    assert C.case_cost(c, p, "1h")["usd"] == pytest.approx(0.3 + 0.2 * 3 * 2 + 0.21 + 1.5)
    assert C.case_cost({"input_tokens": 10, "output_tokens": 0}, p)["usd"] == pytest.approx(3e-5)
    with pytest.raises(ValueError):
        C.case_cost({"input_tokens": 1, "cache_read_input_tokens": 5}, p)


def test_run_cost(tmp_path):
    d = tmp_path / "r"
    d.mkdir()
    (d / "run.json").write_text(json.dumps({"run_id": "r", "arm": "A2", "provider": {
        "name": "sonnet-4.6", "prompt_caching": {"ttl": "5m"}}}), encoding="utf-8")
    recs = [{"case_id": f"c{i}", "model": "sonnet-4.6",
             "counters": {"input_tokens": 1000, "cache_read_input_tokens": 800,
                          "cache_creation_input_tokens": 100, "output_tokens": 10}}
            for i in range(2)]
    (d / "cases.jsonl").write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    res = C.run_cost(d, C.load_prices())
    assert res["n"] == 2 and res["prompt_caching_ttl"] == "5m"
    one = (100 * 3 + 100 * 3 * 1.25 + 800 * 3 * 0.1 + 10 * 15) / 1e6
    assert res["usd_per_case"] == pytest.approx(one)
    assert C.main([str(d)]) == 0
