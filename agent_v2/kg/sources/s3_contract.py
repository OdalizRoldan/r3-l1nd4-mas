"""S3 contract source: the methods each workload exposes (tree-sitter).

Two contract kinds (profile `contract.kind`):
- `proto` (default, gRPC): every rpc of a `.proto` service that the profile
  maps to a deployed workload; contract unit = proto service.
- `spring_mvc` (REST): every endpoint declared by a Spring MVC controller
  (`@RestController`/`@Controller`, class-level `@RequestMapping` prefix +
  method-level `@Get/Post/Put/Delete/PatchMapping` or `@RequestMapping(method=)`)
  in the workload's source tree; contract unit = the workload (k8s name);
  method = "VERB /path/template" (agent_v2/kg/sources/rest.py).
- `rest` (Sock Shop, spec 008 RCE-040): the route parsers listed in
  `contract.parsers`: `spring_mvc` (as above), `spring_data_rest` (repository
  interfaces exported by Spring Data REST) and `gorilla_mux` (Go
  `r.Methods(V).Path(p)` / `PathPrefix(p)`, the latter written `p/**`).

Produces `EXPOSES` candidates (workload -> RpcMethod) and the contract table
{unit: [method]} used by S2 and fusion to check method names.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from agent_v2.kg.model import Candidate, Evidence, Profile
from agent_v2.kg.sources import rest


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
    if profile.contract_kind in ("spring_mvc", "rest"):
        return extract_spring(source_root, profile, get_parser)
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


def _excluded(rel: str, patterns: list[str]) -> bool:
    import fnmatch
    return any(fnmatch.fnmatch(rel, p) for p in patterns)


# Route parsers of a REST contract: language, file suffix, parser, evidence kind.
PARSERS = {
    "spring_mvc": ("java", ".java", rest.spring_endpoints, "rest_mapping"),
    "spring_data_rest": ("java", ".java", rest.spring_data_rest_endpoints, "rest_repository"),
    "gorilla_mux": ("go", ".go", rest.gorilla_mux_endpoints, "rest_route"),
}


def rest_parsers(profile: Profile) -> list[str]:
    """`spring_mvc` kind = Spring MVC controllers only (TT); `rest` kind = the list in
    `contract.parsers` (Sock Shop: spring_mvc, spring_data_rest, gorilla_mux)."""
    if profile.contract_kind == "spring_mvc":
        return ["spring_mvc"]
    return list((profile.raw.get("contract") or {}).get("parsers") or [])


def extract_spring(source_root: Path, profile: Profile, get_parser: Callable[[str], Any]) -> dict[str, Any]:
    src = profile.raw["source"]
    excludes = src.get("s2_exclude", [])
    kinds = [PARSERS[k] for k in rest_parsers(profile)]
    parsers = {lang: get_parser(lang) for lang in sorted({k[0] for k in kinds})}
    suffixes = sorted({k[1] for k in kinds})
    contract: dict[str, list[str]] = {}
    candidates: list[Candidate] = []
    unresolved: list[dict[str, Any]] = []
    files: list[str] = []
    no_contract: list[str] = []
    for svc in profile.services:
        if svc.get("src") is None:
            continue
        base = source_root / src["src_dir"] / svc["src"]
        node, seen = svc["name"], {}
        for f in sorted(p for suf in suffixes for p in base.rglob("*" + suf)):
            rel = f.relative_to(source_root).as_posix()
            if _excluded(rel, excludes):
                continue
            tree = None
            for lang, suf, fn, ev_kind in kinds:
                if f.suffix != suf:
                    continue
                if tree is None:
                    tree = parsers[lang].parse(f.read_bytes()).root_node
                eps, unres = fn(tree)
                unresolved += [{**u, "service": node, "ref": f"{rel}:{u['line']}"} for u in unres]
                if eps and rel not in files:
                    files.append(rel)
                for e in eps:
                    mid = rest.method_id(e["verb"], e["path"])
                    if mid in seen:
                        continue
                    seen[mid] = e
                    candidates.append(Candidate("EXPOSES", node, rpc_node_name(node, mid), mid, Evidence(
                        "S3", ev_kind, f"{rel}:{e['line']}", f"{e['handler']} -> {mid}")))
        if seen:
            contract[svc["k8s"]] = sorted(seen)
        else:
            no_contract.append(node)
    return {"candidates": candidates, "contract": contract, "unmapped_proto_services": [],
            "files": files, "unresolved_mappings": unresolved, "services_without_contract": no_contract}
