"""Closed-set scorer for the LLM arms, rename-leak tokens, and no LLM client in scoring."""
from __future__ import annotations

import pytest

import ast
import json
import unittest
from pathlib import Path

from agent_v2.perturbation.leak_test import assert_no_rename_leak, rename_tokens, scan
from agent_v2.scoring import closed_set as cs

ROOT = Path(__file__).resolve().parents[2]


def out(ranking, status="incident", case_id="c1", **kw):
    o = {"case_id": case_id, "status": status,
         "ranking": [{"service": s, "score": 1.0 - i / 10} for i, s in enumerate(ranking)],
         "rejected": [], "claimed_edges": [["frontend", "checkoutservice"]],
         "affected_services": ["frontend"], "evidence_ids": ["m:frontend:cpu@12"],
         "validation": "confirmed"}
    o.update(kw)
    return o


class TestValidate(unittest.TestCase):
    def test_valid_incident(self):
        r = cs.validate(out(["checkoutservice", "paymentservice"]), "OB", "c1")
        self.assertEqual(r.outcome, "scored")
        self.assertEqual(r.ranking, ("checkoutservice", "paymentservice"))

    def test_names_are_not_folded_or_repaired(self):
        for bad in ("redis-cart", "frontendservice", "CheckoutService", "checkoutservice_cpu",
                    "checkout", "carts"):
            with self.subTest(bad=bad):
                r = cs.validate(out(["frontend", bad]), "OB", "c1")
                self.assertEqual(r.outcome, "format_failure")
                self.assertEqual(r.ranking, ())

    def test_tt_datastore_is_not_a_candidate(self):
        self.assertEqual(cs.validate(out(["ts-order-mongo"]), "TT", "c1").outcome,
                         "format_failure")
        self.assertEqual(cs.validate(out(["ts-ui-dashboard"]), "TT", "c1").outcome, "scored")

    def test_structure_errors(self):
        cases = {
            "too long": out(["adservice", "cartservice", "checkoutservice", "currencyservice",
                             "emailservice", "frontend"]),
            "repeated": out(["frontend", "frontend"]),
            "bad status": out(["frontend"], status="maybe"),
            "bad validation": out(["frontend"], validation="yes"),
            "wrong case": out(["frontend"], case_id="c2"),
            "extra key": {**out(["frontend"]), "explanation": "x"},
            "missing key": {k: v for k, v in out(["frontend"]).items() if k != "evidence_ids"},
            "nan score": dict(out(["frontend"]), ranking=[{"service": "frontend",
                                                     "score": float("nan")}]),
            "bool score": dict(out(["frontend"]), ranking=[{"service": "frontend", "score": True}]),
            "bad edge": out(["frontend"], claimed_edges=[["frontend"]]),
            "empty incident": out([]),
            "not a dict": ["frontend"],
        }
        for name, o in cases.items():
            with self.subTest(name=name):
                self.assertEqual(cs.validate(o, "OB", "c1").outcome, "format_failure")

    def test_abstain_and_no_incident(self):
        self.assertEqual(cs.validate(out([], status="abstain"), "OB", "c1").outcome, "abstain")
        self.assertEqual(cs.validate(out([], status="no_incident"), "OB", "c1").outcome,
                         "no_incident")

    def test_back_map(self):
        bm = {"svc-01": "checkoutservice", "svc-02": "frontend"}
        r = cs.validate(out(["svc-01", "svc-02"]), "OB", "c1", back_map=bm)
        self.assertEqual(r.ranking, ("checkoutservice", "frontend"))
        self.assertEqual(cs.validate(out(["svc-09"]), "OB", "c1", back_map=bm).outcome,
                         "format_failure")
        # an original name is not accepted in a perturbed run
        self.assertEqual(cs.validate(out(["checkoutservice"]), "OB", "c1", back_map=bm).outcome,
                         "format_failure")


class TestScore(unittest.TestCase):
    def setUp(self):
        self.answers = {"a": "checkoutservice", "b": "emailservice", "c": "frontend",
                        "d": "adservice"}
        self.outs = [
            cs.validate(out(["checkoutservice"], case_id="a"), "OB", "a"),
            cs.validate(out(["frontend", "emailservice"], case_id="b"), "OB", "b"),
            cs.validate(out([], status="abstain", case_id="c"), "OB", "c"),
            cs.error("d", "provider timeout"),
        ]

    def test_primary_counts_failures_as_misses(self):
        r = cs.score(self.outs, self.answers, "primary")
        self.assertEqual(r["n"], 4)
        self.assertAlmostEqual(r["AC@1"], 1 / 4)
        self.assertAlmostEqual(r["AC@3"], 2 / 4)
        self.assertEqual(r["outcomes"]["abstain"], 1)
        self.assertEqual(r["outcomes"]["error"], 1)

    def test_answered_view_drops_failures(self):
        r = cs.score(self.outs, self.answers, "answered")
        self.assertEqual(r["n"], 2)
        self.assertAlmostEqual(r["AC@1"], 1 / 2)
        self.assertAlmostEqual(r["AC@2"], 1.0)

    def test_guards(self):
        with self.assertRaises(ValueError):
            cs.score(self.outs + self.outs[:1], self.answers)
        with self.assertRaises(ValueError):
            cs.score(self.outs, {"a": "x"})

    def test_chance_closed(self):
        ob = cs.chance_closed("OB")
        self.assertEqual(ob["N"], 10)
        self.assertAlmostEqual(ob["AC@1"], 0.1)
        self.assertAlmostEqual(ob["Avg@5"], 0.3)
        self.assertEqual(cs.chance_closed("TT")["N"], 42)


