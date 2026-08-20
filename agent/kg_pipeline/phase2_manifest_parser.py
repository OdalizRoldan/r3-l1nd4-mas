"""
Phase 1 - Step 2: Kubernetes Manifest Parser
=============================================
Parses the system's kubernetes manifests using PyYAML to extract service
dependencies declared via environment variables and cross-validates them
against the curated ground-truth calls of the system profile.

Generic parser: ALL system-specific knowledge (paths, host/deployment maps,
env var conventions, ground truth) comes from the system profile
(config/system_profile.yaml — spec 003). The cross-check table that used to be
duplicated here (PHASE1_KNOWN_CALLS) is now derived from the same
ground_truth.calls the fase 1 emits — single source of truth.

Two sources of truth about the same system:
  - Step 1: proto + source code  → what services CAN talk to each other
  - Step 2: k8s manifests        → what services ARE CONFIGURED to talk to each other

Discrepancies between both are surfaced as warnings.

Usage:
    python phase2_manifest_parser.py
    python phase2_manifest_parser.py --output json
    python phase2_manifest_parser.py --execute     # enrich Memgraph with k8s metadata
    python phase2_manifest_parser.py --profile <ruta>
"""

import json
import argparse
from dataclasses import dataclass

import yaml  # pip install pyyaml

try:
    from .system_profile import SystemProfile, load_profile, dsn_host
except ImportError:  # ejecucion standalone (sys.path[0] = kg_pipeline/)
    from system_profile import SystemProfile, load_profile, dsn_host

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------
@dataclass
class K8sDependency:
    caller: str       # service that declares the env var  (canonical name)
    callee: str       # service being pointed at           (canonical name)
    env_var: str      # name of the env var, e.g. CART_SERVICE_ADDR
    host: str         # k8s hostname,        e.g. cartservice
    port: int         # port,                e.g. 7070
    dep_type: str     # "grpc" | "redis" | "postgres"

# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def parse_host_port(value: str) -> tuple[str, int]:
    """Split 'cartservice:7070' into ('cartservice', 7070).

    Admite tambien la forma URL 'http://email:8080', que aparece cuando la
    dependencia se invoca por HTTP en vez de gRPC. Antes reventaba con
    ValueError al intentar int('//email') (spec 005 H13).
    """
    value = value.strip()
    if "://" in value:                      # descarta el esquema
        value = value.split("://", 1)[1]
    value = value.split("/", 1)[0]          # descarta la ruta, si la hay
    parts = value.split(":")
    host = parts[0].strip()
    port = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    return host, port


def extract_deps_from_deployment(prof: SystemProfile, name: str,
                                 env_vars: list[dict]) -> list[K8sDependency]:
    """Given a deployment name and its env var list, return all K8sDependency."""
    caller = prof.canonical_from_deployment(name)
    if not caller:
        return []

    deps = []
    for ev in env_vars:
        ev_name  = ev.get("name", "")
        ev_value = ev.get("value", "") or ""

        if ev_name in prof.skip_env_vars:
            continue

        # Pattern 1: env vars especiales (p. ej. VALKEY_ADDR, DB_CONNECTION_STRING).
        # Va PRIMERO a proposito: es la regla mas especifica. Cuando el sufijo
        # generico es corto (`_ADDR`), una especial puede terminar en el y la
        # rama generica se la comeria, ignorando su dep_type declarado y
        # clasificando una base de datos como llamada gRPC (spec 005 H18).
        if ev_name in prof.special_env_vars and ev_value:
            spec = prof.special_env_vars[ev_name]
            if spec.parse == "dsn":
                # Connection string: the host is not at position 0 of the value.
                host = dsn_host(ev_value) or spec.default_host
                port = 0
            else:
                # Use the actual value if it contains a host, else use the default
                host, port = parse_host_port(ev_value)
                host = host or spec.default_host
            callee = prof.canonical_from_host(host) or host
            deps.append(K8sDependency(
                caller=caller, callee=callee,
                env_var=ev_name, host=host, port=port,
                dep_type=spec.dep_type
            ))

        # Pattern 2: sufijo convencional que revela dependencia ("hostname:port")
        elif ev_name.endswith(prof.dep_env_var_suffix) and ev_value:
            host, port = parse_host_port(ev_value)
            callee = prof.canonical_from_host(host)
            if callee:
                deps.append(K8sDependency(
                    caller=caller, callee=callee,
                    env_var=ev_name, host=host, port=port,
                    dep_type="grpc"
                ))

    return deps


