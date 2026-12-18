"""Seeded run order and retry after infrastructure errors (spec 008 plan §3; preregistration
OPEN-11, OPEN-19). Offline: fake exceptions, a scripted fake chat model, no API calls."""
from __future__ import annotations

import json
import re

import anthropic
import httpx
import openai
import pytest
import requests

from agent_v2 import run_policy as RP
from agent_v2 import runner as R
from tests.v2.test_single_agent import FakeModel, FakeProvider, answer, make_cache, text

REQ = httpx.Request("POST", "http://example.invalid/v1/chat/completions")


def _status(sdk, code: int, msg: str = "boom"):
    return sdk.APIStatusError(msg, response=httpx.Response(code, request=REQ), body=None)


# --- order -----------------------------------------------------------------------------

IDS = [f"c{i:010x}" for i in range(30)]


def test_order_is_deterministic_and_a_permutation():
    o1 = RP.run_order(IDS, 20261218, "A2", "gpt-oss-120b", 1)
    assert o1 == RP.run_order(list(reversed(IDS)), 20261218, "A2", "gpt-oss-120b", 1)
    assert sorted(o1) == sorted(IDS) and o1 != sorted(IDS)
    others = [RP.run_order(IDS, 20261218, "A4", "gpt-oss-120b", 1),
              RP.run_order(IDS, 20261218, "A2", "claude-sonnet-4-6", 1),
              RP.run_order(IDS, 20261218, "A2", "gpt-oss-120b", 2),
              RP.run_order(IDS, 1, "A2", "gpt-oss-120b", 1)]
    assert all(o != o1 for o in others)


def test_order_pinned():
    # Changing the derivation changes every frozen order: this pin makes it a visible change.
    assert RP.derived_seed(20261218, "A2", "gpt-oss-120b", 1) == int(
        __import__("hashlib").sha256(b"20261218|A2|gpt-oss-120b|1").hexdigest()[:16], 16)
    rec = RP.order_record(["b", "a"], 7, "A1", "m", 3)
    assert rec["order_sha256"] == RP.order_sha256(["b", "a"]) and rec["n"] == 2
    assert rec["seed"] == 7 and rec["rep"] == 3


# --- classification ----------------------------------------------------------------------

@pytest.mark.parametrize("exc", [
    ConnectionError("reset"),
    TimeoutError(),
    httpx.ConnectError("refused", request=REQ),
    httpx.ReadTimeout("slow", request=REQ),
    httpx.RemoteProtocolError("peer closed", request=REQ),
    requests.ConnectionError("x"),
    requests.Timeout("x"),
    openai.APIConnectionError(request=REQ),
    openai.APITimeoutError(request=REQ),
    anthropic.APIConnectionError(request=REQ),
    _status(openai, 500), _status(openai, 502), _status(openai, 503), _status(openai, 504),
    _status(openai, 429), _status(openai, 408),
    _status(anthropic, 529), _status(anthropic, 500), _status(anthropic, 429),
    _status(openai, 404, "The endpoint abc.ngrok-free.app is offline. ERR_NGROK_3200"),
])
def test_infrastructure_errors(exc):
    c = RP.classify_exception(exc)
    assert c["error_kind"] == RP.INFRA, c


@pytest.mark.parametrize("exc", [
    _status(openai, 400, "maximum context length exceeded"),
    _status(openai, 401), _status(anthropic, 403),
    _status(openai, 404, "model gpt-oss-120b not found"),
    _status(openai, 422),
    ValueError("bad tool args"), KeyError("x"), TypeError("x"),
    FileNotFoundError("no L0 cache"),
    RuntimeError("VLLM_BASE_URL is not set (environment or .env)"),
    RecursionError(),
])
def test_non_infrastructure_errors(exc):
    assert RP.classify_exception(exc)["error_kind"] == RP.NON_INFRA


def test_wrapped_infrastructure_error_is_found_in_the_chain():
    try:
        try:
            raise httpx.ConnectError("refused", request=REQ)
        except httpx.ConnectError as inner:
            raise RuntimeError("graph step failed") from inner
    except RuntimeError as e:
        c = RP.classify_exception(e)
    assert c["error_kind"] == RP.INFRA and c["error_class"] == "builtins.RuntimeError"
    assert RP.classify_exception(_status(openai, 503))["status_code"] == 503


# --- retry loop --------------------------------------------------------------------------

def _rec(outcome, kind=None, cls="x.Err"):
    r = {"case_id": "c1", "outcome": outcome, "latency_s": 1.0, "ranking": [], "errors": []}
    if outcome == "error":
        r.update(errors=["Err: boom"], error_class=cls)
        if kind:
            r["error_kind"] = kind
    return r


