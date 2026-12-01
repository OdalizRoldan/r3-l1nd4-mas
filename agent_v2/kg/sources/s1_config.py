"""S1 config source: Kubernetes manifests and chart values (spec 007 plan section 3).

Produces:
- service-level `DEPENDS_ON` candidates: an env var of workload A whose value
  is `host[:port]` or a URL whose host is a k8s Service selecting workload B;
- `USES_DB` candidates: same, when B is a declared datastore;
- `OWNS_DB` candidates: a chart values block scoped to one service declares an
  in-cluster datastore and switches it on (profile `helm_owner_blocks`);
- the list of deployed workloads (for the deployment-conformance check).

Reuses the idea of the v1/005 env-var parsers (DSN, URL, specific before
generic) without importing v1 code.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from agent_v2.kg.model import Candidate, Evidence, Profile


def _host_of(value: str) -> str | None:
    """Host of a URL or a `host:port` address; None for anything else.

    Bare words ("8080", "true", "frontend") are not addresses: a configured
    target must carry a scheme or a port, as in the 003/005 parsers.
    """
    value = value.strip()
    if "://" in value:
        return urlparse(value).hostname or None
    head = value.split("/", 1)[0]
    if ":" not in head:
        return None
    host, port = head.rsplit(":", 1)
    return host if host and port.isdigit() else None


def _short_host(host: str) -> str:
    # svc.namespace.svc.cluster.local -> svc
    return host.split(".", 1)[0]


def load_manifests(manifests_dir: Path) -> list[tuple[Path, dict[str, Any]]]:
    docs = []
    for f in sorted(manifests_dir.glob("*.y*ml")):
        if f.name.startswith("kustomization"):
            continue
        for d in yaml.safe_load_all(f.read_text(encoding="utf-8")):
            if isinstance(d, dict) and d.get("kind"):
                docs.append((f, d))
    return docs


def extract(source_root: Path, profile: Profile) -> dict[str, Any]:
    src = profile.raw["source"]
    mdir = source_root / src["manifests_dir"]
    docs = load_manifests(mdir)
    reg = profile.by_k8s()

    # k8s Service name -> selected workload (app label)
    svc_to_workload: dict[str, str] = {}
    workloads: dict[str, Path] = {}
    for f, d in docs:
        if d["kind"] == "Service":
            sel = (d.get("spec") or {}).get("selector") or {}
            app = sel.get("app")
            if app:
                svc_to_workload[d["metadata"]["name"]] = app
        elif d["kind"] in ("Deployment", "StatefulSet", "DaemonSet"):
            workloads[d["metadata"]["name"]] = f

    candidates: list[Candidate] = []
    unresolved: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for f, d in docs:
        if d["kind"] not in ("Deployment", "StatefulSet", "DaemonSet"):
            continue
        wname = d["metadata"]["name"]
        if wname not in reg or reg[wname]["_node"] != "service":
            continue
        caller = reg[wname]["name"]
        pod = d["spec"]["template"]["spec"]
        for c in (pod.get("initContainers") or []) + (pod.get("containers") or []):
            for env in c.get("env") or []:
                val = env.get("value")
                if not isinstance(val, str):
                    continue
                host = _host_of(val)
                if not host:
                    continue
                target_wl = svc_to_workload.get(_short_host(host))
                if target_wl is None:
                    if ":" in val or "://" in val:
                        unresolved.append({"workload": wname, "env": env["name"], "value": val})
                    continue
                if target_wl == wname or target_wl not in reg:
                    continue
                tgt = reg[target_wl]
                etype = "USES_DB" if tgt["_node"] == "datastore" else "DEPENDS_ON"
                k = (etype, caller, tgt["name"])
                if k in seen:
                    continue
                seen.add(k)
                rel = f.relative_to(source_root).as_posix()
                candidates.append(Candidate(etype, caller, tgt["name"], None, Evidence(
                    "S1", "env_var", f"{rel}#{wname}/{c['name']}/env/{env['name']}", f"{env['name']}={val}")))

    # Chart values: service-scoped datastore block (R-OWNS evidence).
    values_path = source_root / src["helm_values"] if src.get("helm_values") else None
    if values_path and values_path.exists():
        values = yaml.safe_load(values_path.read_text(encoding="utf-8")) or {}
        for blk in profile.raw.get("helm_owner_blocks", []):
            node = values.get(blk["key"])
            if not isinstance(node, dict):
                continue
            name, create = node, node
            for k in blk["name_path"]:
                name = name.get(k, {}) if isinstance(name, dict) else None
            for k in blk["create_path"]:
                create = create.get(k) if isinstance(create, dict) else None
            if create is True and isinstance(name, str) and name in reg and reg[name]["_node"] == "datastore":
                owner = reg[blk["service"]]["name"]
                rel = values_path.relative_to(source_root).as_posix()
                candidates.append(Candidate("OWNS_DB", owner, reg[name]["name"], None, Evidence(
                    "S1", "chart_owner", f"{rel}#{blk['key']}." + ".".join(blk["name_path"]),
                    f"{blk['key']} declares in-cluster {name} (create=true)")))

    return {
        "candidates": candidates,
        "workloads": sorted(workloads),
        "unresolved_env": unresolved,
        "files": sorted({f.relative_to(source_root).as_posix() for f, _ in docs}),
    }
