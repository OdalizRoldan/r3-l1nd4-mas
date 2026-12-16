"""RCE-011 development-run report: dev split only, metrics from cases.jsonl (offline)."""
from __future__ import annotations

import json

import pytest

from agent_v2 import runner as R
from agent_v2.tuning_report import report


def _write(run_dir, recs):
    run_dir.mkdir(parents=True)
    (run_dir / "cases.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))


def _rec(cid, ranking, validation="confirmed", outcome="scored"):
    return {"case_id": cid, "outcome": outcome, "ranking": ranking, "errors": [],
            "output": {"validation": validation}, "l3_rounds": 0,
            "counters": {"llm_calls": 3, "tool_calls": 2, "input_tokens": 100,
                         "output_tokens": 10, "wall_clock_s": 1.0}}


def test_report_counts_hits_and_confirmed_wrong(tmp_path):
    rows = [r for r in R.read_cases() if r["split"] == "dev"][:2]
    reg = {r["case_id"]: r for r in rows}
    wrong = next(s for s in ("frontend", "adservice") if s != rows[1]["service"])
    _write(tmp_path / "run", [_rec(rows[0]["case_id"], [rows[0]["service"]]),
                              _rec(rows[1]["case_id"], [wrong, rows[1]["service"]])])
    r = report(tmp_path / "run", reg)
    assert r["AC@1"] == 0.5 and r["AC@3"] == 1.0
    assert r["rank1_confirmed_wrong"] == 1 and r["rank1_confirmed_right"] == 1
    assert r["counters"]["input_tokens"]["mean"] == 100


def test_report_refuses_test_cases(tmp_path):
    row = next(r for r in R.read_cases() if r["split"] == "test")
    _write(tmp_path / "run", [_rec(row["case_id"], [row["service"]])])
    with pytest.raises(SystemExit):
        report(tmp_path / "run", {row["case_id"]: row})
