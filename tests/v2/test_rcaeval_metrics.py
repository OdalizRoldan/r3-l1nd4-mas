"""Offline tests for the RCAEval-compatible scorer and the baseline result parser."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from agent_v2.baselines.rcaeval_classical import (cross_check, parse_printed_avg5,
                                                  parse_result_name, prepare_run_dir,
                                                  score_results)
from agent_v2.scoring.rcaeval_metrics import hits_at, service_ranks, summarize, to_service


class ScorerTest(unittest.TestCase):
    def test_to_service_folds_indicator_and_db_suffix(self):
        self.assertEqual(to_service("redis_diskio"), "redis")
        self.assertEqual(to_service("ts-order-service_latency"), "ts-order-service")
        self.assertEqual(to_service("ts-order-db_cpu"), "ts-order")  # RCAEval rule
        self.assertEqual(to_service("frontend"), "frontend")

    def test_service_ranks_keep_first_occurrence(self):
        ranks = ["redis_diskio", "checkoutservice_cpu", "checkoutservice_mem",
                 "cartservice_latency", "redis_cpu", "emailservice_mem"]
        self.assertEqual(service_ranks(ranks),
                         ["redis", "checkoutservice", "cartservice", "emailservice"])

    def test_hits_and_summary(self):
        r = ["redis", "checkoutservice", "cartservice", "emailservice"]
        self.assertEqual(hits_at(r, "checkoutservice"), [0, 1, 1, 1, 1])
        self.assertEqual(hits_at(r, "paymentservice"), [0, 0, 0, 0, 0])
        s = summarize([[0, 1, 1, 1, 1], [1, 1, 1, 1, 1]])
        self.assertEqual(s["n"], 2)
        self.assertAlmostEqual(s["AC@1"], 0.5)
        self.assertAlmostEqual(s["Avg@5"], (0.5 + 1 + 1 + 1 + 1) / 5)

    def test_summary_rejects_short_rows(self):
        with self.assertRaises(ValueError):
            summarize([[1, 1]])


class ResultParsingTest(unittest.TestCase):
    def test_result_name_with_dashed_service(self):
        self.assertEqual(parse_result_name("ts-order-service_delay_2.json"),
                         ("ts-order-service", "delay", 2))
        # RE3-TT second batch (ts-route-service_f3_1/<n>), labelled "1-<n>" by RCAEval
        self.assertEqual(parse_result_name("ts-route-service_f3_1-2.json"),
                         ("ts-route-service", "f3", 5))

    def test_parse_printed_avg5(self):
        out = "--- Evaluation results ---\nAvg@5-CPU:   0.64\nAvg@5-SOCKET: 0.67\n---\nAvg speed: 0.17\n"
        self.assertEqual(parse_printed_avg5(out), {"cpu": 0.64, "socket": 0.67})

    def test_score_results_maps_registry_and_cross_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "checkoutservice_cpu_1.json").write_text(json.dumps(
                {"0": ["redis_diskio", "checkoutservice_cpu"]}), encoding="utf-8")
            (d / "emailservice_cpu_1.json").write_text(json.dumps(
                {"0": ["emailservice_cpu"]}), encoding="utf-8")
            (d / "emailservice_mem_1.json").write_text(json.dumps({"error": "x"}), encoding="utf-8")
            reg = [{"case_id": "c1", "dataset": "RE2", "system": "OB", "service": "checkoutservice",
                    "fault": "cpu", "rep": "1"},
                   {"case_id": "c2", "dataset": "RE2", "system": "OB", "service": "emailservice",
                    "fault": "cpu", "rep": "1"},
                   {"case_id": "c3", "dataset": "RE2", "system": "OB", "service": "emailservice",
                    "fault": "mem", "rep": "1"}]
            s = score_results(d, "RE2", "OB", reg)
            self.assertEqual(s["errors"], ["c3"])
            self.assertEqual(s["error_messages"], {"c3": "x"})
            self.assertEqual([c["case_id"] for c in s["per_case"]], ["c1", "c2"])
            self.assertAlmostEqual(s["overall"]["AC@1"], 0.5)
            self.assertEqual(s["overall_errors_as_miss"]["n"], 3)
            self.assertAlmostEqual(s["overall_errors_as_miss"]["AC@1"], 1 / 3)
            ok = cross_check(s["by_fault"], {"cpu": round(s["by_fault"]["cpu"]["Avg@5"], 2)})
            self.assertTrue(ok["matches"])
            bad = cross_check(s["by_fault"], {"cpu": 0.01})
            self.assertFalse(bad["matches"])

    def test_unknown_case_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "adservice_cpu_1.json").write_text(json.dumps({"0": ["adservice_cpu"]}), encoding="utf-8")
            with self.assertRaises(KeyError):
                score_results(d, "RE2", "OB", [])


class Re3Re1Test(unittest.TestCase):
    def test_all_nine_datasets_are_known(self):
        from agent_v2.baselines.rcaeval_classical import DATASETS
        self.assertEqual(DATASETS["re3-tt"], ("RE3", "TT"))
        self.assertEqual(DATASETS["re1-ss"], ("RE1", "SS"))
        self.assertEqual(len(DATASETS), 9)

    def test_re3_batch_results_map_to_registry_reps(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "ts-route-service_f3_1.json").write_text(json.dumps(
                {"0": ["ts-route-service_cpu"]}), encoding="utf-8")
            (d / "ts-route-service_f3_1-1.json").write_text(json.dumps(
                {"0": ["ts-auth-service_cpu", "ts-route-service_mem"]}), encoding="utf-8")
            reg = [{"case_id": f"c{r}", "dataset": "RE3", "system": "TT",
                    "service": "ts-route-service", "fault": "f3", "rep": str(r)} for r in (1, 4)]
            s = score_results(d, "RE3", "TT", reg)
            hits = {c["case_id"]: c["hits"] for c in s["per_case"]}
            self.assertEqual(hits, {"c1": [1] * 5, "c4": [0, 1, 1, 1, 1]})
            self.assertEqual(set(s["by_fault"]), {"f3"})

    def test_all_cases_failed_keeps_the_errors_as_miss_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a_f1_1.json").write_text(json.dumps({"error": "KeyError: 'x'"}), encoding="utf-8")
            reg = [{"case_id": "c1", "dataset": "RE3", "system": "TT", "service": "a",
                    "fault": "f1", "rep": "1"}]
            s = score_results(d, "RE3", "TT", reg)
            self.assertIsNone(s["overall"])
            self.assertEqual(s["by_fault"], {})
            self.assertEqual(s["overall_errors_as_miss"]["n"], 1)
            self.assertEqual(s["overall_errors_as_miss"]["Avg@5"], 0)
            with self.assertRaises(RuntimeError):
                score_results(Path(tmp) / "missing", "RE3", "TT", reg)

    def test_incomplete_dataset_is_refused(self):
        from agent_v2.baselines.rcaeval_classical import check_complete
        reg = [{"case_id": c, "dataset": "RE3", "system": "SS"} for c in ("c1", "c2", "c3")]
        scored = {"per_case": [{"case_id": "c1"}], "errors": ["c2"]}
        with self.assertRaises(SystemExit):
            check_complete(scored, reg, "RE3", "SS")
        check_complete({"per_case": [{"case_id": "c1"}, {"case_id": "c3"}], "errors": ["c2"]},
                       reg, "RE3", "SS")

    @unittest.skipUnless(os.environ.get("RCAEVAL_HOME"), "needs an RCAEval clone (RCAEVAL_HOME)")
    def test_rcaeval_evaluator_agrees_with_project_scorer(self):
        from agent_v2.baselines.rcaeval_classical import rcaeval_evaluator_avg5
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a_f1_1.json").write_text(json.dumps({"0": ["b_cpu", "a-db_mem"]}), encoding="utf-8")
            (d / "a_f1_2.json").write_text(json.dumps({"0": ["a_cpu"]}), encoding="utf-8")
            (d / "a_f2_1.json").write_text(json.dumps({"error": "x"}), encoding="utf-8")
            reg = [{"case_id": f"c{f}{r}", "dataset": "RE3", "system": "OB", "service": "a",
                    "fault": f"f{f}", "rep": str(r)} for f, r in ((1, 1), (1, 2), (2, 1))]
            s = score_results(d, "RE3", "OB", reg)
            printed = rcaeval_evaluator_avg5(Path(os.environ["RCAEVAL_HOME"]), d)
            self.assertEqual(printed, {"f1": 0.9})
            self.assertTrue(cross_check(s["by_fault"], printed)["matches"])


class ResumeTest(unittest.TestCase):
    KEY = {"method": "circa", "dataset": "re2-tt", "length": 20, "venv": ".venv"}

    def _setup(self, tmp):
        run_dir, marker = Path(tmp) / "results", Path(tmp) / "run.json"
        run_dir.mkdir()
        (run_dir / "a_cpu_1.json").write_text("{}", encoding="utf-8")
        return run_dir, marker

    def test_no_marker_starts_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir, marker = self._setup(tmp)
            state = prepare_run_dir(run_dir, marker, self.KEY, fresh=False)
            self.assertEqual(list(run_dir.glob("*.json")), [])
            self.assertEqual(state["segments"], 1)

    def test_same_key_resumes_and_keeps_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir, marker = self._setup(tmp)
            marker.write_text(json.dumps({"key": self.KEY, "wall_seconds": 12.0, "segments": 1}))
            state = prepare_run_dir(run_dir, marker, self.KEY, fresh=False)
            self.assertEqual(len(list(run_dir.glob("*.json"))), 1)
            self.assertEqual((state["segments"], state["wall_seconds"]), (2, 12.0))

    def test_other_key_refuses_unless_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir, marker = self._setup(tmp)
            marker.write_text(json.dumps({"key": {**self.KEY, "method": "rcd"},
                                          "wall_seconds": 5.0, "segments": 1}))
            with self.assertRaises(SystemExit):
                prepare_run_dir(run_dir, marker, self.KEY, fresh=False)
            self.assertEqual(len(list(run_dir.glob("*.json"))), 1)  # nothing discarded
            state = prepare_run_dir(run_dir, marker, self.KEY, fresh=True)
            self.assertEqual(list(run_dir.glob("*.json")), [])
            self.assertEqual((state["key"], state["segments"]), (self.KEY, 1))


if __name__ == "__main__":
    unittest.main()
