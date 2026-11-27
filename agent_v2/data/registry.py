"""Anonymized case registry (spec 008 plan section 2, task RCE-003).

``experiments/v2/cases.csv`` maps an opaque case id to its ground truth and split.
The runner gives models the opaque id and the L0 evidence only; the mapping is read
by scoring code, never by prompt-building code.

Opaque ids are ``c`` + the first 10 hex digits of sha256(salt + ":" + case key). They
are stable when new datasets are added (no renumbering), and the salt keeps them from
revealing the key by inspection.

Usage::

    uv run python agent_v2/data/registry.py --root data/rcaeval/extracted \
        --out experiments/v2/cases.csv
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

if __package__ in (None, ""):  # run as a script: make the repo root importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_v2.data.rcaeval import Case, discover_cases, read_inject_time  # noqa: E402

DEFAULT_SALT = "r3l1nd4-v2"
COLUMNS = ["case_id", "dataset", "system", "service", "fault", "rep", "split",
           "inject_time", "h2_untraced_dep", "h3_missing_call"]
# H2/H3 tags need the KG reference (spec 007 M3); until then they are "pending".
PENDING = "pending"


def opaque_id(case: Case, salt: str = DEFAULT_SALT) -> str:
    return "c" + hashlib.sha256(f"{salt}:{case.key}".encode()).hexdigest()[:10]


def split_of(case: Case) -> str:
    """Development split = RE2-OB repetition 1 (30 cases); everything else is test."""
    return "dev" if (case.dataset, case.system, case.rep) == ("RE2", "OB", 1) else "test"


def build_rows(cases: list[Case], salt: str = DEFAULT_SALT) -> list[dict]:
    rows, seen = [], {}
    for c in cases:
        cid = opaque_id(c, salt)
        if cid in seen:
            raise ValueError(f"opaque id collision: {seen[cid]} and {c.key}")
        seen[cid] = c.key
        rows.append({"case_id": cid, "dataset": c.dataset, "system": c.system,
                     "service": c.service, "fault": c.fault, "rep": c.rep,
                     "split": split_of(c), "inject_time": read_inject_time(c.path),
                     "h2_untraced_dep": PENDING, "h3_missing_call": PENDING})
    return sorted(rows, key=lambda r: r["case_id"])


def write_csv(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build the anonymized RCAEval case registry.")
    p.add_argument("--root", type=Path, required=True,
                   help="folder holding the extracted RE?-XX directories")
    p.add_argument("--out", type=Path, default=Path("experiments/v2/cases.csv"))
    p.add_argument("--salt", default=DEFAULT_SALT)
    args = p.parse_args(argv)
    rows = build_rows(discover_cases(args.root), args.salt)
    write_csv(rows, args.out)
    by = {}
    for r in rows:
        by.setdefault((r["dataset"], r["system"], r["split"]), 0)
        by[(r["dataset"], r["system"], r["split"])] += 1
    for k, n in sorted(by.items()):
        print(f"{k[0]}-{k[1]} {k[2]}: {n}")
    print(f"{len(rows)} cases -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