def parse_manifests(prof: SystemProfile) -> list[K8sDependency]:
    """
    Iterate all YAML files, find Deployment documents, extract dependencies.
    Handles multi-document YAML files (separated by ---).
    """
    all_deps = []

    for yaml_file in sorted(prof.manifests_dir.glob("*.yaml")):
        if yaml_file.name == "kustomization.yaml":
            continue

        raw = yaml_file.read_text(encoding="utf-8")
        # yaml.safe_load_all handles multi-document files
        for doc in yaml.safe_load_all(raw):
            if not isinstance(doc, dict):
                continue
            if doc.get("kind") != "Deployment":
                continue

            deployment_name = doc.get("metadata", {}).get("name", "")

            # Navigate: spec.template.spec.containers[0].env
            containers = (
                doc.get("spec", {})
                   .get("template", {})
                   .get("spec", {})
                   .get("containers", [])
            )
            for container in containers:
                env_vars = container.get("env", []) or []
                deps = extract_deps_from_deployment(prof, deployment_name, env_vars)
                all_deps.extend(deps)

    return all_deps

# ---------------------------------------------------------------------------
# Cross-validation against the curated ground truth (profile)
# ---------------------------------------------------------------------------

def cross_validate(prof: SystemProfile, k8s_deps: list[K8sDependency]) -> dict:
    """
    Compare k8s-declared gRPC dependencies against ground_truth.calls.
    Returns a dict with three sets: confirmed, only_in_k8s, only_in_phase1.
    """
    k8s_grpc_pairs  = {(d.caller, d.callee) for d in k8s_deps if d.dep_type == "grpc"}
    phase1_pairs    = {(c.caller, c.callee) for c in prof.calls}

    confirmed     = k8s_grpc_pairs & phase1_pairs
    only_in_k8s   = k8s_grpc_pairs - phase1_pairs
    only_in_phase1 = phase1_pairs - k8s_grpc_pairs

    return {
        "confirmed":      sorted(confirmed),
        "only_in_k8s":    sorted(only_in_k8s),
        "only_in_phase1": sorted(only_in_phase1),
    }

# ---------------------------------------------------------------------------
# Cypher enrichment
# Adds k8s metadata (env_var, port, dep_type) to existing CALLS edges
# and creates USES_DB edges for the persistence engines
# ---------------------------------------------------------------------------

def generate_enrichment_cypher(deps: list[K8sDependency]) -> str:
    lines = []
    lines.append("// ============================================================")
    lines.append("// Phase 1 Step 2 — K8s manifest enrichment")
    lines.append("// Adds port, env_var, and DB relationships to the graph")
    lines.append("// ============================================================")
    lines.append("")

    # Enrich existing CALLS edges with k8s port and env_var
    lines.append("// --- Enrich CALLS edges with k8s metadata ---")
    for dep in deps:
        if dep.dep_type == "grpc":
            lines.append(
                f'MATCH (a {{name: "{dep.caller}"}})-[r:CALLS]->(b {{name: "{dep.callee}"}}) '
                f'SET r.k8s_env_var = "{dep.env_var}", r.k8s_port = {dep.port};'
            )

    lines.append("")

    # Create USES_DB edges for the persistence engines
    lines.append("// --- USES_DB edges (Redis, PostgreSQL) ---")
    for dep in deps:
        if dep.dep_type in ("redis", "postgres"):
            lines.append(
                f'MATCH (s {{name: "{dep.caller}"}}), (db:Database {{engine: "{dep.callee}"}}) '
                f'MERGE (s)-[:USES_DB {{env_var: "{dep.env_var}", port: {dep.port}}}]->(db);'
            )

    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Execute against Memgraph
# ---------------------------------------------------------------------------

def split_cypher_statements(cypher: str) -> list[str]:
    """Parte un script Cypher en sentencias respetando los literales de cadena.

    Un `split(";")` ingenuo corta tambien los `;` que viven DENTRO de una cadena
    entrecomillada — p. ej. una nota curada del perfil — y produce dos fragmentos
    invalidos (spec 005 H15).
    """
    stmts, buf, in_str, esc = [], [], False, False
    for ch in cypher:
        if esc:
            buf.append(ch); esc = False; continue
        if ch == "\\":
            buf.append(ch); esc = True; continue
        if ch == '"':
            in_str = not in_str; buf.append(ch); continue
        if ch == ";" and not in_str:
            stmts.append("".join(buf)); buf = []; continue
        buf.append(ch)
    if "".join(buf).strip():
        stmts.append("".join(buf))
    return stmts


