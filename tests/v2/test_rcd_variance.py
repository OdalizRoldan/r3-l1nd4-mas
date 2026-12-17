"""RCD run-to-run variance summary (spec 008 §4, CE3)."""
from __future__ import annotations

import json

import pytest

import agent_v2.baselines.rcd_variance as rv


def _result(ac1: float, n: int = 90, errors: int = 0) -> dict:
    view = {"n": n, **{m: ac1 for m in rv.METRICS}}
    return {"provenance": {"run_date_utc": "2026-12-01T00:00:00+00:00"},
            "cross_check_vs_rcaeval_output": {"matches": True},
            "overall": view, "overall_errors_as_miss": {**view, "n": 90},
            "errors": [f"c{i}" for i in range(errors)]}


def _write(base, rel, d):
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d), encoding="utf-8")


@pytest.fixture
def tree(tmp_path, monkeypatch):
    base = tmp_path / "experiments/v2/baselines"
    monkeypatch.setattr(rv, "ROOT", tmp_path)
    monkeypatch.setattr(rv, "BASE", base)
    _write(base, "ds/rcd.json", _result(0.30))
    _write(base, "rcd_variance/rep10/ds/rcd.json", _result(0.10, errors=2))
    _write(base, "rcd_variance/rep2/ds/rcd.json", _result(0.20, errors=1))
    return base


def test_rep1_first_then_numeric_order(tree):
    files = rv.run_files("ds")
    assert [f.parts[-3] for f in files] == ["baselines", "rep2", "rep10"]


def test_stats_over_runs(tree):
    s = rv.summarise(rv.run_files("ds"))
    assert s["n_runs"] == 3
    st = s["stats"]["overall"]["AC@1"]
    assert st["mean"] == pytest.approx(0.20)
    assert (st["min"], st["max"]) == (0.10, 0.30)
    assert st["sd"] == pytest.approx(0.10)
    assert [r["n_errors"] for r in s["runs"]] == [0, 1, 2]
    assert all(len(r["sha256"]) == 64 for r in s["runs"])


def test_refuses_fewer_than_three_runs(tree):
    (tree / "rcd_variance/rep10/ds/rcd.json").unlink()
    with pytest.raises(SystemExit, match=">= 3"):
        rv.main(["--dataset", "ds"])


def test_summary_file_written(tree):
    assert rv.main(["--dataset", "ds"]) == 0
    out = json.loads((tree / "rcd_variance/summary/ds_rcd.json").read_text(encoding="utf-8"))
    assert out["method"] == "rcd" and out["dataset"] == "ds" and out["n_runs"] == 3


def test_legacy_file_without_errors_view(tree):
    legacy = _result(0.30)
    del legacy["overall_errors_as_miss"]
    _write(tree, "ds/rcd.json", legacy)
    s = rv.summarise(rv.run_files("ds"))
    assert s["runs"][0]["overall_errors_as_miss"]["AC@1"] == pytest.approx(0.30)


def test_legacy_file_with_failures_refused(tree):
    legacy = _result(0.30, errors=1)
    del legacy["overall_errors_as_miss"]
    _write(tree, "ds/rcd.json", legacy)
    with pytest.raises(SystemExit):
        rv.summarise(rv.run_files("ds"))
