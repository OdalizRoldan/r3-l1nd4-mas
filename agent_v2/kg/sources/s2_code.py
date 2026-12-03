"""S2 code source: client-stub invocations and datastore drivers via tree-sitter.

No regex over source text (spec 007 FR7): files are parsed into ASTs and the
patterns of the profile (`code:`) are applied to identifier text of specific
node kinds only.

- gRPC client calls. A stub is the result of a constructor call matching the
  language's `stub_constructor` (Go `pb.NewCartServiceClient(conn)`, Python
  `demo_pb2_grpc.CartServiceStub(channel)`). A method call on a stub (either
  chained on the constructor or on a name bound to it in the same file) is a
  `CALLS{method}` candidate from the service that owns the file to the workload
  that implements the stub's proto service.
- Datastore drivers (`code.drivers`): invocation or type names mapped to an
  engine; resolved to the deployed datastore of that engine (`USES_DB`).
  Drivers of engines that are not deployed are kept as `dropped` (logged).
- DDL string literals (`CREATE TABLE`) in a file with a driver: `OWNS_DB`
  evidence for that engine (none in Online Boutique).
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Any, Callable

from agent_v2.kg.model import Candidate, Evidence, Profile

EXTENSIONS = {".go": "go", ".py": "python", ".cs": "csharp", ".java": "java", ".js": "javascript"}

# Node kinds per tree-sitter grammar. Only Go and Python have stub patterns in
# the OB profile; the table is the place to add a language.
SYNTAX = {
    "go": {
        "call": "call_expression", "function": "function",
        "member": "selector_expression", "object": "operand", "name": "field",
        "assign": {"short_var_declaration": ("left", "right"), "assignment_statement": ("left", "right"),
                   "var_spec": ("name", "value")},
        "string": {"interpreted_string_literal", "raw_string_literal"},
    },
    "python": {
        "call": "call", "function": "function",
        "member": "attribute", "object": "object", "name": "attribute",
        "assign": {"assignment": ("left", "right")},
        "string": {"string"},
    },
    "csharp": {
        "call": "invocation_expression", "function": "function",
        "member": "member_access_expression", "object": "expression", "name": "name",
        "assign": {},
        "string": {"string_literal", "verbatim_string_literal", "raw_string_literal"},
        "type_parents": {"variable_declaration", "object_creation_expression"},
    },
    "java": {
        "call": "method_invocation", "function": None,
        "member": None, "object": "object", "name": "name",
        "assign": {}, "string": {"string_literal"},
    },
    "javascript": {
        "call": "call_expression", "function": "function",
        "member": "member_expression", "object": "object", "name": "property",
        "assign": {}, "string": {"string"},
    },
}


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def _txt(n) -> str:
    return n.text.decode("utf-8", "replace") if n is not None else ""


def _excluded(rel: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) for p in patterns)


class _FileScan:
    def __init__(self, lang: str, ctor_re: re.Pattern | None):
        self.syn = SYNTAX[lang]
        self.ctor_re = ctor_re

    def ctor_service(self, n) -> str | None:
        """Proto service name if `n` is a stub constructor call."""
        if self.ctor_re is None or n is None or n.type != self.syn["call"]:
            return None
        fn = n.child_by_field_name(self.syn["function"])
        if fn is None:
            return None
        name = fn.child_by_field_name(self.syn["name"]) if fn.type == self.syn["member"] else fn
        m = self.ctor_re.match(_txt(name)) if name is not None else None
        return m.group("service") if m else None

    def bindings(self, root) -> dict[str, str]:
        out: dict[str, str] = {}
        for n in _walk(root):
            fields = self.syn["assign"].get(n.type)
            if not fields:
                continue
            left, right = n.child_by_field_name(fields[0]), n.child_by_field_name(fields[1])
            if left is None or right is None:
                continue
            lefts = left.named_children if left.type in ("expression_list", "pattern_list") else [left]
            rights = right.named_children if right.type in ("expression_list",) else [right]
            for lnode, rnode in zip(lefts, rights):
                svc = self.ctor_service(rnode)
                if svc:
                    out[_txt(lnode)] = svc
        return out

    def stub_calls(self, root):
        binds = self.bindings(root)
        for n in _walk(root):
            if n.type != self.syn["call"]:
                continue
            fn = n.child_by_field_name(self.syn["function"])
            if fn is None or fn.type != self.syn["member"]:
                continue
            obj = fn.child_by_field_name(self.syn["object"])
            method = _txt(fn.child_by_field_name(self.syn["name"]))
            svc = self.ctor_service(obj) or binds.get(_txt(obj))
            if svc:
                yield svc, method, n.start_point[0] + 1


def _drivers(root, lang: str, specs: list[dict[str, str]]):
    syn = SYNTAX[lang]
    for n in _walk(root):
        if n.type == syn["call"] and syn["function"]:
            fn = n.child_by_field_name(syn["function"])
            text = re.sub(r"\s+", "", _txt(fn))
            text = re.sub(r"<.*>$", "", text)  # strip generic args
            for s in specs:
                if s["kind"] == "invocation" and (text == s["name"] or text.endswith("." + s["name"])):
                    yield s, n.start_point[0] + 1
        elif n.type == "identifier" and n.parent is not None and n.parent.type in syn.get("type_parents", ()):
            for s in specs:
                if s["kind"] == "type" and _txt(n) == s["name"]:
                    yield s, n.start_point[0] + 1


def _has_ddl(root, lang: str) -> int | None:
    for n in _walk(root):
        if n.type in SYNTAX[lang]["string"] and "CREATE TABLE" in _txt(n).upper():
            return n.start_point[0] + 1
    return None


def extract(source_root: Path, profile: Profile, contract: dict[str, list[str]],
            get_parser: Callable[[str], Any]) -> dict[str, Any]:
    src = profile.raw["source"]
    code = profile.raw.get("code", {})
    excludes = src.get("s2_exclude", [])
    by_proto = profile.by_proto_service()
    by_engine = profile.datastore_by_engine()
    undeployed = set(profile.raw.get("undeployed_engines", []))

    candidates: list[Candidate] = []
    dropped: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    files_scanned: dict[str, int] = {}
    parsers: dict[str, Any] = {}

    for svc in profile.services:
        if not svc.get("src"):
            continue
        base = source_root / src["src_dir"] / svc["src"]
        caller = svc["name"]
        n_files = 0
        for f in sorted(base.rglob("*")):
            lang = EXTENSIONS.get(f.suffix)
            if lang is None or not f.is_file():
                continue
            rel = f.relative_to(source_root).as_posix()
            if _excluded(rel, excludes):
                continue
            if lang not in parsers:
                parsers[lang] = get_parser(lang)
            root = parsers[lang].parse(f.read_bytes()).root_node
            n_files += 1

            ctor = (code.get(lang) or {}).get("stub_constructor")
            if ctor:
                scan = _FileScan(lang, re.compile(ctor))
                for psvc, method, line in scan.stub_calls(root):
                    callee = by_proto.get(psvc)
                    ref = f"{rel}:{line}"
                    if psvc not in contract or method not in contract.get(psvc, []):
                        unresolved.append({"caller": caller, "stub": psvc, "method": method, "ref": ref,
                                           "reason": "stub or method not in the S3 contract"})
                        continue
                    if callee is None:
                        unresolved.append({"caller": caller, "stub": psvc, "method": method, "ref": ref,
                                           "reason": "proto service not deployed"})
                        continue
                    if callee == caller:
                        dropped.append({"type": "CALLS", "src": caller, "dst": callee, "method": method,
                                        "ref": ref, "reason": "self call (demo/test client in the service tree)"})
                        continue
                    candidates.append(Candidate("CALLS", caller, callee, method, Evidence(
                        "S2", "stub_call", ref, f"{psvc}.{method} via generated client stub")))

            specs = (code.get("drivers") or {}).get(lang) or []
            engines_here: set[str] = set()
            for spec, line in _drivers(root, lang, specs):
                engine, ref = spec["engine"], f"{rel}:{line}"
                engines_here.add(engine)
                targets = by_engine.get(engine, [])
                if engine in undeployed or not targets:
                    dropped.append({"type": "USES_DB", "src": caller, "engine": engine, "ref": ref,
                                    "reason": "driver for an engine the deployment does not run"})
                elif len(targets) > 1:
                    dropped.append({"type": "USES_DB", "src": caller, "engine": engine, "ref": ref,
                                    "reason": f"ambiguous: {len(targets)} deployed {engine} datastores"})
                else:
                    candidates.append(Candidate("USES_DB", caller, targets[0], None, Evidence(
                        "S2", "driver", ref, f"{spec['kind']} {spec['name']} ({engine})")))
            ddl_line = _has_ddl(root, lang) if engines_here else None
            if ddl_line:
                for engine in sorted(engines_here):
                    targets = by_engine.get(engine, [])
                    if engine in undeployed or len(targets) != 1:
                        dropped.append({"type": "OWNS_DB", "src": caller, "engine": engine,
                                        "ref": f"{rel}:{ddl_line}", "reason": "DDL for an undeployed or ambiguous engine"})
                    else:
                        candidates.append(Candidate("OWNS_DB", caller, targets[0], None, Evidence(
                            "S2", "ddl", f"{rel}:{ddl_line}", f"CREATE TABLE literal next to a {engine} driver")))
        files_scanned[caller] = n_files

    # One candidate per (type, src, dst, method, ref) is enough.
    uniq: dict[tuple, Candidate] = {}
    for c in candidates:
        uniq.setdefault(c.key() + (c.evidence.ref,), c)
    return {"candidates": list(uniq.values()), "dropped": dropped, "unresolved": unresolved,
            "files_scanned": files_scanned}