def execute_on_memgraph(cypher: str, bolt_uri: str):
    try:
        from neo4j import GraphDatabase
    except ImportError:
        print("ERROR: pip install neo4j")
        return

    driver = GraphDatabase.driver(bolt_uri, auth=("", ""))
    with driver.session() as session:
        for statement in split_cypher_statements(cypher):
            clean_lines = [l for l in statement.split("\n")
                           if not l.strip().startswith("//")]
            stmt = "\n".join(clean_lines).strip()
            if stmt:
                session.run(stmt)
                print(f"  OK: {stmt[:80]}...")
    driver.close()
    print("\nGraph enriched in Memgraph.")

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Phase 1 Step 2 — K8s Manifest Parser")
    parser.add_argument("--output",  choices=["table", "json"], default="table")
    parser.add_argument("--execute", action="store_true",
                        help="Enrich Memgraph with k8s metadata")
    parser.add_argument("--profile", default=None,
                        help="System profile YAML (default: config/system_profile.yaml)")
    args = parser.parse_args()

    prof = load_profile(args.profile)

    print(f"Scanning manifests in: {prof.manifests_dir}\n")
    deps = parse_manifests(prof)

    # ── Output ──────────────────────────────────────────────────────────────
    if args.output == "json":
        print(json.dumps(
            [{"caller": d.caller, "callee": d.callee, "env_var": d.env_var,
              "host": d.host, "port": d.port, "type": d.dep_type}
             for d in deps],
            indent=2
        ))
    else:
        # gRPC dependencies
        grpc_deps = [d for d in deps if d.dep_type == "grpc"]
        print(f"{'CALLER':<25} {'CALLEE':<25} {'ENV VAR':<35} {'PORT'}")
        print("-" * 95)
        for d in sorted(grpc_deps, key=lambda x: (x.caller, x.callee)):
            print(f"{d.caller:<25} {d.callee:<25} {d.env_var:<35} {d.port}")

        # DB dependencies
        db_deps = [d for d in deps if d.dep_type != "grpc"]
        if db_deps:
            print(f"\n{'CALLER':<25} {'DB':<15} {'ENV VAR':<20} {'HOST':<20} PORT")
            print("-" * 85)
            for d in sorted(db_deps, key=lambda x: x.caller):
                print(f"{d.caller:<25} {d.dep_type.upper():<15} {d.env_var:<20} {d.host:<20} {d.port}")

    # ── Cross-validation ────────────────────────────────────────────────────
    validation = cross_validate(prof, deps)

    print(f"\n{'='*60}")
    print("CROSS-VALIDATION: K8s manifests vs Phase 1 (proto + source)")
    print(f"{'='*60}")

    print(f"\n[OK] CONFIRMED ({len(validation['confirmed'])} pairs match both sources):")
    for caller, callee in validation["confirmed"]:
        print(f"    {caller} -> {callee}")

    if validation["only_in_k8s"]:
        print(f"\n[!] ONLY IN K8S manifests ({len(validation['only_in_k8s'])} -- not in proto/source):")
        for caller, callee in validation["only_in_k8s"]:
            print(f"    {caller} -> {callee}  <- investigate")

    if validation["only_in_phase1"]:
        print(f"\n[!] ONLY IN PHASE 1 ({len(validation['only_in_phase1'])} -- not declared in manifests):")
        for caller, callee in validation["only_in_phase1"]:
            print(f"    {caller} -> {callee}  <- investigate")

    print(f"\nSummary: {len(deps)} total dependencies "
          f"({len([d for d in deps if d.dep_type == 'grpc'])} gRPC, "
          f"{len([d for d in deps if d.dep_type != 'grpc'])} DB)")

    # ── Cypher ──────────────────────────────────────────────────────────────
    cypher = generate_enrichment_cypher(deps)
    out_file = prof.cypher_dir / "phase2_k8s_enrichment.cypher"
    out_file.write_text(cypher, encoding="utf-8")
    print(f"\nCypher saved to: {out_file}")

    if args.execute:
        print("\nExecuting against Memgraph...")
        execute_on_memgraph(cypher, prof.bolt_uri)


if __name__ == "__main__":
    main()
