"""Offline tests for the data-quality flag, the committed registry and the sensitivity tool.

Synthetic RCAEval-shaped case folders are built in a temp dir; no real data is needed.
Run: uv run python -m unittest discover -s tests/v2 -t .
"""
from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from agent_v2.data.quality import (OK, REDUCED, TRUNCATED, UNCHECKED, compute_quality,
                                   is_reduced,
                                   modality_spans, reference_services, trace_services,
                                   truncation_reasons)
from agent_v2.data.rcaeval import Case, discover_cases
from agent_v2.data.registry import opaque_id, read_csv, split_of
from agent_v2.scoring.sensitivity import main as sensitivity_main
from agent_v2.scoring.sensitivity import sensitivity

REPO = Path(__file__).resolve().parents[2]
INJ = 1_705_000_000
FULL_SVCS = ["svc-a", "svc-b", "svc-c", "svc-d", "svc-e", "svc-f", "svc-g", "svc-h",
             "svc-i", "svc-j"]


def write_case(d: Path, metrics_end: int = 720, logs: tuple[int, int] = (-720, 705),
               traces: tuple[int, int] | None = (-720, 705), services=FULL_SVCS,
               empty_time_rows: int = 0) -> None:
    d.mkdir(parents=True)
    (d / "inject_time.txt").write_text(f"{INJ}\n", encoding="utf-8")
    rows = ["time,svc-a_cpu,svc-b_mem"]
    rows += [f"{INJ + t}.0,1,2" for t in range(-720, metrics_end + 1)]
    rows += [",," for _ in range(empty_time_rows)]
    (d / "metrics.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    rows = ["time,svc-a_1,svc-b_2"] + [f"{INJ + t},0,1" for t in range(logs[0], logs[1] + 1, 15)]
    (d / "logts.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    if traces is not None:
        header = "time," + ",".join(f"{s}_GET /api/{s}" for s in services)
        rows = [header] + [f"{INJ + t}," + ",".join("0" for _ in services)
                           for t in range(traces[0], traces[1] + 1, 15)]
        (d / "tracets_lat.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


class QualityRuleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_complete_case_is_ok(self):
        write_case(self.root / "c")
        spans = modality_spans(self.root / "c")
        self.assertEqual(spans["metrics"], (-720.0, 720.0))
        self.assertEqual(truncation_reasons(spans), [])

    def test_metrics_with_empty_time_rows_and_early_end_is_truncated(self):
        write_case(self.root / "c", metrics_end=209, empty_time_rows=256)
        reasons = truncation_reasons(modality_spans(self.root / "c"))
        self.assertEqual(reasons, ["metrics: ends at +209 s"])

    def test_late_log_start_is_truncated(self):
        write_case(self.root / "c", logs=(113, 713))
        self.assertEqual(truncation_reasons(modality_spans(self.root / "c")),
                         ["logs: starts at +113 s"])

    def test_margin_boundary(self):
        self.assertEqual(truncation_reasons({"traces": (-720.0, 600.0)}), [])
        self.assertEqual(truncation_reasons({"traces": (-720.0, 599.0)}),
                         ["traces: ends at +599 s"])
        self.assertEqual(truncation_reasons({"logs": None}), ["logs: no timed rows"])

    def test_missing_trace_file_is_not_a_modality(self):
        write_case(self.root / "c", traces=None)
        self.assertNotIn("traces", modality_spans(self.root / "c"))
        self.assertIsNone(trace_services(self.root / "c"))

    def test_reduced_workload_rule(self):
        ref = reference_services([frozenset(FULL_SVCS)] * 3 + [frozenset(FULL_SVCS[:7])])
        self.assertEqual(ref, frozenset(FULL_SVCS))
        self.assertFalse(is_reduced(frozenset(FULL_SVCS[:9]), ref))   # 90 %: not flagged
        self.assertTrue(is_reduced(frozenset(FULL_SVCS[:8]), ref))    # 80 %: flagged
        self.assertFalse(is_reduced(None, ref))                       # no traces

    def test_compute_quality_end_to_end_and_precedence(self):
        ds = self.root / "RE2-TT"
        for rep in ("1", "2", "3"):
            write_case(ds / "ts-a-service_cpu" / rep)
        write_case(ds / "ts-a-service_mem" / "1", services=FULL_SVCS[:7])
        write_case(ds / "ts-a-service_mem" / "2", services=FULL_SVCS[:7], traces=(-720, 425))
        write_case(ds / "ts-a-service_mem" / "3", logs=(-720, 425))
        q = compute_quality(discover_cases(self.root))
        flags = {k: v["flag"] for k, v in q.items()}
        self.assertEqual(flags, {
            "RE2-TT/ts-a-service_cpu/1": OK, "RE2-TT/ts-a-service_cpu/2": OK,
            "RE2-TT/ts-a-service_cpu/3": OK,
            "RE2-TT/ts-a-service_mem/1": REDUCED,
            "RE2-TT/ts-a-service_mem/2": TRUNCATED,       # truncated wins over reduced
            "RE2-TT/ts-a-service_mem/3": TRUNCATED})


def write_raw_case(d: Path, logs: tuple[int, int] = (-720, 719),
                   traces: tuple[int, int] | None = (-720, 719), services=FULL_SVCS) -> None:
    """RE3-shaped case: metrics.csv plus raw logs.csv / traces.csv, no derived files."""
    d.mkdir(parents=True)
    (d / "inject_time.txt").write_text(f"{INJ}\n", encoding="utf-8")
    rows = ["time,svc-a_cpu"] + [f"{INJ + t},1" for t in range(-720, 721)]
    (d / "metrics.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    rows = ["time,timestamp,container_name,message"]
    rows += [f"00:00,{(INJ + t) * 10**9},svc-a,\"line, with comma\"" for t in logs]
    (d / "logs.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    if traces is not None:
        rows = ["time,traceID,spanID,serviceName,startTimeMillis"]
        for i, s in enumerate(services):
            for t in traces:
                rows.append(f"00:00,t{i},s{i},{s},{(INJ + t) * 1000}")
        (d / "traces.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


class RawFallbackAndUncheckedTest(unittest.TestCase):
    """RE3 ships raw logs/traces only; RE1 ships none of the files the rule reads."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_raw_files_give_spans_and_services(self):
        write_raw_case(self.root / "c")
        spans = modality_spans(self.root / "c")
        self.assertEqual(spans, {"metrics": (-720.0, 720.0), "logs": (-720.0, 719.0),
                                 "traces": (-720.0, 719.0)})
        self.assertEqual(trace_services(self.root / "c"), frozenset(FULL_SVCS))

    def test_derived_file_wins_over_raw(self):
        write_case(self.root / "c", logs=(-720, 705))
        rows = ["time,timestamp,container_name,message", f"00:00,{(INJ + 100) * 10**9},a,m"]
        (self.root / "c" / "logs.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        self.assertEqual(modality_spans(self.root / "c")["logs"], (-720.0, 705.0))

    def test_re3_shaped_end_to_end(self):
        ds = self.root / "RE3-TT"
        for rep in ("1", "2", "3"):
            write_raw_case(ds / "ts-a-service_f1" / rep)
        write_raw_case(ds / "ts-a-service_f2" / "1", services=FULL_SVCS[:7])
        write_raw_case(ds / "ts-a-service_f2" / "2", traces=(-720, 425))
        write_raw_case(ds / "ts-a-service_f2" / "3", traces=None)   # no traces: not a modality
        q = compute_quality(discover_cases(self.root))
        self.assertEqual({k: v["flag"] for k, v in q.items()}, {
            "RE3-TT/ts-a-service_f1/1": OK, "RE3-TT/ts-a-service_f1/2": OK,
            "RE3-TT/ts-a-service_f1/3": OK, "RE3-TT/ts-a-service_f2/1": REDUCED,
            "RE3-TT/ts-a-service_f2/2": TRUNCATED, "RE3-TT/ts-a-service_f2/3": OK})

    def test_header_only_raw_traces_are_absent(self):
        write_raw_case(self.root / "c", traces=None)
        (self.root / "c" / "traces.csv").write_text(
            "time,traceID,spanID,serviceName,startTimeMillis\n", encoding="utf-8")
        self.assertNotIn("traces", modality_spans(self.root / "c"))
        self.assertIsNone(trace_services(self.root / "c"))

    def test_re1_shaped_case_is_unchecked(self):
        d = self.root / "RE1-OB" / "adservice_cpu" / "1"
        d.mkdir(parents=True)
        (d / "inject_time.txt").write_text(f"{INJ}\n", encoding="utf-8")
        (d / "data.csv").write_text(f"time,adservice_cpu\n{INJ},1\n", encoding="utf-8")
        q = compute_quality(discover_cases(self.root))
        self.assertEqual(q["RE1-OB/adservice_cpu/1"]["flag"], UNCHECKED)


class CommittedRegistryTest(unittest.TestCase):
    """Pins experiments/v2/cases.csv: ids, split and quality flags (no data needed)."""

    @classmethod
    def setUpClass(cls):
        cls.rows = read_csv(REPO / "experiments/v2/cases.csv")

    @staticmethod
    def key(r: dict) -> str:
        return f"{r['dataset']}-{r['system']}/{r['service']}_{r['fault']}/{r['rep']}"

    def case(self, r: dict) -> Case:
        return Case(r["dataset"], r["system"], r["service"], r["fault"], int(r["rep"]), Path("."))

    def test_ids_are_the_salted_hash_of_the_key(self):
        # Baseline JSONs reference these ids: they must never change.
        for r in self.rows:
            self.assertEqual(r["case_id"], opaque_id(self.case(r)), self.key(r))
        self.assertEqual(len({r["case_id"] for r in self.rows}), len(self.rows))

    def test_split_counts_and_rule(self):
        counts = Counter((r["dataset"], r["system"], r["split"]) for r in self.rows)
        self.assertEqual(counts, Counter({
            ("RE2", "OB", "dev"): 30, ("RE2", "OB", "test"): 60,
            ("RE2", "SS", "test"): 90, ("RE2", "TT", "test"): 90,
            ("RE3", "OB", "test"): 30, ("RE3", "SS", "test"): 30, ("RE3", "TT", "test"): 30,
            ("RE1", "OB", "test"): 125, ("RE1", "SS", "test"): 125,
            ("RE1", "TT", "test"): 125}))
        for r in self.rows:
            self.assertEqual(r["split"], split_of(self.case(r)))
        dev_cells = Counter((r["service"], r["fault"])
                            for r in self.rows if r["split"] == "dev")
        self.assertEqual(len(dev_cells), 30)
        self.assertEqual(set(dev_cells.values()), {1})  # one dev case per (service, fault)

    def test_quality_flags_match_data_schema(self):
        flagged = {self.key(r): r["quality_flag"] for r in self.rows
                   if r["quality_flag"] != "ok" and r["dataset"] != "RE1"}
        truncated = {k for k, f in flagged.items() if f == "truncated"}
        reduced = {k for k, f in flagged.items() if f == "reduced_workload"}
        self.assertEqual(set(flagged.values()) - {"truncated", "reduced_workload"}, set())
        # data_schema.md section 5: three truncated RE2-OB cases, plus the two RE2-TT
        # cases it flagged by a last-line check, confirmed by the rule.
        self.assertEqual(truncated, {
            "RE2-OB/checkoutservice_cpu/2", "RE2-OB/checkoutservice_mem/2",
            "RE2-OB/emailservice_disk/3", "RE2-TT/ts-order-service_delay/1",
            "RE2-TT/ts-train-service_socket/1"})
        # data_schema.md section 5: the 12 RE2-TT reduced-workload cases.
        self.assertEqual(reduced, {
            "RE2-TT/ts-order-service_delay/2", "RE2-TT/ts-order-service_delay/3",
            "RE2-TT/ts-order-service_disk/2", "RE2-TT/ts-order-service_disk/3",
            "RE2-TT/ts-order-service_loss/2", "RE2-TT/ts-order-service_loss/3",
            "RE2-TT/ts-order-service_socket/2", "RE2-TT/ts-route-service_cpu/2",
            "RE2-TT/ts-route-service_cpu/3", "RE2-TT/ts-travel-service_disk/2",
            "RE2-TT/ts-travel-service_disk/3", "RE2-TT/ts-travel-service_socket/1",
            # data_schema.md section 8.3: the three RE3-TT ts-auth-service rep-4 cases.
            "RE3-TT/ts-auth-service_f1/4", "RE3-TT/ts-auth-service_f2/4",
            "RE3-TT/ts-auth-service_f3/4"})
        # RE1 ships none of the files the rule reads (data_schema.md section 8.5).
        self.assertEqual({r["quality_flag"] for r in self.rows if r["dataset"] == "RE1"},
                         {"unchecked"})

    def test_re2_rows_unchanged_by_re1_re3(self):
        # RE2 opaque ids and labels are referenced by every RE2 result JSON.
        re2 = [r for r in self.rows if r["dataset"] == "RE2"]
        self.assertEqual(len(re2), 270)
        self.assertEqual(Counter(r["quality_flag"] for r in re2),
                         Counter({"ok": 253, "reduced_workload": 12, "truncated": 5}))
        self.assertEqual({r["dataset"] for r in self.rows}, {"RE1", "RE2", "RE3"})

    def test_h2_h3_tags_still_pending(self):
        self.assertEqual({r["h2_untraced_dep"] for r in self.rows}, {"pending"})
        self.assertEqual({r["h3_missing_call"] for r in self.rows}, {"pending"})


class SensitivityTest(unittest.TestCase):
    REG = [
        {"case_id": "c1", "split": "dev", "quality_flag": "ok"},
        {"case_id": "c2", "split": "test", "quality_flag": "ok"},
        {"case_id": "c3", "split": "test", "quality_flag": "truncated"},
        {"case_id": "c4", "split": "test", "quality_flag": "reduced_workload"},
        {"case_id": "c5", "split": "test", "quality_flag": "ok"},
    ]
    RESULT = {"per_case": [{"case_id": "c1", "hits": [1, 1, 1, 1, 1]},
                           {"case_id": "c2", "hits": [0, 1, 1, 1, 1]},
                           {"case_id": "c3", "hits": [1, 1, 1, 1, 1]},
                           {"case_id": "c4", "hits": [1, 1, 1, 1, 1]}],
              "errors": ["c5"]}

    def test_all_vs_ok_only(self):
        s = sensitivity(self.RESULT, self.REG)
        self.assertEqual(s["all"]["completed"]["n"], 4)
        self.assertEqual(s["all"]["completed"]["AC@1"], 0.75)
        self.assertEqual(s["all"]["errors_as_miss"]["n"], 5)
        self.assertEqual(s["all"]["errors_as_miss"]["AC@1"], 0.6)
        self.assertEqual(s["ok_only"]["completed"]["AC@1"], 0.5)        # c1, c2
        self.assertAlmostEqual(s["ok_only"]["errors_as_miss"]["AC@1"], 1 / 3)  # + c5
        self.assertEqual(s["excluded_by_flag"], {"reduced_workload": 1, "truncated": 1})

    def test_split_filter(self):
        s = sensitivity(self.RESULT, self.REG, split="test")
        self.assertEqual(s["all"]["errors_as_miss"]["n"], 4)
        self.assertEqual(s["ok_only"]["completed"]["n"], 1)
        self.assertEqual(s["ok_only"]["errors_as_miss"]["AC@3"], 0.5)

    def test_unknown_case_and_unchecked_flag_fail(self):
        with self.assertRaises(KeyError):
            sensitivity({"per_case": [{"case_id": "zz", "hits": [0] * 5}]}, self.REG)
        reg = [{"case_id": "c1", "split": "dev", "quality_flag": "unchecked"}]
        with self.assertRaises(ValueError):
            sensitivity({"per_case": [{"case_id": "c1", "hits": [0] * 5}]}, reg)

    def test_real_baselines_all_matches_their_overall_and_files_unchanged(self):
        files = sorted((REPO / "experiments/v2/baselines").glob("*/*.json"))
        if not files:
            self.skipTest("no baseline JSONs in this checkout")
        reg = read_csv(REPO / "experiments/v2/cases.csv")
        flag = {r["case_id"]: r["quality_flag"] for r in reg}
        for f in files:
            before = f.read_bytes()
            result = json.loads(before)
            ids = [c["case_id"] for c in result.get("per_case", [])] + result.get("errors", [])
            if ids and all(flag.get(i) == "unchecked" for i in ids):
                # RE1: no quality rule yet (data_schema.md 8.5), so the tool must refuse it
                with self.assertRaises(ValueError):
                    sensitivity(result, reg)
                self.assertEqual(f.read_bytes(), before)
                continue
            s = sensitivity(result, reg)
            if result["overall"] is None:  # every case failed (TraceRCA on RE3-TT)
                self.assertIsNone(s["all"]["completed"])
            for k, v in (result["overall"] or {}).items():
                self.assertAlmostEqual(v, s["all"]["completed"][k], places=12, msg=f"{f} {k}")
            if "overall_errors_as_miss" in result:
                for k, v in result["overall_errors_as_miss"].items():
                    self.assertAlmostEqual(v, s["all"]["errors_as_miss"][k], places=12)
            self.assertEqual(f.read_bytes(), before)

    def test_cli_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "cases.csv"
            reg.write_text("case_id,split,quality_flag\n" + "".join(
                f"{r['case_id']},{r['split']},{r['quality_flag']}\n" for r in self.REG),
                encoding="utf-8")
            res = Path(tmp) / "m.json"
            res.write_text(json.dumps(self.RESULT), encoding="utf-8")
            import contextlib
            import io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(sensitivity_main(["--registry", str(reg), str(res)]), 0)
            self.assertIn("| 0.6000 | 0.3333 |", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
