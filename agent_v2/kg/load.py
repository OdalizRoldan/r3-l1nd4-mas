"""Load a v2 KG document into its own Memgraph stack, with guards.

    uv run python -I agent_v2/kg/cli.py load --profile config/v2/profiles/ob_upstream.yaml \
        --kg experiments/v2/kg/ob/kg.json [--execute]

Guards (spec 007: v1 on 7687 and OTel on 7688 are never touched):
1. the Bolt port comes from the profile and must not be 7687 or 7688;
2. the target graph must be empty, or contain only nodes with
   kg_version = "v2" and system = <profile system>; anything else aborts
   before the clear;
3. after loading, node and edge counts must equal the document's.

Without --execute nothing is written: the plan and statements are printed.

Perturbed (renamed) KG, spec 007 RDS-063/064 and spec 008 RCE-025:

    uv run python -I agent_v2/kg/cli.py load --profile config/v2/profiles/ob_upstream.yaml \
        --kg experiments/v2/kg/ob/kg.json --perturbation neutral \
        --bolt-uri bolt://localhost:7692 [--execute] [--report-out FILE]

The document is renamed with the versioned map (``Perturbation.load``, sha256-checked
against the manifest and against this KG export) and loaded into a SEPARATE stack:

4. ``--bolt-uri`` is required and must not be 7687/7688, the port of any unperturbed v2
   profile in config/v2/profiles/ (7689 OB, 7691 TT) or 7690 (reserved for RE2-SS);
5. on top of guard 2, the target must not hold any node whose ``name`` is an original
   (unrenamed) node name, so an unperturbed graph is never cleared;
6. after loading: counts equal the original document's, the Cypher assertions pass (K5 in
   its renamed form: label = camel(name)), and a dump of every node and edge property
   (the leak gate's Memgraph dump) contains zero original rename tokens.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import re

from agent_v2.kg.cypher import statements
from agent_v2.kg.model import bolt_port, check_bolt_uri, load_profile

PROFILE_DIR = Path(__file__).resolve().parents[2] / "config/v2/profiles"
RESERVED_UNPERTURBED_PORTS = (7690,)  # RE2-SS (spec 007 plan section 1)
_BOLT_URI = re.compile(r"^\s*bolt_uri:\s*(\S+)", re.M)


class LoadRefused(RuntimeError):
    pass


def guard_graph(session, system: str) -> int:
    total = session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
    foreign = session.run(
        "MATCH (n) WHERE n.kg_version IS NULL OR n.kg_version <> 'v2' OR n.system IS NULL "
        "OR n.system <> $s RETURN count(n) AS c", s=system).single()["c"]
    if foreign:
        raise LoadRefused(f"target graph holds {foreign} node(s) that are not v2/{system}; refusing to clear it")
    return total


def unperturbed_ports(profile_dir: Path = PROFILE_DIR) -> set[int]:
    """Bolt ports of every unperturbed v2 stack: the ports the v2 profiles declare plus the
    reserved ones. A renamed KG must never be loaded there."""
    ports = set(RESERVED_UNPERTURBED_PORTS)
    for f in sorted(profile_dir.glob("*.yaml")):
        ports.update(bolt_port(u) for u in _BOLT_URI.findall(f.read_text(encoding="utf-8")))
    return ports


def check_perturbed_uri(uri: str, profile_dir: Path = PROFILE_DIR) -> None:
    check_bolt_uri(uri)
    port = bolt_port(uri)
    if port in unperturbed_ports(profile_dir):
        raise LoadRefused(f"bolt port {port} holds an unperturbed v2 graph (or is reserved for "
                          "one); a renamed KG needs its own stack (7692 OB, 7693 TT)")


def guard_perturbed_graph(session, system: str, original_names: list[str]) -> int:
    total = guard_graph(session, system)
    orig = session.run("MATCH (n) WHERE n.name IN $names RETURN count(n) AS c",
                       names=original_names).single()["c"]
    if orig:
        raise LoadRefused(f"target graph holds {orig} node(s) with original (unrenamed) names: "
                          "it is an unperturbed graph; refusing to clear it")
    return total


def perturbed_checks(session, system: str, tokens: list[str]) -> list[dict[str, object]]:
    """K5 in its renamed form plus the leak gate's Memgraph dump scan."""
    from agent_v2.perturbation.gate import Q_DUMP_EDGES, Q_DUMP_NODES
    from agent_v2.perturbation.leak_test import scan
    from agent_v2.perturbation.rename_map import camel

    rows = [r.data() for r in session.run(
        "MATCH (n) WHERE n.kind IN ['service', 'load_generator'] "
        "RETURN n.name AS name, labels(n) AS labels")]
    bad = [r for r in rows if r["labels"] != [camel(r["name"])]]
    nodes = [r.data() for r in session.run(Q_DUMP_NODES, system=system)]
    edges = [r.data() for r in session.run(Q_DUMP_EDGES, system=system)]
    hits = scan({"graph_nodes": nodes, "graph_edges": edges}, tokens)
    return [{"id": "K5n", "passed": not bad, "violations": bad[:20]},
            {"id": "rename_leak_dump", "passed": not hits, "dumped_nodes": len(nodes),
             "dumped_edges": len(edges), "n_tokens": len(tokens),
             "violations": [{"token": h.token, "where": h.where} for h in hits[:20]]}]


