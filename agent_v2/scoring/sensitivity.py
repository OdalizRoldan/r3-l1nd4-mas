"""Data-quality sensitivity analysis (spec 008 plan section 4.1, task RCE-003).

Author's decision of 2026-12-01: cases flagged ``truncated`` or ``reduced_workload`` in
``experiments/v2/cases.csv`` stay in the main analysis and are ALSO analysed separately.
This module recomputes AC@1..5 / Avg@5 of a result JSON on all cases and on
``quality_flag == ok`` cases only. It reads frozen JSON and the registry; it never
modifies them and never calls any model.

Input: any result JSON with ``per_case`` entries holding ``case_id`` and ``hits`` (the
classical baselines in ``experiments/v2/baselines/<dataset>/<method>.json``), and an
optional ``errors`` list of case ids that produced no ranking. Two denominators are
reported, as in those JSONs:

- ``completed``: cases with a ranking only (the ``overall`` block of the JSON);
- ``errors_as_miss``: failed cases count as misses (``overall_errors_as_miss``).

Usage::

    uv run python agent_v2/scoring/sensitivity.py experiments/v2/baselines/*/*.json
    uv run python agent_v2/scoring/sensitivity.py --split test --format json <files>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):  # run as a script: make the repo root importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_v2.data.registry import read_csv  # noqa: E402
from agent_v2.scoring.rcaeval_metrics import summarize  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
MAX_K = 5


def _summary(hits: list) -> dict | None:
    return summarize(hits, MAX_K) if hits else None


def sensitivity(result: dict, registry: list[dict], split: str | None = None) -> dict:
    """Metrics on all cases vs ``quality_flag == ok`` only, both denominators.

    ``split`` restricts both subsets to ``dev`` or ``test`` cases. Fails if a case id
    of the result is not in the registry or a registry row has no quality flag.
    """
    reg = {r["case_id"]: r for r in registry}
    hits = {c["case_id"]: list(c["hits"]) for c in result.get("per_case", [])}
    errors = [e for e in result.get("errors", []) if e not in hits]
    unknown = sorted((set(hits) | set(errors)) - set(reg))
    if unknown:
        raise KeyError(f"{len(unknown)} case ids not in the registry, e.g. {unknown[0]}")
    for cid in list(hits) + errors:
        if reg[cid].get("quality_flag") in (None, "", "unchecked"):
            raise ValueError(f"case {cid} has no quality flag; rebuild the registry")

    def keep(cid: str, only_ok: bool) -> bool:
        r = reg[cid]
        return ((split is None or r["split"] == split)
                and (not only_ok or r["quality_flag"] == "ok"))

    out: dict = {"split": split or "all"}
    for name, only_ok in (("all", False), ("ok_only", True)):
        done = [h for cid, h in hits.items() if keep(cid, only_ok)]
        failed = [[0] * MAX_K for cid in errors if keep(cid, only_ok)]
        out[name] = {"completed": _summary(done), "errors_as_miss": _summary(done + failed),
                     "n_errors": len(failed)}
    excluded: dict[str, int] = {}
    for cid in list(hits) + errors:
        if keep(cid, False) and reg[cid]["quality_flag"] != "ok":
            excluded[reg[cid]["quality_flag"]] = excluded.get(reg[cid]["quality_flag"], 0) + 1
    out["excluded_by_flag"] = dict(sorted(excluded.items()))
    return out


def _label(path: Path, result: dict) -> str:
    prov = result.get("provenance", {})
    return f"{prov.get('dataset', path.parent.name)}/{prov.get('method', path.stem)}"


def _fmt(s: dict | None, key: str) -> str:
    return "-" if s is None else f"{s[key]:.4f}"


def to_markdown(rows: list[tuple[str, dict]]) -> str:
    lines = ["| Result | n all | n ok | AC@1 all | AC@1 ok | AC@3 all | AC@3 ok "
             "| Avg@5 all | Avg@5 ok | dAC@1 | errors (all/ok) |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for label, s in rows:
        a, o = s["all"]["errors_as_miss"], s["ok_only"]["errors_as_miss"]
        d = "-" if a is None or o is None else f"{o['AC@1'] - a['AC@1']:+.4f}"
        lines.append(
            f"| {label} | {a['n'] if a else 0} | {o['n'] if o else 0} "
            f"| {_fmt(a, 'AC@1')} | {_fmt(o, 'AC@1')} | {_fmt(a, 'AC@3')} | {_fmt(o, 'AC@3')} "
            f"| {_fmt(a, 'Avg@5')} | {_fmt(o, 'Avg@5')} | {d} "
            f"| {s['all']['n_errors']}/{s['ok_only']['n_errors']} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("results", nargs="+", type=Path, help="result JSON files (read only)")
    p.add_argument("--registry", type=Path, default=REPO / "experiments/v2/cases.csv")
    p.add_argument("--split", choices=["dev", "test"], default=None)
    p.add_argument("--format", choices=["md", "json"], default="md")
    args = p.parse_args(argv)
    registry = read_csv(args.registry)
    rows = []
    for path in args.results:
        result = json.loads(path.read_text(encoding="utf-8"))
        rows.append((_label(path, result), sensitivity(result, registry, args.split)))
    if args.format == "json":
        print(json.dumps({label: s for label, s in rows}, indent=2))
    else:
        print("Metrics with failed cases counted as misses (errors_as_miss); "
              f"split = {args.split or 'all'}.\n")
        print(to_markdown(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