def _script(*recs):
    it = iter(recs)
    calls = []

    def run_one():
        calls.append(1)
        return next(it), [{"n": len(calls)}]
    return run_one, calls


@pytest.mark.parametrize("final", ["scored", "abstain", "format_failure", "no_incident"])
def test_model_outcomes_are_never_retried(final):
    run_one, calls = _script(_rec(final))
    rec, _ = R.run_with_retry(run_one, 3, 0)
    assert len(calls) == 1 and rec["n_attempts"] == 1 and rec["outcome"] == final


def test_non_infrastructure_error_and_budget_error_not_retried():
    for r in (_rec("error", RP.NON_INFRA), _rec("error")):     # budget: no error_kind
        run_one, calls = _script(r)
        rec, _ = R.run_with_retry(run_one, 3, 0)
        assert len(calls) == 1 and rec["attempts"][0]["error_kind"] == RP.NON_INFRA


def test_infrastructure_error_retried_then_succeeds():
    run_one, calls = _script(_rec("error", RP.INFRA, "openai.APIConnectionError"),
                             _rec("scored"))
    sleeps, seen = [], []
    rec, transcript = R.run_with_retry(run_one, 3, 5, sleep=sleeps.append,
                                       on_retry=lambda n, r, t: seen.append(n))
    assert len(calls) == 2 and sleeps == [5] and seen == [1] and transcript == [{"n": 2}]
    assert rec["outcome"] == "scored" and rec["n_attempts"] == 2
    assert rec["attempts"][0]["error_class"] == "openai.APIConnectionError"
    assert rec["attempts"][1] == {"attempt": 2, "outcome": "scored", "latency_s": 1.0}


def test_all_attempts_fail_stays_error():
    run_one, calls = _script(*[_rec("error", RP.INFRA) for _ in range(5)])
    rec, _ = R.run_with_retry(run_one, 3, 0)
    assert len(calls) == 3 and rec["outcome"] == "error" and rec["n_attempts"] == 3
    assert [a["error_kind"] for a in rec["attempts"]] == [RP.INFRA] * 3
    run_one, calls = _script(_rec("error", RP.INFRA))
    rec, _ = R.run_with_retry(run_one, 1, 0)                 # retries off
    assert len(calls) == 1 and rec["n_attempts"] == 1
    with pytest.raises(ValueError):
        R.run_with_retry(run_one, 0, 0)


def test_run_case_classifies_provider_exceptions(tmp_path):
    from tests.v2.test_single_agent import _cfg, _row
    row = _row()
    (tmp_path / f"{row['case_id']}.json").write_text(json.dumps(make_cache(row["case_id"])))

    class Boom(FakeModel):
        def _next(self, messages, tools):
            raise openai.APIConnectionError(request=REQ)
    rec, _ = R.run_case(row, {"knowledge": "none", "l3": True}, _cfg(), FakeProvider(Boom([])),
                        tmp_path / "data", tmp_path, {}, {})
    assert rec["outcome"] == "error" and rec["error_kind"] == RP.INFRA
    assert rec["error_class"] == "openai.APIConnectionError"
    rec, _ = R.run_case(_row(), {"knowledge": "none", "l3": True}, _cfg(),
                        FakeProvider(FakeModel([])), tmp_path / "data", tmp_path / "nocache",
                        {}, {})
    assert rec["outcome"] == "error" and rec["error_kind"] == RP.NON_INFRA   # missing cache


# --- runner end to end -------------------------------------------------------------------

@pytest.fixture
def setup(tmp_path, monkeypatch):
    rows = [r for r in R.read_cases() if r["split"] == "dev" and r["system"] == "OB"][:5]
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    for r in rows:
        (cache_dir / f"{r['case_id']}.json").write_text(json.dumps(make_cache(r["case_id"])))
    state = {"fail": {}, "order": []}

    def policy(messages):
        cid = re.search(r'"case_id": "(c[0-9a-f]+)"', messages[1].content).group(1)
        state["order"].append(cid)
        if state["fail"].get(cid, 0) > 0:
            state["fail"][cid] -= 1
            raise httpx.ConnectError("tunnel dropped", request=REQ)
        return text(answer(cid, ["paymentservice"]))
    model = FakeModel(policy)
    import agent_v2.providers.base as pb

    class Prov(FakeProvider):
        spec = type("S", (), {"provider": "openai_compat"})()

        def describe(self):
            return {"name": "fake"}
    monkeypatch.setattr(pb, "make_provider", lambda name: Prov(model))
    args = ["--arm", "dev-single-none", "--model", "fake", "--system", "OB", "--limit", "5",
            "--run-id", "t", "--runs-dir", str(tmp_path / "runs"), "--cache-dir", str(cache_dir),
            "--retry-wait-s", "0"]
    return rows, state, args, tmp_path / "runs/t"


