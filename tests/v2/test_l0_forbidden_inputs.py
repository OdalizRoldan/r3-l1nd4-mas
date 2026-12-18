"""Leak test, forbidden inputs (RCE-003/RCE-004): the L0 cache builder never opens an
answer-bearing file of a case folder (RE3-SS ``root_cause.txt``), and a header-only
``traces.csv`` (RE3-SS) counts as absent."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent_v2.data.rcaeval import discover_cases
from agent_v2.evidence import cache as C
from agent_v2.perturbation.leak_test import FORBIDDEN_CASE_FILES, assert_not_forbidden_input
from tests.v2.test_evidence_l0 import T_INJ, log_frame, metrics_frame

REPO = Path(__file__).resolve().parents[2]
SENTINEL = "zzrootcausesentinelqq"
TRACE_HEADER = ("traceID,spanID,flags,operationName,startTimeMillis,startTime,duration,"
                "statusCode,serviceName,methodName,parentSpanID\n")


def _re3_ss_case(root: Path, *, root_cause: bool, header_only_traces: bool) -> Path:
    d = root / "RE3-SS" / "carts_f1" / "1"
    d.mkdir(parents=True)
    (d / "inject_time.txt").write_text(str(T_INJ))
    metrics_frame({"carts": (1.0, 5.0, 120), "orders": (1.0, 0.0, 0),
                   "front-end": (2.0, 0.0, 0)}).to_csv(d / "metrics.csv", index=False)
    rows = [(t + 0.5, "carts", f"GET /carts user {t % 7} ok") for t in range(-600, 600, 3)]
    rows += [(t + 0.25, "carts", f"WARN request method POST not supported {t}")
             for t in range(60, 600, 2)]
    log_frame(rows).to_csv(d / "logs.csv", index=False)
    if header_only_traces:
        (d / "traces.csv").write_text(TRACE_HEADER)
    if root_cause:
        (d / "root_cause.txt").write_text(f"02:51,{T_INJ}000000000,carts,\"{SENTINEL} carts\"\n")
    return d


def test_root_cause_txt_is_a_forbidden_input():
    assert "root_cause.txt" in FORBIDDEN_CASE_FILES
    with pytest.raises(AssertionError, match="forbidden input"):
        assert_not_forbidden_input(Path("RE3-SS/carts_f1/1/root_cause.txt"))
    with pytest.raises(AssertionError):
        assert_not_forbidden_input("x/ROOT_CAUSE.TXT")
    assert_not_forbidden_input(Path("RE3-SS/carts_f1/1/logs.csv"))


def test_builder_inputs_are_allow_listed_and_disjoint_from_forbidden():
    assert set(C.INPUT_FILES) == {"inject_time.txt", "metrics.csv", "logs.csv", "traces.csv"}
    assert not set(C.INPUT_FILES) & FORBIDDEN_CASE_FILES


_PROBE = r"""
import json, os, sys
opened = []
def hook(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        opened.append(os.fsdecode(args[0]))
sys.addaudithook(hook)
from pathlib import Path
from agent_v2.data.rcaeval import discover_cases
from agent_v2.evidence import cache as C
case = discover_cases(Path(sys.argv[1]))[0]
out = C.dumps(C.build(case))
sys.stdout.write(json.dumps({"opened": [p for p in opened if "carts_f1" in p], "out": out}))
"""


def test_builder_never_opens_root_cause_txt(tmp_path):
    root = tmp_path / "data"
    _re3_ss_case(root, root_cause=True, header_only_traces=True)
    r = subprocess.run([sys.executable, "-c", _PROBE, str(root)], cwd=REPO, capture_output=True,
                       text=True, check=True)
    res = json.loads(r.stdout)
    names = {Path(p).name for p in res["opened"]}
    assert "root_cause.txt" not in names
    assert names <= set(C.INPUT_FILES), names
    assert {"inject_time.txt", "metrics.csv", "logs.csv"} <= names
    assert SENTINEL not in res["out"]


def test_header_only_traces_count_as_absent(tmp_path):
    a = discover_cases(_re3_ss_case(tmp_path / "a", root_cause=True,
                                    header_only_traces=True).parents[2])[0]
    b = discover_cases(_re3_ss_case(tmp_path / "b", root_cause=False,
                                    header_only_traces=False).parents[2])[0]
    da, db = C.build(a), C.build(b)
    assert da["availability"] == {"logs": True, "traces": False, "trace_error_rate": False}
    assert da["traces"] == {} and da["g_obs"] == {"strict": [], "extended": []}
    assert "traces" not in da["provenance"]["inputs_sha256"]
    assert C.dumps(da) == C.dumps(db)
    assert "carts" in da["anomalous_candidates"]


def test_has_rows(tmp_path):
    f = tmp_path / "t.csv"
    assert not C.has_rows(f)
    f.write_text(TRACE_HEADER)
    assert not C.has_rows(f)
    f.write_text(TRACE_HEADER + "\n\n")
    assert not C.has_rows(f)
    f.write_text(TRACE_HEADER + "a,b\n")
    assert C.has_rows(f)
