"""Schema and constraint checks (spec 007 FR9.2) as executable assertions.

Each check exists twice: a Python function over the KG document (offline, CI)
and, where it is expressible, a Cypher query over the loaded graph whose
expected result is empty. Both report the violating items.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Callable

RULES = {"R-CALL-M", "R-DEP", "R-USES", "R-OWNS", "R-EXP", "R-CUR"}
CONFIDENCE = {"high", "medium", "curated"}
OWNER_KINDS = {"chart_owner", "ddl", "curated"}
_PASCAL = re.compile(r"^[A-Z][A-Za-z0-9]*$")
SERVICE_KINDS = {"service", "load_generator"}


def _nodes(kg):
    return {n["name"]: n for n in kg["nodes"]}


def c_provenance(kg) -> list:
    return [f"{e['type']} {e['src']}->{e['dst']} {e.get('method') or ''}".strip() for e in kg["edges"]
            if not e["sources"] or e["rule"] not in RULES or e["confidence"] not in CONFIDENCE or not e["evidence"]]


def c_method_single_owner(kg) -> list:
    exp = Counter(e["dst"] for e in kg["edges"] if e["type"] == "EXPOSES")
    methods = [n["name"] for n in kg["nodes"] if n["label"] == "RpcMethod"]
    return [m for m in methods if exp[m] != 1]


def c_single_owner(kg) -> list:
    own = Counter(e["dst"] for e in kg["edges"] if e["type"] == "OWNS_DB")
    return [d for d, n in own.items() if n > 1]


def c_no_dangling(kg) -> list:
    used = {e["src"] for e in kg["edges"]} | {e["dst"] for e in kg["edges"]}
    return [n["name"] for n in kg["nodes"] if n["name"] not in used]


def c_label_name(kg) -> list:
    bad = []
    for n in kg["nodes"]:
        if n["label"] == "Service":
            bad.append(f"{n['name']}: generic :Service label")
        if n.get("kind") in SERVICE_KINDS and (n["label"] != n["name"] or not _PASCAL.match(n["name"])):
            bad.append(f"{n['name']}: label must equal PascalCase name")
    names = Counter(n["name"] for n in kg["nodes"])
    bad += [f"{k}: duplicate name" for k, v in names.items() if v > 1]
    return bad


def c_method_in_contract(kg) -> list:
    exp = {(e["src"], e["method"]) for e in kg["edges"] if e["type"] == "EXPOSES"}
    return [f"{e['src']}->{e['dst']}.{e['method']}" for e in kg["edges"]
            if e["type"] == "CALLS" and (e["dst"], e["method"]) not in exp]


def c_owner_not_from_uses(kg) -> list:
    return [f"{e['src']}->{e['dst']}" for e in kg["edges"] if e["type"] == "OWNS_DB"
            and not all(x["kind"] in OWNER_KINDS for x in e["evidence"])]


def c_endpoint_kinds(kg) -> list:
    nodes, bad = _nodes(kg), []
    for e in kg["edges"]:
        s, d = nodes.get(e["src"], {}), nodes.get(e["dst"], {})
        if e["type"] in ("CALLS", "DEPENDS_ON") and not (s.get("kind") in SERVICE_KINDS and d.get("kind") in SERVICE_KINDS):
            bad.append(f"{e['type']} {e['src']}->{e['dst']}")
        if e["type"] in ("USES_DB", "OWNS_DB") and not (s.get("kind") in SERVICE_KINDS and d.get("label") == "Database"):
            bad.append(f"{e['type']} {e['src']}->{e['dst']}")
        if e["type"] == "EXPOSES" and d.get("label") != "RpcMethod":
            bad.append(f"EXPOSES {e['src']}->{e['dst']}")
    return bad


def c_no_self_loop(kg) -> list:
    return [f"{e['type']} {e['src']}" for e in kg["edges"] if e["src"] == e["dst"]]


def c_curated_justified(kg) -> list:
    return [f"{e['type']} {e['src']}->{e['dst']}" for e in kg["edges"]
            for x in e["evidence"] if x["source"] == "S5" and not x.get("detail", "").strip()]


PY_CHECKS: list[tuple[str, str, Callable[[dict[str, Any]], list]]] = [
    ("K1", "every edge has >= 1 source, a known rule, a confidence and evidence", c_provenance),
    ("K2", "every RpcMethod is exposed by exactly one service", c_method_single_owner),
    ("K3", "at most one OWNS_DB per datastore", c_single_owner),
    ("K4", "no dangling nodes", c_no_dangling),
    ("K5", "label/name invariants (constitution section 4): label = PascalCase name, no :Service, unique names", c_label_name),
    ("K6", "every CALLS method is exposed by the callee (contract)", c_method_in_contract),
    ("K7", "OWNS_DB rests only on owner evidence (never derived from USES_DB)", c_owner_not_from_uses),
    ("K8", "edge endpoint kinds (service->service, service->Database, service->RpcMethod)", c_endpoint_kinds),
    ("K9", "no self loops", c_no_self_loop),
    ("K10", "every curated (S5) evidence item carries a justification", c_curated_justified),
]


def run_python_checks(kg: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for cid, desc, fn in PY_CHECKS:
        v = fn(kg)
        out.append({"id": cid, "description": desc, "passed": not v, "violations": v})
    return out


# Cypher versions (expected: empty result). Run by `cli.py load --execute`.
CYPHER_ASSERTIONS: list[dict[str, str]] = [
    {"id": "K1", "cypher": "MATCH (a)-[r]->(b) WHERE r.sources IS NULL OR size(r.sources) = 0 OR r.rule IS NULL "
                           "OR r.confidence IS NULL OR r.evidence IS NULL OR size(r.evidence) = 0 "
                           "RETURN a.name AS src, type(r) AS t, b.name AS dst"},
    {"id": "K2", "cypher": "MATCH (m:RpcMethod) OPTIONAL MATCH (s)-[:EXPOSES]->(m) WITH m, count(s) AS c "
                           "WHERE c <> 1 RETURN m.name AS method, c"},
    {"id": "K3", "cypher": "MATCH (s)-[:OWNS_DB]->(d) WITH d, count(s) AS c WHERE c > 1 RETURN d.name AS db, c"},
    {"id": "K4", "cypher": "MATCH (n) WHERE NOT (n)--() RETURN n.name AS dangling"},
    {"id": "K5", "cypher": "MATCH (n) WHERE n.kind IN ['service', 'load_generator'] AND NOT n.name IN labels(n) "
                           "RETURN n.name AS name, labels(n) AS labels"},
    {"id": "K5b", "cypher": "MATCH (n:Service) RETURN n.name AS generic_service_label"},
    # OPTIONAL MATCH instead of EXISTS { ... }: Memgraph 3.x fails to plan the
    # correlated EXISTS subquery ("Expected to generate all filters").
    {"id": "K6", "cypher": "MATCH (a)-[c:CALLS]->(b) OPTIONAL MATCH (b)-[:EXPOSES]->(m:RpcMethod) "
                           "WHERE m.method = c.method WITH a, b, c, count(m) AS k WHERE k = 0 "
                           "RETURN a.name AS src, b.name AS dst, c.method AS method"},
    {"id": "K9", "cypher": "MATCH (a)-[r]->(a) RETURN a.name AS node, type(r) AS t"},
]