def run_assertions(session, assertions: list[dict[str, str]]) -> list[dict[str, object]]:
    out = []
    for a in assertions:
        rows = [r.data() for r in session.run(a["cypher"])]
        out.append({"id": a["id"], "passed": not rows, "violations": rows[:20]})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Load a v2 KG into its Memgraph stack (guarded)")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--kg", required=True)
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--assertions-out", help="write Cypher constraint results here (JSON)")
    ap.add_argument("--perturbation", choices=["neutral"],
                    help="load the renamed KG (versioned rename map) into a separate stack")
    ap.add_argument("--bolt-uri", help="target of a --perturbation load (7692 OB, 7693 TT)")
    ap.add_argument("--rename-dir", type=Path, help="rename map folder (default: "
                    "experiments/v2/perturbation)")
    ap.add_argument("--report-out", help="write the --perturbation load report here (JSON)")
    a = ap.parse_args(argv)

    prof = load_profile(a.profile)
    kg = json.loads(Path(a.kg).read_text(encoding="utf-8"))
    if kg["system"] != prof.system:
        raise LoadRefused(f"KG system {kg['system']} != profile system {prof.system}")
    if a.perturbation:
        return _load_perturbed(a, prof, kg)
    if a.bolt_uri or a.report_out or a.rename_dir:
        raise LoadRefused("--bolt-uri/--report-out/--rename-dir only apply to --perturbation; "
                          "an unperturbed load always targets the profile's stack")
    uri = prof.bolt_uri
    check_bolt_uri(uri)
    stmts = statements(kg)
    print(f"[load] target {uri} system={prof.system}: {kg['n_nodes']} nodes, {kg['n_edges']} edges, "
          f"{len(stmts)} statements", file=sys.stderr)
    if not a.execute:
        print("[load] dry run (no --execute): nothing written", file=sys.stderr)
        return 0

    from neo4j import GraphDatabase

    from agent_v2.kg.validator.constraints import CYPHER_ASSERTIONS

    with GraphDatabase.driver(uri, auth=("", "")) as drv, drv.session() as s:
        before = guard_graph(s, prof.system)
        print(f"[load] guard ok ({before} v2/{prof.system} nodes present); clearing", file=sys.stderr)
        s.run("MATCH (n) DETACH DELETE n").consume()
        for st in stmts:
            s.run(st).consume()
        n = s.run("MATCH (n) RETURN count(n) AS c").single()["c"]
        m = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
        if (n, m) != (kg["n_nodes"], kg["n_edges"]):
            raise LoadRefused(f"post-load counts {n}/{m} != document {kg['n_nodes']}/{kg['n_edges']}")
        print(f"[load] loaded {n} nodes / {m} edges", file=sys.stderr)
        results = run_assertions(s, CYPHER_ASSERTIONS)
    for r in results:
        print(f"[load] assertion {r['id']}: {'pass' if r['passed'] else 'FAIL'}", file=sys.stderr)
    if a.assertions_out:
        Path(a.assertions_out).write_text(json.dumps(
            {"bolt_uri": uri, "nodes": n, "edges": m, "assertions": results}, indent=2) + "\n", encoding="utf-8")
    return 0 if all(r["passed"] for r in results) else 1


