"""Draw the 20-case non-determinism subset (preregistration section 6.6, 2026-12-31).

For each system (OB, TT) and each injected service: 2 RE2 test cases with different fault
types, drawn with random.Random(20261218). Deterministic; writes
experiments/v2/nondeterminism_subset.csv. Run: uv run python experiments/v2/select_nondeterminism_subset.py
"""
import csv
import random
from pathlib import Path

SEED = 20261218
HERE = Path(__file__).resolve().parent


def main() -> None:
    rows = list(csv.DictReader(open(HERE / "cases.csv", encoding="utf-8")))
    test = [r for r in rows if r["dataset"] == "RE2" and r["split"] == "test"
            and r["system"] in ("OB", "TT")]
    rng = random.Random(SEED)
    out = []
    for system in ("OB", "TT"):
        for service in sorted({r["service"] for r in test if r["system"] == system}):
            pool = sorted((r for r in test if r["system"] == system and r["service"] == service),
                          key=lambda r: r["case_id"])
            faults = sorted({r["fault"] for r in pool})
            f1, f2 = rng.sample(faults, 2)
            for f in (f1, f2):
                cands = [r for r in pool if r["fault"] == f]
                out.append(rng.choice(cands))
    with open(HERE / "nondeterminism_subset.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["case_id", "system", "service", "fault", "rep"])
        for r in out:
            w.writerow([r["case_id"], r["system"], r["service"], r["fault"], r["rep"]])
    print(f"{len(out)} cases -> nondeterminism_subset.csv")


if __name__ == "__main__":
    main()