class TestRenameTokens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ob = rename_tokens(json.loads(
            (ROOT / "experiments/v2/kg/ob/kg.json").read_text(encoding="utf-8")), "OB")
        cls.tt = rename_tokens(json.loads(
            (ROOT / "experiments/v2/kg/tt/kg.json").read_text(encoding="utf-8")), "TT")

    def test_ob_covers_services_methods_and_package(self):
        for t in ("checkoutservice", "CheckoutService", "frontendservice", "redis-cart",
                  "PlaceOrder", "GetQuote", "hipstershop"):
            self.assertIn(t, self.ob)
        self.assertNotIn("redis", self.ob)

    def test_tt_rest_service_segments(self):
        self.assertIn("ts-order-service", self.tt)
        self.assertIn("adminbasicservice", self.tt)
        self.assertFalse(any(t.startswith(("GET ", "POST ", "/")) for t in self.tt))

    def test_gate_catches_methods_packages_and_log_text(self):
        perturbed = {"spans": ["svc-03.svc-07/op-12"],
                     "logs": [{"template": "request <*> to svc-07 failed"}]}
        assert_no_rename_leak(perturbed, self.ob)
        for leaked in ({"spans": ["hipstershop.svc-03/op-12"]},
                       {"tool_args": {"method": "PlaceOrder"}},
                       {"logs": [{"template": "failed to charge card: <*>"}]},
                       {"prompt": "the CheckoutService pod"}):
            with self.subTest(leaked=leaked):
                with self.assertRaises(AssertionError):
                    assert_no_rename_leak(leaked, self.ob)

    def test_whole_word_only(self):
        self.assertEqual(scan({"x": "charged twice; addItems"}, self.ob), [])


class TestNoLLMInScoring(unittest.TestCase):
    """RDS-055: nothing under agent_v2/scoring may import an LLM client."""

    FORBIDDEN = ("anthropic", "openai", "langchain", "langchain_anthropic", "langchain_openai",
                 "langchain_aws", "langchain_core", "langgraph", "boto3", "google")

    def test_imports(self):
        for py in sorted((ROOT / "agent_v2/scoring").glob("*.py")):
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for n in names:
                    with self.subTest(file=py.name, module=n):
                        self.assertNotIn(n.split(".")[0], self.FORBIDDEN)


if __name__ == "__main__":
    unittest.main()


# --- envelope rule (author's decision 2026-12-28) ------------------------------------------

@pytest.mark.parametrize("text,body,removed", [
    ('{"a": 1}', '{"a": 1}', False),
    ('  {"a": 1}\n', '{"a": 1}', False),
    ('```json\n{"a": 1}\n```', '{"a": 1}', True),
    ('```\n{"a": 1}\n```', '{"a": 1}', True),
    ('```{"a": 1}```', '{"a": 1}', True),
    ('```python\n{"a": 1}\n```', '```python\n{"a": 1}\n```', False),
    ('Answer:\n```json\n{"a": 1}\n```', 'Answer:\n```json\n{"a": 1}\n```', False),
    ('```json\n{"a": 1}\n```\n```\n{}\n```', '```json\n{"a": 1}\n```\n```\n{}\n```', False),
    ('```json\n{"a": "x```y"}\n```', '```json\n{"a": "x```y"}\n```', False),
])
def test_strip_one_fence(text, body, removed):
    from agent_v2.scoring.closed_set import strip_one_fence
    assert strip_one_fence(text) == (body, removed)


@pytest.mark.parametrize("text,body,kind", [
    ('{"a": 1}', '{"a": 1}', None),
    ('```json\n{"a": 1}\n```', '{"a": 1}', "fence"),
    ('I checked it.\n{"a": {"b": 2}}', '{"a": {"b": 2}}', "prose"),
    ('noise {x} then {"a": 1}', '{"a": 1}', "prose"),
    ('Here:\n```json\n{"a": 1}\n```', '{"a": 1}', "prose+fence"),
    ('{"a": 1}\nthanks', '{"a": 1}\nthanks', None),
    ('Here:\n```json\n{"a": 1}\n```\nthanks', 'Here:\n```json\n{"a": 1}\n```\nthanks', None),
    ('prose {"a": 1', 'prose {"a": 1', None),
    ('prose [1, 2]', 'prose [1, 2]', None),
])
def test_extract_reply_json(text, body, kind):
    from agent_v2.scoring.closed_set import extract_reply_json
    assert extract_reply_json(text) == (body, kind)
