"""TT KG audit kit (spec 008 CE12, RCE-009): frozen guide files and scoring helpers."""
import hashlib
import json
import unittest
from pathlib import Path

from agent_v2.kg.audit.audit_sheet import clopper_pearson, kappa

REPO = Path(__file__).resolve().parents[2]
REF = REPO / "agent_v2/kg/validator/reference"


class FrozenGuideTest(unittest.TestCase):
    def test_frozen_files_unchanged(self):
        frozen = json.loads((REF / "FROZEN.json").read_text(encoding="utf-8"))
        for rel, sha in frozen["files"].items():
            data = (REF / rel).read_bytes().replace(b"\r\n", b"\n")
            self.assertEqual(hashlib.sha256(data).hexdigest(), sha,
                             f"{rel} changed after the freeze: log a deviation in FROZEN.json")


class ScoringTest(unittest.TestCase):
    def test_clopper_pearson(self):
        lo, hi = clopper_pearson(100, 100)
        self.assertAlmostEqual(lo, 0.9638, places=4)   # 0.025 ** (1/100)
        self.assertEqual(hi, 1.0)
        lo, hi = clopper_pearson(0, 20)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.1684, places=4)

    def test_kappa(self):
        self.assertEqual(kappa(["si", "no", "si", "no"], ["si", "no", "si", "no"]), 1.0)
        self.assertAlmostEqual(kappa(["si", "si", "no", "no"], ["si", "no", "no", "no"]), 0.5)


if __name__ == "__main__":
    unittest.main()
