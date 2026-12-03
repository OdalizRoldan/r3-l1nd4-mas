"""A3 LLM annotator: sandbox confinement and guide parsing; Fleiss' kappa."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent_v2.kg.annotate.llm_annotator import SYSTEMS, Sandbox, is_datastore, nodes_from_guide, parse_yaml
from agent_v2.kg.validator.validate import cohen_kappa, fleiss_kappa


class SandboxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name) / "code"
        (root / "svc" / "src" / "main").mkdir(parents=True)
        (root / "svc" / "src" / "test").mkdir(parents=True)
        (root / "svc" / "src" / "main" / "A.java").write_text("call(\"http://ts-b:1/x\");\n", encoding="utf-8")
        (root / "svc" / "src" / "test" / "T.java").write_text("call(\"http://ts-c:1/y\");\n", encoding="utf-8")
        (Path(self.tmp.name) / "secret.yaml").write_text("kg: answer\n", encoding="utf-8")
        self.sb = Sandbox(root, ["*/src/test/*"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_cannot_leave_the_checkout(self):
        for bad in ("../secret.yaml", "..", "svc/../../secret.yaml"):
            with self.assertRaises(ValueError):
                self.sb.read_file(bad)

    def test_excluded_paths_are_invisible(self):
        with self.assertRaises(ValueError):
            self.sb.read_file("svc/src/test/T.java")
        self.assertNotIn("ts-c", self.sb.grep("http://"))
        self.assertIn("svc/src/main/A.java:1", self.sb.grep("http://"))

    def test_read_numbers_lines(self):
        self.assertIn("1: call(", self.sb.read_file("svc/src/main/A.java"))


class GuideParsingTest(unittest.TestCase):
    def test_node_tables(self):
        for system, n_services in (("ob", 11), ("tt", 42)):
            rows = nodes_from_guide(SYSTEMS[system]["guide"].read_text(encoding="utf-8"))
            self.assertEqual(sum(not is_datastore(w) for _, w in rows), n_services, system)

    def test_parse_yaml_strips_fences(self):
        doc = parse_yaml("```yaml\ncalls:\n  - {src: A, dst: B, method: M}\n```")
        self.assertEqual(doc["calls"][0]["dst"], "B")
        self.assertEqual(doc["excluded"], [])


class FleissTest(unittest.TestCase):
    def test_two_raters_with_equal_marginals_match_cohen(self):
        u, a, b = set(range(100)), {1, 2, 3, 4, 5}, {1, 2, 3, 4, 6}
        self.assertAlmostEqual(fleiss_kappa([a, b], u)["kappa"], cohen_kappa(a, b, u)["kappa"])

    def test_perfect_agreement(self):
        self.assertEqual(fleiss_kappa([{1}, {1}, {1}], set(range(10)))["kappa"], 1.0)


if __name__ == "__main__":
    unittest.main()
