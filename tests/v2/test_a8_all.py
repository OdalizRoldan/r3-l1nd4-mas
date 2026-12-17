"""A8 / A8b on all cases (spec 008 RCE-007, agent_v2/baselines/a8_all.py).

Offline: synthetic caches only. No LLM, no Memgraph.
"""
from __future__ import annotations

import json

from agent_v2.baselines import a8_all as A
from agent_v2.validation.consistency import FALLBACK, NO_TOPOLOGY, TRACE

L3 = {"g_variant": "strict", "tol_s": 15, "tol_fallback_s": 30}


def cache(onsets: dict, traces: bool, g_obs=()) -> dict:
    return {"system": "XX", "sli": "fe", "candidates": sorted(onsets),
            "availability": {"logs": True, "traces": traces, "trace_error_rate": False},
            "entities": {e: {"kind": "service", "onset": t} for e, t in onsets.items()},
            "anomalous_candidates": sorted(e for e, t in onsets.items() if t is not None),
            "g_obs": {"strict": [list(x) for x in g_obs], "extended": [list(x) for x in g_obs]},
            "prerank": [{"service": s} for s in ("db", "fe", "co", "quiet")]}


def test_trace_mode_uses_tol_s_and_a8b_drops_rejected():
    c = cache({"fe": 60, "co": 30, "db": 0, "quiet": None}, True,
              g_obs=[("fe", "co"), ("co", "db")])
    r = A.run_case({"service": "db"}, c, L3, declared=None)
    assert r["l3"]["mode"] == TRACE and r["l3"]["tol_s"] == 15
    assert r["a8"]["service_ranking"] == ["db", "fe", "co", "quiet"]
    assert "quiet" not in r["a8b"]["service_ranking"]       # no anomaly -> REJECTED
    assert r["a8b"]["hits"] == [1, 1, 1, 1, 1] and r["true_verdict"] == "CONFIRMED"


def test_fallback_none_uses_tol_fallback_and_only_rejects_quiet_services():
    c = cache({"fe": 60, "co": 30, "db": 0, "quiet": None}, False)
    r = A.run_case({"service": "co"}, c, L3, declared=None)
    assert (r["l3"]["mode"], r["l3"]["topology"], r["l3"]["tol_s"]) == (FALLBACK, NO_TOPOLOGY, 30)
    assert r["a8b"]["service_ranking"] == ["db", "fe", "co"]
    assert r["true_verdict"] == "INCONCLUSIVE"


def test_missing_cache_counts_as_miss(tmp_path, monkeypatch):
    root = tmp_path / "cache"
    (root / "main").mkdir(parents=True)
    rows = [{"case_id": "c1", "dataset": "RE2", "system": "OB", "service": "db", "fault": "cpu",
             "split": "test"},
            {"case_id": "c2", "dataset": "RE2", "system": "OB", "service": "db", "fault": "cpu",
             "split": "dev"}]
    c = cache({"fe": 60, "co": 30, "db": 0, "quiet": None}, True, g_obs=[("fe", "co"), ("co", "db")])
    (root / "main" / "c1.json").write_text(json.dumps({**c, "provenance": {"params_sha256": "x"}}),
                                           encoding="utf-8")
    csv_dir = tmp_path / "repo" / "experiments" / "v2"
    csv_dir.mkdir(parents=True)
    with open(csv_dir / "cases.csv", "w", encoding="utf-8", newline="") as f:
        f.write(",".join(rows[0]) + "\n")
        for r in rows:
            f.write(",".join(r.values()) + "\n")
    monkeypatch.setattr(A, "REPO", tmp_path / "repo")
    monkeypatch.setattr(A, "declared_edges_for", lambda s: None)
    out = tmp_path / "out"
    assert A.main(["--cache-root", str(root), "--out-root", str(out), "--systems", "OB"]) == 0
    d = json.loads((out / "re2-ob" / "a8b.json").read_text(encoding="utf-8"))
    assert d["errors"] == ["c2"] and d["error_details"][0]["case_id"] == "c2"
    assert [c["case_id"] for c in d["per_case"]] == ["c1"] and "hits" in d["per_case"][0]
    assert d["overall"]["n"] == 1 and d["overall"]["AC@1"] == 1.0
    assert d["overall_errors_as_miss"]["n"] == 2 and d["overall_errors_as_miss"]["AC@1"] == 0.5
    assert d["by_split"]["dev"]["AC@1"] == 0.0
    s = json.loads((out / "a8_summary.json").read_text(encoding="utf-8"))
    assert s["OB"]["a8"]["test"]["AC@1"] == 1.0 and s["OB"]["a8"]["dev"]["AC@1"] == 0.0


def test_dataset_option_selects_rows_and_output_folders(tmp_path, monkeypatch):
    """--dataset RE3 reads only RE3 rows and writes re3-<sys>/ and a8_summary_re3.json;
    the RE2 default keeps re2-<sys>/ and a8_summary.json."""
    root = tmp_path / "cache"
    (root / "main").mkdir(parents=True)
    rows = [{"case_id": "c1", "dataset": "RE3", "system": "OB", "service": "db", "fault": "f1",
             "split": "test"},
            {"case_id": "c2", "dataset": "RE2", "system": "OB", "service": "db", "fault": "cpu",
             "split": "test"}]
    c = cache({"fe": 60, "co": 30, "db": 0, "quiet": None}, True, g_obs=[("fe", "co"), ("co", "db")])
    for cid in ("c1", "c2"):
        (root / "main" / f"{cid}.json").write_text(
            json.dumps({**c, "provenance": {"params_sha256": "x"}}), encoding="utf-8")
    csv_dir = tmp_path / "repo" / "experiments" / "v2"
    csv_dir.mkdir(parents=True)
    with open(csv_dir / "cases.csv", "w", encoding="utf-8", newline="") as f:
        f.write(",".join(rows[0]) + "\n")
        for r in rows:
            f.write(",".join(r.values()) + "\n")
    monkeypatch.setattr(A, "REPO", tmp_path / "repo")
    monkeypatch.setattr(A, "declared_edges_for", lambda s: None)
    out = tmp_path / "out"
    assert A.main(["--cache-root", str(root), "--out-root", str(out), "--dataset", "RE3"]) == 0
    d = json.loads((out / "re3-ob" / "a8.json").read_text(encoding="utf-8"))
    assert d["provenance"]["dataset"] == "re3-ob"
    assert [p["case_id"] for p in d["per_case"]] == ["c1"]
    assert d["by_fault"].keys() == {"f1"}
    assert not (out / "re2-ob").exists() and not (out / "a8_summary.json").exists()
    s = json.loads((out / "a8_summary_re3.json").read_text(encoding="utf-8"))
    assert s["OB"]["a8"]["test"]["n"] == 1
    assert A.main(["--cache-root", str(root), "--out-root", str(out)]) == 0
    d2 = json.loads((out / "re2-ob" / "a8.json").read_text(encoding="utf-8"))
    assert [p["case_id"] for p in d2["per_case"]] == ["c2"] and (out / "a8_summary.json").exists()