def _recs(run_dir):
    return [json.loads(l) for l in (run_dir / "cases.jsonl").read_text().splitlines()]


def test_runner_runs_in_seeded_order_and_records_it(setup):
    rows, state, args, run_dir = setup
    R.main(args)
    meta = json.loads((run_dir / "run.json").read_text())
    expected = RP.run_order([r["case_id"] for r in rows], RP.ORDER_SEED, "dev-single-none",
                            "fake", 1)
    assert state["order"] == expected == meta["run_order"]["order"]
    assert meta["run_order"]["seed"] == 20261218 and meta["run_order"]["rep"] == 1
    assert meta["run_order"]["order_sha256"] == RP.order_sha256(expected)
    assert meta["retry_policy"] == {"max_attempts": 3, "wait_s": 0.0, "retry_on": RP.INFRA,
                                    "classification_version": RP.RETRY_POLICY_VERSION}
    assert [r["case_id"] for r in _recs(run_dir)] == expected
    assert all(r["n_attempts"] == 1 for r in _recs(run_dir))
    # another repetition: another order, same config hashes (macros.py requires them equal)
    R.main([*args[:args.index("--run-id")], "--run-id", "t2", *args[args.index("--run-id") + 2:],
            "--rep", "2"])
    meta2 = json.loads((run_dir.parent / "t2/run.json").read_text())
    assert meta2["run_order"]["order"] != expected
    assert meta2["config_sha256"] == meta["config_sha256"]
    summary = json.loads((run_dir / "summary.json").read_text())
    summary2 = json.loads((run_dir.parent / "t2/summary.json").read_text())
    assert summary["primary"] == summary2["primary"]              # scoring ignores order


def test_runner_resume_continues_order_and_refuses_other_seed(setup):
    rows, state, args, run_dir = setup
    expected = RP.run_order([r["case_id"] for r in rows], RP.ORDER_SEED, "dev-single-none",
                            "fake", 1)
    R.main(args)
    lines = (run_dir / "cases.jsonl").read_text().splitlines()
    (run_dir / "cases.jsonl").write_text("\n".join(lines[:2]) + "\n")   # interrupted run
    state["order"].clear()
    R.main(args)
    assert state["order"] == expected[2:]
    assert [r["case_id"] for r in _recs(run_dir)] == expected
    with pytest.raises(SystemExit, match="order seed"):
        R.main(args + ["--order-seed", "1"])
    with pytest.raises(SystemExit, match="order seed"):
        R.main(args + ["--rep", "2"])
    with pytest.raises(SystemExit, match="retry policy"):
        R.main(args + ["--max-attempts", "1"])
    R.main(args + ["--order-seed", "1", "--fresh"])              # a fresh run may change it


def test_runner_resumes_runs_made_before_seeded_order(setup):
    rows, state, args, run_dir = setup
    R.main(args)
    meta = json.loads((run_dir / "run.json").read_text())
    del meta["run_order"], meta["retry_policy"]                 # as the existing dev runs
    (run_dir / "run.json").write_text(json.dumps(meta))
    lines = (run_dir / "cases.jsonl").read_text().splitlines()
    (run_dir / "cases.jsonl").write_text("\n".join(lines[:3]) + "\n")
    R.main(args)
    meta = json.loads((run_dir / "run.json").read_text())
    assert "registry order" in meta["run_order"]["note"] and len(_recs(run_dir)) == 5


def test_runner_retries_infrastructure_errors(setup):
    rows, state, args, run_dir = setup
    ids = [r["case_id"] for r in rows]
    state["fail"] = {ids[0]: 1, ids[1]: 5}       # one recovers, one exhausts its attempts
    R.main(args)
    recs = {r["case_id"]: r for r in _recs(run_dir)}
    assert len(recs) == 5
    ok = recs[ids[0]]
    assert ok["outcome"] == "scored" and ok["n_attempts"] == 2
    assert ok["attempts"][0]["error_kind"] == RP.INFRA
    assert ok["attempts"][0]["error_class"] == "httpx.ConnectError"
    bad = recs[ids[1]]
    assert bad["outcome"] == "error" and bad["n_attempts"] == 3
    assert bad["error_kind"] == RP.INFRA
    assert (run_dir / f"transcripts/{ids[1]}.attempt2.json").exists()
    assert all(recs[c]["n_attempts"] == 1 for c in ids[2:])
