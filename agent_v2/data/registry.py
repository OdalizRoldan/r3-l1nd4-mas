"""Anonymized case registry (spec 008 plan section 2, task RCE-003).

``experiments/v2/cases.csv`` maps an opaque case id to its ground truth and split.
The runner gives models the opaque id and the L0 evidence only; the mapping is read
by scoring code, never by prompt-building code.

Opaque ids are ``c`` + the first 10 hex digits of sha256(salt + ":" + case key). They
are stable when new datasets are added (no renumbering), and the salt keeps them from
revealing the key by inspection.

Split rule (spec 008 plan section 2, author's decision 2026-12-01): development =
RE2-OB repetition 1 (30 cases, one per (service, fault) cell, so stratified by
construction); everything else, including all of RE2-SS and RE2-TT, is test. The rule
is deterministic, so there is no split seed; the only seeded element of the registry
is the opaque-id salt (``DEFAULT_SALT``).

``quality_flag`` (``ok`` | ``truncated`` | ``reduced_workload`` | ``unchecked``) comes
from ``agent_v2/data/quality.py``; it needs the full case files, so it is computed by
the CLI and is ``unchecked`` when ``build_rows`` gets no flags (synthetic tests) or when
the case has none of the files the rule reads (RE1, metrics in ``data.csv`` only).

RE1 and RE3 (RCE-003, 2026-12-17) follow the same split rule, so all their cases are
``test``; RE3-TT is also the E1 engineering pilot (preregistration section 3), which the
split column does not encode.

Usage::

    uv run python -I agent_v2/data/registry.py --root data/rcaeval/full \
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

from agent_v2.data.quality import compute_quality  # noqa: E402
from agent_v2.data.rcaeval import Case, discover_cases, read_inject_time  # noqa: E402

DEFAULT_SALT = "r3l1nd4-v2"
COLUMNS = ["case_id", "dataset", "system", "service", "fault", "rep", "split",
           "inject_time", "h2_untraced_dep", "h3_missing_call", "quality_flag"]
# H2/H3 tags need the KG reference (spec 007 M3); until then they are "pending".
PENDING = "pending"
UNCHECKED = "unchecked"
DEV_CELL = ("RE2", "OB", 1)  # (dataset, system, rep) of the development split


def opaque_id(case: Case, salt: str = DEFAULT_SALT) -> str:
    return "c" + hashlib.sha256(f"{salt}:{case.key}".encode()).hexdigest()[:10]


def split_of(case: Case) -> str:
    """Development split = RE2-OB repetition 1 (30 cases); everything else is test."""
    return "dev" if (case.dataset, case.system, case.rep) == DEV_CELL else "test"


def build_rows(cases: list[Case], salt: str = DEFAULT_SALT,
               quality: dict[str, str] | None = None) -> list[dict]:
    """Registry rows sorted by opaque id. ``quality`` maps ``case.key`` to its flag."""
    rows, seen = [], {}
    for c in cases:
        cid = opaque_id(c, salt)
        if cid in seen:
            raise ValueError(f"opaque id collision: {seen[cid]} and {c.key}")
        seen[cid] = c.key
        rows.append({"case_id": cid, "dataset": c.dataset, "system": c.system,
                     "service": c.service, "fault": c.fault, "rep": c.rep,
                     "split": split_of(c), "inject_time": read_inject_time(c.path),
                     "h2_untraced_dep": PENDING, "h3_missing_call": PENDING,
                     "quality_flag": (quality or {}).get(c.key, UNCHECKED)})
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
    cases = discover_cases(args.root)
    quality = compute_quality(cases)
    rows = build_rows(cases, args.salt, {k: v["flag"] for k, v in quality.items()})
    write_csv(rows, args.out)
    by = {}
    for r in rows:
        k = (r["dataset"], r["system"], r["split"])
        by[k] = by.get(k, 0) + 1
    for k, n in sorted(by.items()):
        print(f"{k[0]}-{k[1]} {k[2]}: {n}")
    # Labels are printed for the operator only; cases.csv never reaches a model.
    for key, q in sorted(quality.items()):
        if q["flag"] != "ok":
            print(f"{q['flag']}: {key} ({'; '.join(q['reasons'])})")
    print(f"{len(rows)} cases -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
