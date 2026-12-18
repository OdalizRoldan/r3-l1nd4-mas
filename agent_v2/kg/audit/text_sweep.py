"""Recall bound 2 for the TT KG (spec 008 CE12): a plain-text sweep of host names.

Independent of the extractors on purpose: no AST, no URL evaluation, no endpoint
matching. In every service folder of the pinned source, each line that names another
workload of the profile (k8s name as a whole token) is a hit. Hits are grouped per
(source service, target workload) with their file:line and two marks: whether the line
is a comment and whether it holds a URL (``http://<name>``). The sweep over-approximates
on purpose; every pair it finds and the KG lacks is explained one by one in the audit.

Scope as the annotation guide (§6): ``src/test/``, ``old-docs/``, ``node_modules/`` and
``ts-ui-dashboard/static/`` are skipped.

  uv run python -m agent_v2.kg.audit.text_sweep --profile config/v2/profiles/tt_v010.yaml \
      --source-root <train-ticket v0.1.0> --out experiments/v2/kg_validation/tt_text_sweep.json
  uv run python -m agent_v2.kg.audit.text_sweep --profile config/v2/profiles/ss_upstream.yaml \
      --source-root <sock shop checkout> --profile-excludes --out experiments/v2/kg_validation/ss_text_sweep.json
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import yaml

EXTS = {".java", ".py", ".js", ".go", ".yml", ".yaml", ".properties", ".conf", ".xml", ".json", ".sh"}
SKIP = ("/src/test/", "/old-docs/", "/node_modules/", "ts-ui-dashboard/static/")
COMMENT = re.compile(r"^\s*(//|#|\*|/\*|<!--)")


def sweep(source_root: Path, profile: dict, profile_excludes: bool = False) -> dict:
    """`profile_excludes`: also skip the profile's `source.s2_exclude` patterns (Sock Shop:
    vendored Go libraries, API specs, browser code); off by default so the TT sweep is
    unchanged."""
    import fnmatch
    extra = list((profile.get("source") or {}).get("s2_exclude") or []) if profile_excludes else []
    services = {s["k8s"]: s["name"] for s in profile["services"]}
    stores = {d["k8s"]: d["name"] for d in profile["datastores"]}
    targets = {**services, **stores}
    names = sorted(targets, key=len, reverse=True)
    token = re.compile(r"(?<![a-z0-9-])(" + "|".join(map(re.escape, names)) + r")(?![a-z0-9-])")
    hits: dict[tuple[str, str], list[dict]] = defaultdict(list)
    files_scanned = 0
    for s in profile["services"]:
        folder = source_root / s.get("src", s["k8s"])
        if not folder.is_dir():
            continue
        for f in sorted(folder.rglob("*")):
            rel = f.relative_to(source_root).as_posix()
            if not f.is_file() or f.suffix not in EXTS or any(x in "/" + rel for x in SKIP):
                continue
            if any(fnmatch.fnmatch(rel, p) for p in extra):
                continue
            files_scanned += 1
            for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                for m in set(token.findall(line)):
                    if m == s["k8s"]:
                        continue
                    hits[(s["k8s"], m)].append({"ref": f"{rel}:{i}", "comment": bool(COMMENT.match(line)),
                                                "url": f"http://{m}" in line})
    pairs = []
    for (a, b), hs in sorted(hits.items()):
        pairs.append({"src": a, "dst": b, "dst_kind": "service" if b in services else "datastore",
                      "src_name": services[a], "dst_name": targets[b], "n_hits": len(hs),
                      "active_hits": sum(not h["comment"] for h in hs),
                      "url_hits": sum(h["url"] and not h["comment"] for h in hs),
                      "refs": [h["ref"] for h in hs[:10]]})
    commit = subprocess.run(["git", "-C", str(source_root), "rev-parse", "HEAD"], capture_output=True,
                            text=True).stdout.strip() or None
    return {"system": profile["system"], "source_commit": commit, "files_scanned": files_scanned,
            "rule": "whole-token k8s workload name on a line of another service's folder",
            "skipped": list(SKIP) + extra, "n_pairs": len(pairs), "pairs": pairs}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--source-root", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--profile-excludes", action="store_true",
                    help="also skip the profile's source.s2_exclude patterns (used for RE2-SS)")
    a = ap.parse_args(argv)
    out = sweep(a.source_root, yaml.safe_load(a.profile.read_text(encoding="utf-8")), a.profile_excludes)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"[sweep] {out['files_scanned']} files, {out['n_pairs']} (service, workload) pairs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
