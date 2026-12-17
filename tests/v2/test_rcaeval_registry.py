"""Offline tests for the RCAEval loader, the case registry and the leak test.

They build a tiny synthetic RCAEval-shaped tree in a temp dir; no real data needed.
Run: uv run python -m unittest discover -s tests/v2 -t .
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent_v2.data.rcaeval import RcaevalLayoutError, discover_cases
from agent_v2.data.registry import build_rows, opaque_id, read_csv, write_csv
from agent_v2.perturbation.leak_test import assert_no_leak, label_tokens, scan


def make_tree(root: Path, layout: dict[str, dict[str, list[str]]]) -> None:
    """layout = {"RE2-OB": {"checkoutservice_cpu": ["1", "2", "multi-source-data"]}}"""
    for ds, cases in layout.items():
        for case, reps in cases.items():
            for rep in reps:
                d = root / ds / case / rep
                d.mkdir(parents=True)
                (d / "inject_time.txt").write_text("1705354566\n", encoding="utf-8")
            (root / ds / case / ".DS_Store").write_text("x", encoding="utf-8")


class DiscoverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_skips_non_numeric_reps_and_files(self):
        make_tree(self.root, {"RE2-OB": {"checkoutservice_cpu": ["1", "2", "multi-source-data"],
                                         "emailservice_loss": ["1"]}})
        cases = discover_cases(self.root)
        self.assertEqual([c.key for c in cases], [
            "RE2-OB/checkoutservice_cpu/1", "RE2-OB/checkoutservice_cpu/2",
            "RE2-OB/emailservice_loss/1"])

    def test_unknown_fault_fails_loudly(self):
        make_tree(self.root, {"RE2-OB": {"checkoutservice_oom": ["1"]}})
        with self.assertRaises(RcaevalLayoutError):
            discover_cases(self.root)

    def test_fault_of_another_dataset_fails_loudly(self):
        make_tree(self.root, {"RE3-OB": {"checkoutservice_cpu": ["1"]}})
        with self.assertRaises(RcaevalLayoutError):
            discover_cases(self.root)

    def test_second_batch_folder_continues_rep_numbers(self):
        make_tree(self.root, {"RE3-TT": {"ts-route-service_f3": ["1", "2", "3"],
                                         "ts-route-service_f3_1": ["1", "2", "3"]}})
        cases = discover_cases(self.root)
        self.assertEqual([c.rep for c in cases], [1, 2, 3, 4, 5, 6])
        self.assertEqual({(c.service, c.fault) for c in cases}, {("ts-route-service", "f3")})

    def test_missing_inject_time_fails(self):
        (self.root / "RE2-OB" / "checkoutservice_cpu" / "1").mkdir(parents=True)
        with self.assertRaises(RcaevalLayoutError):
            discover_cases(self.root)


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "data"
        make_tree(self.root, {"RE2-OB": {"checkoutservice_cpu": ["1", "2", "3"],
                                         "currencyservice_mem": ["1", "2", "3"]},
                              "RE2-TT": {"ts-order-service_delay": ["1"]}})
        self.cases = discover_cases(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_split_dev_is_re2_ob_rep1_only(self):
        rows = build_rows(self.cases)
        dev = sorted((r["system"], r["rep"]) for r in rows if r["split"] == "dev")
        self.assertEqual(dev, [("OB", 1), ("OB", 1)])
        test = sorted((r["system"], r["rep"]) for r in rows if r["split"] == "test")
        self.assertEqual(test, [("OB", 2), ("OB", 2), ("OB", 3), ("OB", 3), ("TT", 1)])

    def test_quality_flag_defaults_to_unchecked_and_takes_given_flags(self):
        rows = build_rows(self.cases)
        self.assertEqual({r["quality_flag"] for r in rows}, {"unchecked"})
        key = self.cases[0].key
        rows = build_rows(self.cases, quality={key: "truncated"})
        flagged = [r for r in rows if r["quality_flag"] == "truncated"]
        self.assertEqual([r["case_id"] for r in flagged], [opaque_id(self.cases[0])])

    def test_ids_are_opaque_stable_and_salted(self):
        c = self.cases[0]
        cid = opaque_id(c)
        self.assertRegex(cid, r"^c[0-9a-f]{10}$")
        self.assertEqual(cid, opaque_id(c))
        self.assertNotEqual(cid, opaque_id(c, salt="other"))
        self.assertFalse(scan(cid, [c.service, c.fault, c.key]))

    def test_ids_do_not_shift_when_a_dataset_is_added(self):
        only_ob = [c for c in self.cases if c.system == "OB"]
        ids_ob = {r["case_id"] for r in build_rows(only_ob)}
        ids_all = {r["case_id"] for r in build_rows(self.cases)}
        self.assertTrue(ids_ob <= ids_all)

    def test_csv_roundtrip(self):
        out = Path(self.tmp.name) / "cases.csv"
        rows = build_rows(self.cases)
        write_csv(rows, out)
        back = read_csv(out)
        self.assertEqual([r["case_id"] for r in back], [r["case_id"] for r in rows])
        self.assertEqual(back[0]["h2_untraced_dep"], "pending")


class LeakTestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        make_tree(root, {"RE2-OB": {"checkoutservice_cpu": ["1"]}})
        self.case = discover_cases(root)[0]

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_prompt_passes(self):
        # RCAEval metric columns are named <service>_<fault> for every service, so this
        # evidence is legitimate and must not be flagged.
        prompt = {"case_id": opaque_id(self.case),
                  "evidence": ["checkoutservice_cpu z=6.1", "emailservice_cpu z=0.2",
                               "frontend p95 latency up"]}
        assert_no_leak(prompt, self.case)

    def test_directory_label_is_caught_in_nested_object(self):
        prompt = {"messages": [{"role": "user",
                                "content": "Data from RE2-OB/checkoutservice_cpu/1 attached"}]}
        hits = scan(prompt, label_tokens(self.case))
        self.assertTrue(hits)
        self.assertIn("messages[0].content", hits[0].where)
        with self.assertRaises(AssertionError):
            assert_no_leak(prompt, self.case)

    def test_label_token_matches_case_and_separator_variants(self):
        self.assertTrue(scan("see re2_ob/CheckoutService-CPU folder", label_tokens(self.case)))

    def test_rename_leak_uses_extra_tokens(self):
        perturbed = {"kg": ["svc-07 CALLS svc-03"], "logs": ["paymentservice timeout"]}
        with self.assertRaises(AssertionError):
            assert_no_leak(perturbed, self.case, extra_tokens=["paymentservice"])
        assert_no_leak({"kg": ["svc-07 CALLS svc-03"]}, self.case, extra_tokens=["paymentservice"])

    def test_relative_windows_path_is_caught(self):
        toks = label_tokens(self.case)
        self.assertTrue(scan(r"read RE2-OB\checkoutservice_cpu\1\metrics.csv", toks))
        self.assertTrue(scan(r"cache of checkoutservice_cpu\1", toks))
        self.assertTrue(scan("cache of checkoutservice_cpu/1/traces.csv", toks))

    def test_tokens_match_whole_words_only(self):
        toks = label_tokens(self.case)
        # metric evidence with a value, another repetition, a longer service name
        self.assertFalse(scan("checkoutservice_cpu 1.5 (z=4)", toks))
        self.assertFalse(scan("RE2-OB/checkoutservice_cpu/12", [self.case.key]))
        self.assertFalse(scan("cartservice timeout", ["cart"]))
        self.assertTrue(scan("hipstershop.CartService/AddItem", ["cartservice"]))

    def test_data_path_is_caught(self):
        self.assertTrue(scan(f"open {self.case.path}", label_tokens(self.case)))


if __name__ == "__main__":
    unittest.main()
