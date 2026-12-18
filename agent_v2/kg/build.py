"""Build the v2 KG for one system: S1-S5 extraction, fusion, JSON + Cypher artifacts.

    uv run python -I agent_v2/kg/cli.py build \
        --profile config/v2/profiles/ob_upstream.yaml \
        --source-root <checkout of profile source.commit> \
        --s4 experiments/v2/kg/ob/s4_observed_dev.json \
        --out-dir experiments/v2/kg/ob

tree-sitter is needed for S2/S3 only. Its outputs are frozen in
`candidates.json`, so fusion, validation and tests run without it
(`--from-candidates`).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from agent_v2.kg import fusion
from agent_v2.kg.cypher import to_cypher
from agent_v2.kg.model import Candidate, Evidence, Profile, file_sha256, load_profile
from agent_v2.kg.sources import s1_config, s2_code, s3_contract, s4_traces, s5_curated


def curated_path(profile: Profile) -> Path:
    return profile.path.with_name(profile.path.stem + ".curated.yaml")


def _get_parser_factory():
    try:
        import tree_sitter_language_pack as tslp
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise SystemExit(
            "S2/S3 need tree-sitter: run `uv sync` (tree-sitter-language-pack is a project dependency) "
            "or rebuild from frozen candidates with --from-candidates") from exc
    return tslp.get_parser


def _ts_versions() -> dict[str, str]:
    import importlib.metadata as md
    out = {}
    for pkg in ("tree-sitter", "tree-sitter-language-pack"):
        try:
            out[pkg] = md.version(pkg)
        except md.PackageNotFoundError:
            out[pkg] = "absent"
    return out


def extract_all(profile: Profile, source_root: Path, s4_path: Path | None, get_parser=None) -> dict[str, Any]:
    """S1-S5 candidates. `s4_path` None builds without S4 (RE2-TT: no trace
    source until the author decides how to build one, see RULES.md)."""
    get_parser = get_parser or _get_parser_factory()
    s3 = s3_contract.extract(source_root, profile, get_parser)
    s1 = s1_config.extract(source_root, profile)
    config_targets: dict[str, set[str]] = {}
    for c in s1["candidates"]:
        if c.type == "USES_DB":
            config_targets.setdefault(c.src, set()).add(c.dst)
    s2 = s2_code.extract(source_root, profile, s3["contract"], get_parser, config_targets)
    if s4_path is not None:
        observed = json.loads(s4_path.read_text(encoding="utf-8"))
        s4 = s4_traces.candidates(observed, f"traces.csv normal window, split={observed['split']}, "
                                            f"n={observed['n_cases']} cases")
        s4_input = {"path": s4_path.as_posix(), "sha256": file_sha256(s4_path),
                    "split": observed["split"], "n_cases": observed["n_cases"],
                    "unmapped_services": observed["unmapped_services"],
                    "datastore_ops_total": observed["datastore_ops_total"]}
    else:
        s4, s4_input = [], None
    s5 = s5_curated.load(curated_path(profile), profile.node_names())

    inputs = sorted(set(s1["files"]) | set(profile.raw["source"]["proto_files"]) | set(s3.get("files", []))
                    | ({profile.raw["source"]["helm_values"]} if profile.raw["source"].get("helm_values") else set()))
    cands = s1["candidates"] + s2["candidates"] + s3["candidates"] + s4 + s5["candidates"]
    return {
        "system": profile.system,
        "profile": profile.path.as_posix(),
        "profile_sha256": profile.sha256(),
        "source": {k: profile.raw["source"][k] for k in ("repo", "tag", "commit", "service_repos")
                   if k != "service_repos" or profile.raw["source"].get(k)},
        "tooling": _ts_versions(),
        "input_sha256": {rel: file_sha256(source_root / rel) for rel in inputs},
        "s4_input": s4_input,
        "s1": {"workloads": s1["workloads"], "unresolved_env": s1["unresolved_env"]},
        "s2": {"files_scanned": s2["files_scanned"], "dropped": s2["dropped"], "unresolved": s2["unresolved"]},
        "s3": {"contract": s3["contract"], "unmapped_proto_services": s3["unmapped_proto_services"],
               **({k: s3[k] for k in ("unresolved_mappings", "services_without_contract") if k in s3})},
        "s5": {"path": s5["path"], "n": len(s5["candidates"])},
        "candidates": [
            {"type": c.type, "src": c.src, "dst": c.dst, "method": c.method, **c.evidence.as_dict()}
            for c in sorted(cands, key=lambda c: (c.evidence.source, c.key(), c.evidence.ref))
        ],
    }


def candidates_from_json(doc: dict[str, Any]) -> list[Candidate]:
    return [Candidate(c["type"], c["src"], c["dst"], c["method"],
                      Evidence(c["source"], c["kind"], c["ref"], c.get("detail", "")))
            for c in doc["candidates"]]


def kg_document(profile: Profile, cand_doc: dict[str, Any], exclude=()) -> dict[str, Any]:
    fused = fusion.fuse(candidates_from_json(cand_doc), profile, exclude)
    edges = [e.as_dict() for e in fused["edges"]]
    counts: dict[str, int] = {}
    for e in edges:
        counts[e["type"]] = counts.get(e["type"], 0) + 1
    return {
        "system": profile.system,
        "kg_version": "v2",
        "profile_sha256": cand_doc["profile_sha256"],
        "source": cand_doc["source"],
        "excluded_sources": fused["excluded_sources"],
        "n_nodes": len(fused["nodes"]),
        "n_edges": len(edges),
        "edge_counts": dict(sorted(counts.items())),
        "nodes": fused["nodes"],
        "edges": edges,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the v2 multi-source KG (spec 007 M3)")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--out-dir", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--source-root", help="checkout of the profile's source.commit")
    g.add_argument("--from-candidates", action="store_true", help="reuse <out-dir>/candidates.json")
    ap.add_argument("--s4", help="S4 aggregate (dev split); required with --source-root unless --no-s4")
    ap.add_argument("--no-s4", action="store_true",
                    help="build without S4 (no trace source for this system, e.g. RE2-TT)")
    a = ap.parse_args(argv)

    prof = load_profile(a.profile)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cpath = out / "candidates.json"
    if a.source_root:
        if not a.s4 and not a.no_s4:
            ap.error("--s4 is required with --source-root (or --no-s4)")
        doc = extract_all(prof, Path(a.source_root), None if a.no_s4 else Path(a.s4))
        cpath.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        print(f"[build] {len(doc['candidates'])} candidates -> {cpath}", file=sys.stderr)
    else:
        doc = json.loads(cpath.read_text(encoding="utf-8"))
    kg = kg_document(prof, doc)
    (out / "kg.json").write_text(json.dumps(kg, indent=2) + "\n", encoding="utf-8")
    (out / "kg.cypher").write_text(to_cypher(kg), encoding="utf-8")
    print(f"[build] KG {kg['n_nodes']} nodes / {kg['n_edges']} edges {kg['edge_counts']}", file=sys.stderr)
    return 0
