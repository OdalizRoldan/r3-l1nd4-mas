"""L0 cache manifest (RCE-004): schema l0-cache-manifest/1 from a built cache."""
from __future__ import annotations

import json

import pytest

from agent_v2.evidence import manifest as MF


def _cache(d, cid, system, *, traces, crlf=False):
    doc = {"variant": "main", "system": system,
           "availability": {"logs": True, "traces": traces, "trace_error_rate": False},
           "anomalous_entities": ["a", "b"], "evidence": [{"id": 1}],
           "provenance": {"params_sha256": "p", "inputs_sha256": {"metrics": "m"}}}
    text = json.dumps(doc, indent=1) + "\n"
    (d / f"{cid}.json").write_bytes(text.replace("\n", "\r\n" if crlf else "\n").encode())
    return text


def test_manifest_fields_counts_and_lf_hash(tmp_path):
    d = tmp_path / "main"
    d.mkdir()
    lf = _cache(d, "c2", "SS", traces=False, crlf=True)
    _cache(d, "c1", "TT", traces=True)
    rows = [{"case_id": "c2", "system": "SS"}, {"case_id": "c1", "system": "TT"}]
    m = MF.build_manifest(rows, d, "RE3", "main", "abc")
    assert m["schema"] == "l0-cache-manifest/1" and m["n_cases"] == 2
    assert [c["case_id"] for c in m["cases"]] == ["c1", "c2"]
    assert m["availability_counts"] == {"SS.logs": 1, "SS.trace_error_rate": 0, "SS.traces": 0,
                                        "TT.logs": 1, "TT.trace_error_rate": 0, "TT.traces": 1}
    assert m["cases_per_system"] == {"SS": 1, "TT": 1} and m["params_sha256"] == ["p"]
    c2 = m["cases"][1]
    assert (c2["n_anomalous"], c2["n_evidence"]) == (2, 1)
    import hashlib
    assert c2["sha256"] == hashlib.sha256(lf.encode()).hexdigest()
    assert MF.dumps(m).endswith("}\n")


def test_missing_cache_is_an_error(tmp_path):
    (tmp_path / "main").mkdir()
    with pytest.raises(FileNotFoundError):
        MF.build_manifest([{"case_id": "c9", "system": "OB"}], tmp_path / "main", "RE3", "main", None)
