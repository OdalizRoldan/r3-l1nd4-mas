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
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from agent_v2.kg.cypher import statements
from agent_v2.kg.model import check_bolt_uri, load_profile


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
    a = ap.parse_args(argv)

    prof = load_profile(a.profile)
    uri = prof.bolt_uri
    check_bolt_uri(uri)
    kg = json.loads(Path(a.kg).read_text(encoding="utf-8"))
    if kg["system"] != prof.system:
        raise LoadRefused(f"KG system {kg['system']} != profile system {prof.system}")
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
