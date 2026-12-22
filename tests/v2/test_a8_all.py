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


def _repo_with_cases(tmp_path, monkeypatch, variants: tuple[str, ...]):
    """Two RE2-OB cases with a cache in each variant folder; returns the cache root."""
    root = tmp_path / "cache"
    rows = [{"case_id": "c1", "dataset": "RE2", "system": "OB", "service": "db", "fault": "cpu",
             "split": "test"},
            {"case_id": "c2", "dataset": "RE2", "system": "OB", "service": "co", "fault": "mem",
             "split": "test"}]
    c = cache({"fe": 60, "co": 30, "db": 0, "quiet": None}, True, g_obs=[("fe", "co"), ("co", "db")])
    c["anomalous_entities"] = ["co", "db", "fe", "redis"]
    for v in variants:
        (root / v).mkdir(parents=True)
        for cid in ("c1", "c2"):
            (root / v / f"{cid}.json").write_text(
                json.dumps({**c, "provenance": {"params_sha256": "x"}}), encoding="utf-8")
    csv_dir = tmp_path / "repo" / "experiments" / "v2"
    csv_dir.mkdir(parents=True)
    with open(csv_dir / "cases.csv", "w", encoding="utf-8", newline="") as f:
        f.write(",".join(rows[0]) + "\n")
        for r in rows:
            f.write(",".join(r.values()) + "\n")
    monkeypatch.setattr(A, "REPO", tmp_path / "repo")
    monkeypatch.setattr(A, "declared_edges_for", lambda s: None)
    return root


def test_output_names_keep_main_and_add_the_variant():
    assert A.arm_file("a8") == "a8.json" and A.arm_file("a8b", "main") == "a8b.json"
    assert A.arm_file("a8b", "control360") == "a8b_control360.json"
    assert A.summary_name("RE2") == "a8_summary.json"
    assert A.summary_name("RE3") == "a8_summary_re3.json"
    assert A.summary_name("RE2", "case360") == "a8_summary_case360.json"
    assert A.summary_name("RE3", "control360") == "a8_summary_re3_control360.json"


def test_unknown_variant_is_refused(tmp_path):
    import pytest
    with pytest.raises(SystemExit):
        A.main(["--cache-root", str(tmp_path), "--out-root", str(tmp_path), "--variant", "w900"])


def test_window_stats_counts_anomalies_and_top1_verdicts():
    # db has the earliest onset; fe and co are rejected by the earlier anomaly downstream,
    # quiet has no anomaly: only db survives L3.
    c = cache({"fe": 60, "co": 30, "db": 0, "quiet": None}, True, g_obs=[("fe", "co"), ("co", "db")])
    c["anomalous_entities"] = ["co", "db", "fe", "redis"]
    w = A.window_stats(c, L3, declared=None)
    assert (w["n_anomalous_entities"], w["n_anomalous_candidates"], w["n_candidates"]) == (4, 3, 4)
    assert w["a8_top1"] == "db" and w["a8_top1_verdict"] == "CONFIRMED"
    assert w["a8b_top1"] == "db" and w["a8b_len"] == 1
    assert w["anomalous_verdicts"] == {"CONFIRMED": 1, "REJECTED": 2}
    s = A.window_summary([w, {**w, "a8b_top1_verdict": None, "a8b_len": 0}])
    assert s["n_windows"] == 2 and s["a8b_empty"] == 1
    assert s["a8b_top1_verdict"] == {"CONFIRMED": 1, "INCONCLUSIVE": 0, "REJECTED": 0, "empty": 1}
    assert s["anomalous_entities"]["median"] == 4 and s["anomalous_entities"]["zero"] == 0


def test_variant_option_writes_separate_files_and_window_block(tmp_path, monkeypatch):
    """--variant control360 reads cache_root/control360, writes a8_control360.json etc. and
    a8_summary_control360.json, never touches the main files, and re-scores the main files
    on the same cases in the variant summary."""
    root = _repo_with_cases(tmp_path, monkeypatch, ("main", "control360"))
    out = tmp_path / "out"
    assert A.main(["--cache-root", str(root), "--out-root", str(out), "--systems", "OB"]) == 0
    main_a8 = (out / "re2-ob" / "a8.json").read_bytes()
    main_sum = (out / "a8_summary.json").read_bytes()
    assert "l0_window" not in json.loads(main_a8)["l3"]
    assert "window" not in json.loads(main_a8)["provenance"]
    assert A.main(["--cache-root", str(root), "--out-root", str(out), "--systems", "OB",
                   "--variant", "control360"]) == 0
    assert (out / "re2-ob" / "a8.json").read_bytes() == main_a8
    assert (out / "a8_summary.json").read_bytes() == main_sum
    d = json.loads((out / "re2-ob" / "a8b_control360.json").read_text(encoding="utf-8"))
    assert d["provenance"]["variant"] == "control360"
    assert d["provenance"]["window"] == {"anchor": -360, "w_n": 360, "w_a": 360}
    assert "healthy control" in d["provenance"]["note"]
    assert d["l3"]["l0_window"]["n_windows"] == 2
    assert all("l0_window" in p for p in d["per_case"])
    s = json.loads((out / "a8_summary_control360.json").read_text(encoding="utf-8"))
    assert s["variant"] == "control360" and "healthy control" in s["note"]
    assert set(s["accuracy"]["OB"]) == {"a8", "a8b", "a8_main", "a8b_main"}
    assert s["l0_window"]["OB"]["anomalous_entities"]["median"] == 4


def test_variant_manifest_mismatch_is_refused(tmp_path, monkeypatch):
    import pytest
    root = _repo_with_cases(tmp_path, monkeypatch, ("case360",))
    m = tmp_path / "m.json"
    m.write_text(json.dumps({"variant": "main", "cases": []}), encoding="utf-8")
    with pytest.raises(SystemExit):
        A.main(["--cache-root", str(root), "--out-root", str(tmp_path / "out"), "--variant",
                "case360", "--manifest", str(m)])
