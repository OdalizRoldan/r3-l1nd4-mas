"""Offline tests for the B0 chance baseline (spec 008 RCE-007)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent_v2.baselines.chance import (build, case_dir, expected_hits, metric_candidates,
                                       metric_file, rcaeval_window_candidates,
                                       trace_candidates)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class ExpectedHitsTest(unittest.TestCase):
    def test_matches_rcaeval_formula(self):
        self.assertEqual(expected_hits(10, True), [0.1, 0.2, 0.3, 0.4, 0.5])

    def test_fewer_candidates_than_k_saturates(self):
        self.assertEqual(expected_hits(3, True), [1 / 3, 2 / 3, 1.0, 1.0, 1.0])

    def test_answer_absent_or_empty_counts_zero(self):
        self.assertEqual(expected_hits(10, False), [0.0] * 5)
        self.assertEqual(expected_hits(0, True), [0.0] * 5)


class CandidatesTest(unittest.TestCase):
    def test_metric_candidates_fold_like_the_scorer(self):
        cols = ["time", "carts_cpu", "carts_mem", "carts-db_cpu", "front-end_latency-50",
                "front-end_latency-90", "redis_diskio", "time.1"]
        self.assertEqual(metric_candidates(cols), ["carts", "front-end", "redis"])

    def test_latency50_only_service_is_not_a_candidate(self):
        self.assertEqual(metric_candidates(["time", "a_latency-50", "b_cpu"]), ["b"])

    def test_window_drops_constant_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = ["time,a_cpu,b_cpu,c_mem"]
            for t in range(100, 110):
                rows.append(f"{t},{t % 3},5,{'inf' if t == 105 else t}")
            p = _write(Path(tmp) / "simple_metrics.csv", "\n".join(rows) + "\n")
            self.assertEqual(rcaeval_window_candidates(p, inject_time=105, length=1), ["a", "c"])

    def test_trace_candidates_read_service_name_in_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = "traceID,serviceName,duration\n" + "".join(
                f"t{i},{s},1\n" for i, s in enumerate(["x", "y", "x", "z-db", "y"]))
            p = _write(Path(tmp) / "traces.csv", body)
            self.assertEqual(trace_candidates(p, chunksize=2), ["x", "y", "z"])


class BuildTest(unittest.TestCase):
    def test_build_shape_and_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            header = "time,a_cpu,b_cpu,c_cpu,d_cpu\n"
            data = "".join(f"{t},{t},{t % 2},{t % 3},1\n" for t in range(0, 20))
            _write(root / "RE2-XX/a_cpu/1/simple_metrics.csv", header + data)
            _write(root / "RE2-XX/q_mem/1/simple_metrics.csv", header + data)  # q absent
            _write(root / "RE2-XX/a_cpu/1/traces.csv", "serviceName\na\nb\n")
            _write(root / "RE2-XX/q_mem/1/traces.csv", "serviceName\na\nb\n")
            _write(root / "RE2-XX/a_cpu/1/inject_time.txt", "10\n")
            _write(root / "RE2-XX/q_mem/1/inject_time.txt", "10\n")
            rows = [
                {"case_id": "c1", "dataset": "RE2", "system": "XX", "service": "a",
                 "fault": "cpu", "rep": "1", "inject_time": "10"},
                {"case_id": "c2", "dataset": "RE2", "system": "XX", "service": "q",
                 "fault": "mem", "rep": "1", "inject_time": "10"},
            ]
            out = build(rows, root, length=1, log=lambda *a, **k: None)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["error_messages"], {})
        self.assertEqual(out["overall"], out["overall_errors_as_miss"])
        self.assertEqual(out["candidates"]["answer_missing"], ["c2"])
        c1, c2 = out["per_case"]
        self.assertEqual((c1["case_id"], c1["n_candidates"]), ("c1", 4))
        self.assertEqual(c1["hits"], [0.25, 0.5, 0.75, 1.0, 1.0])
        self.assertEqual(c2["hits"], [0.0] * 5)
        self.assertAlmostEqual(out["overall"]["AC@1"], 0.125)
        self.assertAlmostEqual(out["by_fault"]["cpu"]["Avg@5"], 0.7)
        # d_cpu is constant in the window, so RCAEval would count 3 candidates
        self.assertEqual(c1["rcaeval_window"]["n_candidates"], 3)
        self.assertEqual(c1["trace_services"]["hits"], [0.5, 1.0, 1.0, 1.0, 1.0])
        self.assertEqual(out["secondary"]["trace_services"]["answer_missing"], ["c2"])


class Re1Re3LayoutTest(unittest.TestCase):
    def test_metric_file_follows_rcaeval_metric_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "re2/simple_metrics.csv", "time\n")
            _write(root / "re1ob/data.csv", "time\n")
            _write(root / "re1ss/data.csv", "time\n")
            _write(root / "re1ss/simple_data.csv", "time\n")
            self.assertEqual(metric_file(root / "re2").name, "simple_metrics.csv")
            self.assertEqual(metric_file(root / "re1ob").name, "data.csv")
            self.assertEqual(metric_file(root / "re1ss").name, "simple_data.csv")

    def test_batch_folder_holds_reps_beyond_the_first_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "RE3-TT/s_f3/3").mkdir(parents=True)
            (root / "RE3-TT/s_f3_1/2").mkdir(parents=True)
            row = {"dataset": "RE3", "system": "TT", "service": "s", "fault": "f3"}
            self.assertEqual(case_dir(root, {**row, "rep": "3"}), root / "RE3-TT/s_f3/3")
            self.assertEqual(case_dir(root, {**row, "rep": "5"}), root / "RE3-TT/s_f3_1/2")

    def test_header_only_traces_and_wrong_inject_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root / "RE3-SS/a_f1/1/simple_metrics.csv",
                   "time,a_cpu,b_cpu\n" + "".join(f"{t},{t},{t % 2}\n" for t in range(20)))
            _write(root / "RE3-SS/a_f1/1/traces.csv", "traceID,serviceName\n")
            _write(root / "RE3-SS/a_f1/1/inject_time.txt", "10\n")
            row = {"case_id": "c1", "dataset": "RE3", "system": "SS", "service": "a",
                   "fault": "f1", "rep": "1", "inject_time": "10"}
            out = build([row], root, length=1, log=lambda *a, **k: None)
            self.assertNotIn("trace_services", out["secondary"])
            self.assertEqual(out["per_case"][0]["hits"], [0.5, 1.0, 1.0, 1.0, 1.0])
            with self.assertRaises(RuntimeError):
                build([{**row, "inject_time": "11"}], root, length=1, log=lambda *a, **k: None)


if __name__ == "__main__":
    unittest.main()