def _load_perturbed(a: argparse.Namespace, prof, kg: dict) -> int:
    import hashlib

    from agent_v2.perturbation.gate import Perturbation
    from agent_v2.perturbation.rename_map import OUT_DIR

    if not a.bolt_uri:
        raise LoadRefused("--perturbation needs --bolt-uri: the separate renamed-KG stack")
    uri = a.bolt_uri
    check_perturbed_uri(uri)
    pert = Perturbation.load(prof.system, a.rename_dir or OUT_DIR, kg=kg)
    doc = pert.renamed_kg
    if (doc["n_nodes"], doc["n_edges"], len(doc["nodes"]), len(doc["edges"])) != \
            (kg["n_nodes"], kg["n_edges"], kg["n_nodes"], kg["n_edges"]):
        raise LoadRefused("the renamed document does not have the original counts")
    stmts = statements(doc)
    doc_sha = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
    print(f"[load] PERTURBED ({a.perturbation}) target {uri} system={prof.system}: "
          f"{doc['n_nodes']} nodes, {doc['n_edges']} edges, {len(stmts)} statements, "
          f"{len(pert.tokens)} rename tokens", file=sys.stderr)
    if not a.execute:
        print("[load] dry run (no --execute): nothing written", file=sys.stderr)
        return 0

    from neo4j import GraphDatabase

    from agent_v2.kg.validator.constraints import CYPHER_ASSERTIONS

    original_names = sorted({n["name"] for n in kg["nodes"]})
    with GraphDatabase.driver(uri, auth=("", "")) as drv, drv.session() as s:
        before = guard_perturbed_graph(s, prof.system, original_names)
        print(f"[load] guard ok ({before} renamed v2/{prof.system} nodes present); clearing",
              file=sys.stderr)
        s.run("MATCH (n) DETACH DELETE n").consume()
        for st in stmts:
            s.run(st).consume()
        n = s.run("MATCH (n) RETURN count(n) AS c").single()["c"]
        m = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
        if (n, m) != (kg["n_nodes"], kg["n_edges"]):
            raise LoadRefused(f"post-load counts {n}/{m} != original {kg['n_nodes']}/{kg['n_edges']}")
        print(f"[load] loaded {n} nodes / {m} edges", file=sys.stderr)
        results = run_assertions(s, [x for x in CYPHER_ASSERTIONS if x["id"] != "K5"])
        results += perturbed_checks(s, prof.system, pert.tokens)
    for r in results:
        print(f"[load] check {r['id']}: {'pass' if r['passed'] else 'FAIL'}", file=sys.stderr)
    if a.report_out:
        Path(a.report_out).write_text(json.dumps(
            {"bolt_uri": uri, "system": prof.system, "perturbation": pert.describe(),
             "renamed_kg_sha256": doc_sha,
             "original": {"nodes": kg["n_nodes"], "edges": kg["n_edges"]},
             "loaded": {"nodes": n, "edges": m}, "checks": results}, indent=2) + "\n",
            encoding="utf-8")
    return 0 if all(r["passed"] for r in results) else 1
