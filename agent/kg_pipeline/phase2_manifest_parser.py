"""
Phase 1 - Step 2: Kubernetes Manifest Parser
=============================================
Parses kubernetes-manifests/*.yaml using PyYAML to extract service
dependencies declared via environment variables (*_SERVICE_ADDR, REDIS_ADDR,
DB_HOST) and cross-validates them against the KNOWN_CALLS table from Step 1.

Two sources of truth about the same system:
  - Step 1: proto + source code  → what services CAN talk to each other
  - Step 2: k8s manifests        → what services ARE CONFIGURED to talk to each other

Discrepancies between both are surfaced as warnings.

Usage:
    python phase2_manifest_parser.py
    python phase2_manifest_parser.py --output json
    python phase2_manifest_parser.py --execute     # enrich Memgraph with k8s metadata
"""

import re
import json
import argparse
from pathlib import Path
from dataclasses import dataclass

import yaml  # pip install pyyaml

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT      = Path(__file__).parent.parent.parent
MANIFESTS_DIR  = REPO_ROOT / "infrastructure" / "k8s-cluster" / "kubernetes-manifests"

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
# Canonical name mapping
# k8s hostname  →  canonical service name (same as Phase 1 nodes)
# ---------------------------------------------------------------------------
HOST_TO_CANONICAL = {
    "frontend":               "Frontend",
    "checkoutservice":        "CheckoutService",
    "productcatalogservice":  "ProductCatalogService",
    "shippingservice":        "ShippingService",
    "cartservice":            "CartService",
    "currencyservice":        "CurrencyService",
    "paymentservice":         "PaymentService",
    "emailservice":           "EmailService",
    "recommendationservice":  "RecommendationService",
    "adservice":              "AdService",
    # Infrastructure (non-service) targets
    "redis-cart":             "Redis",
    "postgres-checkout":      "PostgreSQL",
}

# Deployment metadata.name → canonical caller name
DEPLOYMENT_TO_CANONICAL = {
    "frontend":               "Frontend",
    "checkoutservice":        "CheckoutService",
    "productcatalogservice":  "ProductCatalogService",
    "shippingservice":        "ShippingService",
    "cartservice":            "CartService",
    "currencyservice":        "CurrencyService",
    "paymentservice":         "PaymentService",
    "emailservice":           "EmailService",
    "recommendationservice":  "RecommendationService",
    "adservice":              "AdService",
    "loadgenerator":          "LoadGenerator",
}

# Env vars that reveal a dependency but are NOT *_SERVICE_ADDR
SPECIAL_ENV_VARS = {
    "REDIS_ADDR":  ("redis-cart",       "redis"),
    "DB_HOST":     ("postgres-checkout","postgres"),
}

# Env vars to skip (out of scope for this study)
SKIP_ENV_VARS = {"SHOPPING_ASSISTANT_SERVICE_ADDR"}

# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def parse_host_port(value: str) -> tuple[str, int]:
    """Split 'cartservice:7070' into ('cartservice', 7070)."""
    parts = value.split(":")
    host = parts[0].strip()
    port = int(parts[1]) if len(parts) > 1 else 0
    return host, port


def extract_deps_from_deployment(name: str, env_vars: list[dict]) -> list[K8sDependency]:
    """Given a deployment name and its env var list, return all K8sDependency."""
    caller = DEPLOYMENT_TO_CANONICAL.get(name)
    if not caller:
        return []

    deps = []
    for ev in env_vars:
        ev_name  = ev.get("name", "")
        ev_value = ev.get("value", "") or ""

        if ev_name in SKIP_ENV_VARS:
            continue

        # Pattern 1: *_SERVICE_ADDR  (value = "hostname:port")
        if ev_name.endswith("_SERVICE_ADDR") and ev_value:
            host, port = parse_host_port(ev_value)
            callee = HOST_TO_CANONICAL.get(host)
            if callee:
                deps.append(K8sDependency(
                    caller=caller, callee=callee,
                    env_var=ev_name, host=host, port=port,
                    dep_type="grpc"
                ))

        # Pattern 2: special env vars (REDIS_ADDR, DB_HOST)
        elif ev_name in SPECIAL_ENV_VARS and ev_value:
            default_host, dep_type = SPECIAL_ENV_VARS[ev_name]
            # Use the actual value if it contains a host, else use the default
            host = ev_value.split(":")[0] if ev_value else default_host
            port_str = ev_value.split(":")[1] if ":" in ev_value else "0"
            port = int(port_str) if port_str.isdigit() else 0
            callee = HOST_TO_CANONICAL.get(host, host)
            deps.append(K8sDependency(
                caller=caller, callee=callee,
                env_var=ev_name, host=host, port=port,
                dep_type=dep_type
            ))

    return deps


def parse_manifests(manifests_dir: Path) -> list[K8sDependency]:
    """
    Iterate all YAML files, find Deployment documents, extract dependencies.
    Handles multi-document YAML files (separated by ---).
    """
    all_deps = []

    for yaml_file in sorted(manifests_dir.glob("*.yaml")):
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
                deps = extract_deps_from_deployment(deployment_name, env_vars)
                all_deps.extend(deps)

    return all_deps

# ---------------------------------------------------------------------------
# Cross-validation against Phase 1 KNOWN_CALLS
# ---------------------------------------------------------------------------

# Imported from phase1 for cross-check (inline to avoid circular import)
PHASE1_KNOWN_CALLS: list[tuple[str, str]] = [
    ("Frontend",        "CurrencyService"),
    ("Frontend",        "ProductCatalogService"),
    ("Frontend",        "CartService"),
    ("Frontend",        "ShippingService"),
    ("Frontend",        "RecommendationService"),
    ("Frontend",        "AdService"),
    ("Frontend",        "CheckoutService"),
    ("CheckoutService", "CartService"),
    ("CheckoutService", "ProductCatalogService"),
    ("CheckoutService", "CurrencyService"),
    ("CheckoutService", "ShippingService"),
    ("CheckoutService", "PaymentService"),
    ("CheckoutService", "EmailService"),
    ("RecommendationService", "ProductCatalogService"),
]


def cross_validate(k8s_deps: list[K8sDependency]) -> dict:
    """
    Compare k8s-declared gRPC dependencies against Phase 1 KNOWN_CALLS.
    Returns a dict with three sets: confirmed, only_in_k8s, only_in_phase1.
    """
    k8s_grpc_pairs  = {(d.caller, d.callee) for d in k8s_deps if d.dep_type == "grpc"}
    phase1_pairs    = set(PHASE1_KNOWN_CALLS)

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
# and creates USES_DB edges for Redis and PostgreSQL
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

    # Create USES_DB edges for Redis and PostgreSQL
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

def execute_on_memgraph(cypher: str):
    try:
        from neo4j import GraphDatabase
    except ImportError:
        print("ERROR: pip install neo4j")
        return

    driver = GraphDatabase.driver("bolt://localhost:7687", auth=("", ""))
    with driver.session() as session:
        for statement in cypher.split(";"):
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
    args = parser.parse_args()

    print(f"Scanning manifests in: {MANIFESTS_DIR}\n")
    deps = parse_manifests(MANIFESTS_DIR)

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
    validation = cross_validate(deps)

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
    out_file = Path(__file__).parent.parent.parent / "knowledge_graph" / "phase2_k8s_enrichment.cypher"
    out_file.write_text(cypher, encoding="utf-8")
    print(f"\nCypher saved to: {out_file}")

    if args.execute:
        print("\nExecuting against Memgraph...")
        execute_on_memgraph(cypher)


if __name__ == "__main__":
    main()
