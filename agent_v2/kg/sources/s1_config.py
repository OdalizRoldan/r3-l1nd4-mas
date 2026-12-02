"""S1 config source: Kubernetes manifests and chart values (spec 007 plan section 3).

Produces:
- service-level `DEPENDS_ON` candidates: an env var of workload A whose value
  is `host[:port]` or a URL whose host is a k8s Service selecting workload B;
- `USES_DB` candidates: same, when B is a declared datastore;
- `OWNS_DB` candidates: a chart values block scoped to one service declares an
  in-cluster datastore and switches it on (profile `helm_owner_blocks`);
- the list of deployed workloads (for the deployment-conformance check).

Service configuration files shipped with a workload (profile `config_files`,
spec 008 RCE-030; Train Ticket keeps its datastore hosts in Spring
`application.yml` and its gateway routes in an nginx config, not in the
manifests):
- `spring_yaml`: every scalar whose key is in `host_keys` and whose value is a
  bare k8s name, or any scalar that is a `host:port`/URL address, naming a
  deployed workload -> `USES_DB` / `DEPENDS_ON` from the owning workload.
  YAML comments are not data, so commented-out hosts produce nothing.
- `nginx`: every `proxy_pass` URL inside a `location` block -> `DEPENDS_ON`
  from the gateway workload (service level: a location prefix is not a method).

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

    cfg = extract_config_files(source_root, profile)
    candidates += cfg["candidates"]
    return {
        "candidates": candidates,
        "workloads": sorted(workloads),
        "unresolved_env": unresolved + cfg["unresolved"],
        "files": sorted({f.relative_to(source_root).as_posix() for f, _ in docs} | set(cfg["files"])),
    }


# --- service configuration files ------------------------------------------------
def _yaml_leaves(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _yaml_leaves(v, path + (str(k),))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _yaml_leaves(v, path + (str(i),))
    elif isinstance(node, str):
        yield path, node


def _yaml_line(text: str, key: str, value: str) -> int | None:
    for i, line in enumerate(text.splitlines(), 1):
        s = line.split("#", 1)[0]
        if s.strip().startswith(f"{key}:") and value in s:
            return i
    return None


def _nginx_proxies(text: str) -> list[tuple[int, str, str]]:
    """(line, location, proxy_pass URL) of an nginx config, by tokens (comments dropped)."""
    out, stack, pending = [], [], []
    for ln, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0]
        for tok in line.replace("{", " { ").replace("}", " } ").replace(";", " ; ").split():
            if tok == "{":
                stack.append(pending)
                pending = []
            elif tok == "}":
                if stack:
                    stack.pop()
                pending = []
            elif tok == ";":
                if len(pending) >= 2 and pending[0] == "proxy_pass":
                    loc = next((" ".join(b[1:]) for b in reversed(stack) if b and b[0] == "location"), "")
                    out.append((ln, loc, pending[1]))
                pending = []
            else:
                pending.append(tok)
    return out


def extract_config_files(source_root: Path, profile: Profile) -> dict[str, Any]:
    reg = profile.by_k8s()
    candidates: list[Candidate] = []
    unresolved: list[dict[str, str]] = []
    files: list[str] = []
    seen: set[tuple[str, str, str]] = set()

    def add(etype, caller, tgt, ref, detail, kind):
        if (etype, caller, tgt) in seen:
            return
        seen.add((etype, caller, tgt))
        candidates.append(Candidate(etype, caller, tgt, None, Evidence("S1", kind, ref, detail)))

    for spec in profile.raw.get("config_files", []):
        for f in sorted(source_root.glob(spec["glob"])):
            rel = f.relative_to(source_root).as_posix()
            owner_k8s = spec.get("service") or f.relative_to(source_root).parts[int(spec.get("service_dir_part", 0))]
            if owner_k8s not in reg or reg[owner_k8s]["_node"] != "service":
                continue
            owner = reg[owner_k8s]["name"]
            text = f.read_text(encoding="utf-8")
            files.append(rel)
            if spec["kind"] == "spring_yaml":
                host_keys = set(spec.get("host_keys", ["host"]))
                for doc in yaml.safe_load_all(text):
                    for path, val in _yaml_leaves(doc):
                        host = val.strip() if path and path[-1] in host_keys else _host_of(val)
                        if not host:
                            continue
                        tgt = reg.get(_short_host(host))
                        if tgt is None:
                            if path and path[-1] in host_keys or ":" in val:
                                unresolved.append({"workload": owner_k8s, "env": ".".join(path), "value": val,
                                                   "file": rel})
                            continue
                        if tgt["name"] == owner:
                            continue
                        line = _yaml_line(text, path[-1], val.strip())
                        etype = "USES_DB" if tgt["_node"] == "datastore" else "DEPENDS_ON"
                        add(etype, owner, tgt["name"], f"{rel}:{line}" if line else rel,
                            f"{'.'.join(path)}={val.strip()}", "config_file")
            elif spec["kind"] == "nginx":
                for line, loc, url in _nginx_proxies(text):
                    host = _host_of(url)
                    tgt = reg.get(_short_host(host)) if host else None
                    if tgt is None:
                        unresolved.append({"workload": owner_k8s, "env": f"location {loc}", "value": url, "file": rel})
                        continue
                    if tgt["name"] == owner:
                        continue
                    etype = "USES_DB" if tgt["_node"] == "datastore" else "DEPENDS_ON"
                    add(etype, owner, tgt["name"], f"{rel}:{line}", f"location {loc} proxy_pass {url}", "proxy_pass")
            else:
                raise ValueError(f"unknown config file kind {spec['kind']!r}")
    return {"candidates": candidates, "unresolved": unresolved, "files": files}
