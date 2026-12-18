"""Manifest of a built L0 cache (spec 008 RCE-004, schema ``l0-cache-manifest/1``).

Records, per case of a dataset in ``experiments/v2/cases.csv``, the sha256 of the cache
file (CRLF normalised to LF), the sha256 of its inputs, availability and the number of
evidence items and anomalous entities, so a run can check it uses the same cache.
Reproduces ``experiments/v2/l0_cache/re2_main_manifest.json`` from the RE2 cache.

  uv run python -m agent_v2.evidence.manifest --dataset RE3 --variant main \
      --commit <sha of the builder> --out experiments/v2/l0_cache/re3_main_manifest.json

Every case of the dataset must have a cache file; a missing file is an error.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

from agent_v2.evidence.cache import CACHE_ROOT, REPO

SCHEMA = "l0-cache-manifest/1"
BUILDER = "agent_v2/evidence/cache.py"
AVAILABILITY = ("logs", "trace_error_rate", "traces")


def lf_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def build_manifest(rows: list[dict], cache_dir: Path, dataset: str, variant: str,
                   commit: str | None) -> dict:
    cases, counts, params = [], Counter(), set()
    for r in sorted(rows, key=lambda r: r["case_id"]):
        p = cache_dir / f"{r['case_id']}.json"
        if not p.is_file():
            raise FileNotFoundError(f"no cache for case {r['case_id']} in {cache_dir}")
        d = json.loads(p.read_text(encoding="utf-8"))
        if d["variant"] != variant or d["system"] != r["system"]:
            raise ValueError(f"cache {p.name}: variant/system do not match the registry")
        prov = d["provenance"]
        params.add(prov["params_sha256"])
        av = {k: bool(d["availability"][k]) for k in AVAILABILITY}
        for k in AVAILABILITY:
            counts[f"{r['system']}.{k}"] += av[k]
        cases.append({"availability": av, "case_id": r["case_id"],
                      "inputs_sha256": prov["inputs_sha256"],
                      "n_anomalous": len(d["anomalous_entities"]), "n_evidence": len(d["evidence"]),
                      "params_sha256": prov["params_sha256"], "sha256": lf_sha256(p),
                      "system": r["system"]})
    systems = sorted({r["system"] for r in rows})
    return {"availability_counts": {f"{s}.{k}": counts[f"{s}.{k}"] for s in systems
                                    for k in AVAILABILITY},
            "builder": BUILDER, "built_at_commit": commit, "cases": cases,
            "cases_per_system": dict(sorted(Counter(r["system"] for r in rows).items())),
            "dataset": dataset, "n_cases": len(cases), "params_sha256": sorted(params),
            "schema": SCHEMA, "variant": variant}


def dumps(manifest: dict) -> str:
    return json.dumps(manifest, indent=1, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the manifest of a built L0 cache")
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--variant", default="main")
    ap.add_argument("--cache-root", type=Path, default=CACHE_ROOT)
    ap.add_argument("--cases-csv", type=Path, default=REPO / "experiments" / "v2" / "cases.csv")
    ap.add_argument("--commit", default=None, help="commit of the builder (default: HEAD)")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    with open(a.cases_csv, encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["dataset"] == a.dataset]
    if not rows:
        raise SystemExit(f"no {a.dataset} cases in {a.cases_csv}")
    commit = a.commit or subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, check=True,
                                        capture_output=True, text=True).stdout.strip()
    m = build_manifest(rows, a.cache_root / a.variant, a.dataset, a.variant, commit)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(dumps(m), encoding="utf-8", newline="\n")
    print(f"[manifest] {a.dataset}/{a.variant}: {m['n_cases']} cases, params {m['params_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
