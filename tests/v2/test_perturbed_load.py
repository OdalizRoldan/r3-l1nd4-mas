"""Guards of the perturbed (renamed) KG loader (spec 007 RDS-063/064, spec 008 RCE-025).

No Memgraph needed: sessions are faked and the CLI runs without --execute.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent_v2.kg.load import (LoadRefused, check_perturbed_uri, guard_perturbed_graph, main,
                              unperturbed_ports)
from agent_v2.kg.model import ProfileError
from agent_v2.perturbation import apply as A
from agent_v2.perturbation.gate import Perturbation
from agent_v2.perturbation.leak_test import scan

ROOT = Path(__file__).resolve().parents[2]
OB = ["--profile", str(ROOT / "config/v2/profiles/ob_upstream.yaml"),
      "--kg", str(ROOT / "experiments/v2/kg/ob/kg.json")]


class _Session:
    def __init__(self, *vals):
        self.vals = list(vals)

    def run(self, *_a, **_k):
        v = self.vals.pop(0)

        class R:
            def single(self_inner):
                return {"c": v}
        return R()


class PerturbedPortTest(unittest.TestCase):
    def test_unperturbed_ports_come_from_the_profiles(self):
        self.assertTrue({7689, 7690, 7691} <= unperturbed_ports())
        with tempfile.TemporaryDirectory() as d:
            Path(d, "x.yaml").write_text("memgraph:\n  bolt_uri: bolt://localhost:7699\n",
                                         encoding="utf-8")
            self.assertEqual(unperturbed_ports(Path(d)), {7690, 7699})

    def test_refuses_frozen_and_unperturbed_stacks(self):
        for port in (7687, 7688):
            with self.assertRaises(ProfileError):
                check_perturbed_uri(f"bolt://localhost:{port}")
        for port in (7689, 7690, 7691):
            with self.assertRaises(LoadRefused):
                check_perturbed_uri(f"bolt://localhost:{port}")
        for port in (7692, 7693):
            check_perturbed_uri(f"bolt://localhost:{port}")


class PerturbedGraphGuardTest(unittest.TestCase):
    def test_refuses_to_clear_an_unperturbed_graph(self):
        # guard_graph: total, foreign; then the count of original names
        with self.assertRaises(LoadRefused):
            guard_perturbed_graph(_Session(27, 0, 27), "RE2-OB", ["Frontend"])
        self.assertEqual(guard_perturbed_graph(_Session(27, 0, 0), "RE2-OB", ["Frontend"]), 27)
        self.assertEqual(guard_perturbed_graph(_Session(0, 0, 0), "RE2-OB", ["Frontend"]), 0)


class PerturbedCliTest(unittest.TestCase):
    def test_bolt_uri_needs_perturbation(self):
        with self.assertRaises(LoadRefused):
            main(OB + ["--bolt-uri", "bolt://localhost:7692"])

    def test_perturbation_needs_bolt_uri(self):
        with self.assertRaises(LoadRefused):
            main(OB + ["--perturbation", "neutral"])

    def test_dry_run(self):
        self.assertEqual(main(OB + ["--perturbation", "neutral",
                                    "--bolt-uri", "bolt://localhost:7692"]), 0)
        with self.assertRaises(LoadRefused):
            main(OB + ["--perturbation", "neutral", "--bolt-uri", "bolt://localhost:7689"])

    def test_renamed_cypher_keeps_counts_and_has_no_original_name(self):
        for s in ("OB", "TT"):
            p = Perturbation.load(s)
            doc = p.renamed_kg
            self.assertEqual((len(doc["nodes"]), len(doc["edges"])),
                             (p.kg["n_nodes"], p.kg["n_edges"]))
            self.assertEqual(scan(A.kg_cypher(doc), p.tokens), [])


if __name__ == "__main__":
    unittest.main()
