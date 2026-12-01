"""S3 contract source: gRPC services and methods from `.proto` files (tree-sitter).

Produces `EXPOSES` candidates (workload -> RpcMethod) for every rpc of a proto
service that the profile maps to a deployed workload, and the contract table
{proto service: {method}} used by S2 and fusion to check method names.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from agent_v2.kg.model import Candidate, Evidence, Profile


def rpc_node_name(service_node: str, method: str) -> str:
    return f"{service_node}.{method}"


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def parse_proto(data: bytes, parser) -> dict[str, list[tuple[str, int]]]:
    """{proto service: [(method, line), ...]} in file order."""
    tree = parser.parse(data)
    out: dict[str, list[tuple[str, int]]] = {}
    for n in _walk(tree.root_node):
        if n.type != "service":
            continue
        name_node = next((c for c in n.children if c.type == "service_name"), None)
        if name_node is None:
            continue
        sname = name_node.text.decode()
        methods = []
        for c in n.children:
            if c.type == "rpc":
                rn = next((x for x in c.children if x.type == "rpc_name"), None)
                if rn is not None:
                    methods.append((rn.text.decode(), c.start_point[0] + 1))
        out[sname] = methods
    return out


def extract(source_root: Path, profile: Profile, get_parser: Callable[[str], Any]) -> dict[str, Any]:
    parser = get_parser("proto")
    by_proto = profile.by_proto_service()
    contract: dict[str, list[str]] = {}
    candidates: list[Candidate] = []
    unmapped: list[str] = []
    for rel in profile.raw["source"]["proto_files"]:
        services = parse_proto((source_root / rel).read_bytes(), parser)
        for sname, methods in services.items():
            contract[sname] = [m for m, _ in methods]
            node = by_proto.get(sname)
            if node is None:
                unmapped.append(sname)
                continue
            for m, line in methods:
                candidates.append(Candidate("EXPOSES", node, rpc_node_name(node, m), m, Evidence(
                    "S3", "proto_rpc", f"{rel}:{line}", f"service {sname} {{ rpc {m} }}")))
    return {"candidates": candidates, "contract": contract, "unmapped_proto_services": unmapped}
