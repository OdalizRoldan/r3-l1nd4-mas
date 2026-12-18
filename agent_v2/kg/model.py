"""Data model and profile loader for the v2 multi-source KG (spec 007 FR7-FR9).

Every extractor (S1-S5) emits `Candidate`s: one typed edge plus the evidence
that supports it. Fusion (`fusion.py`) applies the published rules (RULES.md)
to turn candidates into `KgEdge`s carrying `sources`, `rule` and `confidence`.

No module in agent_v2/kg imports v1 code (agent/).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SOURCES = ("S1", "S2", "S3", "S4", "S5")
SOURCE_NAMES = {
    "S1": "config (k8s manifests, chart values, service config files)",
    "S2": "code (tree-sitter AST)",
    "S3": "contract (proto services or REST controller mappings)",
    "S4": "observed (normal-window traces, dev split)",
    "S5": "curated (YAML with justification)",
}
EDGE_TYPES = ("CALLS", "DEPENDS_ON", "USES_DB", "EXPOSES")  # OWNS_DB dropped 2026-12-10
FORBIDDEN_PORTS = (7687, 7688)  # v1 (frozen) and OTel demo stacks
REST_PARSERS = ("spring_mvc", "spring_data_rest", "gorilla_mux")

_PASCAL = re.compile(r"^[A-Z][A-Za-z0-9]*$")


class ProfileError(ValueError):
    """The profile is missing a key or violates an invariant."""


@dataclass(frozen=True)
class Evidence:
    source: str          # S1..S5
    kind: str            # env_var, stub_call, driver, proto_rpc, client_span, parent_child, curated
    ref: str             # artifact locator (relative path[:line] or channel description)
    detail: str = ""     # short human-readable detail

    def as_dict(self) -> dict[str, str]:
        return {"source": self.source, "kind": self.kind, "ref": self.ref, "detail": self.detail}


@dataclass(frozen=True)
class Candidate:
    type: str
    src: str             # KG node name
    dst: str             # KG node name
    method: str | None
    evidence: Evidence

    def key(self) -> tuple[str, str, str, str]:
        return (self.type, self.src, self.dst, self.method or "")


@dataclass
class KgEdge:
    type: str
    src: str
    dst: str
    method: str | None
    rule: str
    sources: list[str]
    confidence: str
    evidence: list[dict[str, str]]
    flags: list[str] = field(default_factory=list)
    pair_sources: list[str] = field(default_factory=list)  # CALLS only: sources that support the service pair

    def key(self) -> tuple[str, str, str, str]:
        return (self.type, self.src, self.dst, self.method or "")

    def as_dict(self) -> dict[str, Any]:
        d = {
            "type": self.type, "src": self.src, "dst": self.dst, "method": self.method,
            "rule": self.rule, "sources": self.sources, "confidence": self.confidence,
            "flags": self.flags, "evidence": self.evidence,
        }
        if self.type == "CALLS":
            d["pair_sources"] = self.pair_sources
        return d


@dataclass
class Profile:
    raw: dict[str, Any]
    path: Path

    # --- accessors -------------------------------------------------------
    @property
    def system(self) -> str:
        return self.raw["system"]

    @property
    def bolt_uri(self) -> str:
        return self.raw["memgraph"]["bolt_uri"]

    @property
    def services(self) -> list[dict[str, Any]]:
        return self.raw["services"]

    @property
    def datastores(self) -> list[dict[str, Any]]:
        return self.raw.get("datastores", [])

    def by_k8s(self) -> dict[str, dict[str, Any]]:
        out = {s["k8s"]: {**s, "_node": "service"} for s in self.services}
        out.update({d["k8s"]: {**d, "_node": "datastore"} for d in self.datastores})
        return out

    def by_trace_name(self) -> dict[str, str]:
        return {t: s["name"] for s in self.services for t in s.get("trace_names", [])}

    def by_proto_service(self) -> dict[str, str]:
        return {s["proto_service"]: s["name"] for s in self.services if s.get("proto_service")}

    @property
    def contract_kind(self) -> str:
        """`proto` (gRPC .proto files, default), `spring_mvc` (REST controller mappings) or
        `rest` (several REST route parsers, `contract.parsers`)."""
        return (self.raw.get("contract") or {}).get("kind", "proto")

    def by_contract_unit(self) -> dict[str, str]:
        """Contract unit -> KG node. A unit is a proto service (gRPC) or, for REST
        contracts, the workload itself (its k8s name), since every workload serves
        its own endpoints."""
        if self.contract_kind == "proto":
            return self.by_proto_service()
        return {s["k8s"]: s["name"] for s in self.services if s.get("src") is not None}

    def by_src_dir(self) -> dict[str, dict[str, Any]]:
        return {s["src"]: s for s in self.services if s.get("src")}

    def datastore_by_engine(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for d in self.datastores:
            out.setdefault(d["engine"], []).append(d["name"])
        return out

    def node_names(self) -> set[str]:
        return {s["name"] for s in self.services} | {d["name"] for d in self.datastores}

    def sha256(self) -> str:
        # Line endings normalized: git autocrlf must not change the hash.
        return hashlib.sha256(self.path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def bolt_port(uri: str) -> int:
    m = re.search(r":(\d+)\s*/?\s*$", uri)
    if not m:
        raise ProfileError(f"bolt_uri without explicit port: {uri!r}")
    return int(m.group(1))


def check_bolt_uri(uri: str) -> None:
    """Refuse the frozen v1 (7687) and OTel (7688) stacks, constitution and spec 007."""
    port = bolt_port(uri)
    if port in FORBIDDEN_PORTS:
        raise ProfileError(
            f"bolt port {port} belongs to a frozen stack (7687 v1, 7688 OTel); v2 stacks use 7689+")


def load_profile(path: str | Path) -> Profile:
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    validate_profile(raw)
    return Profile(raw=raw, path=path)


def validate_profile(raw: dict[str, Any]) -> None:
    """Fail fast on missing keys and on invariant violations."""
    for key in ("system", "kg_version", "memgraph", "source", "services"):
        if key not in raw:
            raise ProfileError(f"profile missing key {key!r}")
    if raw["kg_version"] != "v2":
        raise ProfileError("kg_version must be 'v2'")
    check_bolt_uri(raw["memgraph"]["bolt_uri"])
    for key in ("repo", "commit", "manifests_dir", "proto_files", "src_dir"):
        if key not in raw["source"]:
            raise ProfileError(f"source missing key {key!r}")
    if not re.fullmatch(r"[0-9a-f]{40}", str(raw["source"]["commit"])):
        raise ProfileError("source.commit must be a full 40-hex SHA")
    names, k8s = set(), set()
    for s in raw["services"] + raw.get("datastores", []):
        for key in ("name", "k8s"):
            if key not in s:
                raise ProfileError(f"entry missing {key!r}: {s}")
        if not _PASCAL.match(s["name"]):
            raise ProfileError(f"node name must be PascalCase (constitution section 4): {s['name']!r}")
        if s["name"] == "Service":
            raise ProfileError("a node named 'Service' would create a generic :Service label")
        if s["name"] in names or s["k8s"] in k8s:
            raise ProfileError(f"duplicate name or k8s name: {s['name']} / {s['k8s']}")
        names.add(s["name"])
        k8s.add(s["k8s"])
    for d in raw.get("datastores", []):
        if "engine" not in d:
            raise ProfileError(f"datastore missing engine: {d}")
    protos = [s["proto_service"] for s in raw["services"] if s.get("proto_service")]
    if len(protos) != len(set(protos)):
        raise ProfileError("a proto service is mapped to two workloads")
    kind = (raw.get("contract") or {}).get("kind", "proto")
    if kind not in ("proto", "spring_mvc", "rest"):
        raise ProfileError(f"unknown contract kind {kind!r}")
    if kind == "rest":
        parsers = (raw.get("contract") or {}).get("parsers") or []
        bad = [x for x in parsers if x not in REST_PARSERS]
        if not parsers or bad:
            raise ProfileError(f"contract kind 'rest' needs parsers among {REST_PARSERS}; got {parsers}")
    # Poly-repo systems (Sock Shop): one pinned repository per service, checked out
    # under source_root/<dir>; `source.repo/commit` is then the deployment repository.
    for r in raw["source"].get("service_repos") or []:
        for key in ("dir", "repo", "tag", "commit"):
            if key not in r:
                raise ProfileError(f"service_repos entry missing {key!r}: {r}")
        if not re.fullmatch(r"[0-9a-f]{40}", str(r["commit"])):
            raise ProfileError(f"service_repos commit must be a full 40-hex SHA: {r}")
    # `trace` describes the S4 grammar; a profile without S4 (RE2-TT, for now) omits it.
    if "trace" in raw:
        for key in ("client_op_regex", "server_op_regex", "noise_op_regex"):
            re.compile(raw["trace"][key])


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
