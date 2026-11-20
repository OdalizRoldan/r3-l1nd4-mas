"""
Phase 1 - Step 1: Proto Parser & Knowledge Graph Builder
=========================================================
Parses the system's proto IDL and scans source code to extract:
  - Service definitions and their RPC methods
  - CALLS relationships (which service calls which, and via which method)

Generic parser: ALL system-specific knowledge (paths, client regexes, service
registry, curated ground-truth calls) comes from the system profile
(config/system_profile.yaml — spec 003). Porting to another system = writing
another profile, zero code changes.

Outputs Cypher queries ready to be executed in Memgraph or Neo4j.

Usage:
    python phase1_proto_parser.py
    python phase1_proto_parser.py --output cypher    # print Cypher queries
    python phase1_proto_parser.py --output json      # print JSON graph
    python phase1_proto_parser.py --execute          # connect and populate Memgraph
    python phase1_proto_parser.py --profile <ruta>   # perfil alternativo
"""

import re
import sys
import json
import argparse
from pathlib import Path
from dataclasses import dataclass, field

try:
    from .system_profile import SystemProfile, load_profile
except ImportError:  # ejecucion standalone (sys.path[0] = kg_pipeline/)
    from system_profile import SystemProfile, load_profile

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------
@dataclass
class RpcMethod:
    name: str
    request_type: str
    response_type: str

@dataclass
class Service:
    name: str
    methods: list[RpcMethod] = field(default_factory=list)

@dataclass
class CallEdge:
    caller: str        # service name
    callee: str        # service name
    method: str        # RPC method invoked
    source_file: str   # file where the call was found

# ---------------------------------------------------------------------------
# Step 1: Parse the proto IDL (proto3 grammar — system-agnostic)
# ---------------------------------------------------------------------------
SERVICE_HEADER_RE = re.compile(r'service\s+(\w+)\s*\{')
RPC_RE            = re.compile(r'rpc\s+(\w+)\s*\((\w+)\)\s*returns\s*\((\w+)\)')


def _service_blocks(text: str):
    """Yield (name, body) per service, scanning to the BALANCED closing brace.
    El regex de bloque anterior ([^}]+) cortaba en la primera '}': los rpc
    declarados con '{}' inline dejaban fuera todos los metodos menos el primero
    (BEN-000/D4 de spec 004 — el KG v1 quedo con 9 de 15 RpcMethod)."""
    for m in SERVICE_HEADER_RE.finditer(text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        yield m.group(1), text[m.end():i - 1]


def parse_proto(proto_path: Path) -> list[Service]:
    text = proto_path.read_text(encoding="utf-8")
    services = []
    for svc_name, svc_body in _service_blocks(text):
        methods = [
            RpcMethod(m.group(1), m.group(2), m.group(3))
            for m in RPC_RE.finditer(svc_body)
        ]
        services.append(Service(name=svc_name, methods=methods))
    return services

# ---------------------------------------------------------------------------
# Step 2: Scan source code for CALLS relationships
# The regex that reveals a gRPC client per language lives in the profile
# (conventions.client_patterns); this table only maps language -> file glob.
# ---------------------------------------------------------------------------
LANG_GLOBS = {
    "go":     "*.go",
    "python": "*.py",
    "csharp": "*.cs",
    "java":   "*.java",
    "node":   "*.js",
}

def normalize_client_name(raw: str, suffixes: list[str]) -> str:
    """'CartServiceClient' / 'CartServiceStub' -> 'CartService'."""
    for suffix in suffixes:
        raw = raw.replace(suffix, "")
    return raw

def scan_calls(prof: SystemProfile, known_services: set[str]) -> list[CallEdge]:
    edges = []
    for lang, pattern in prof.client_patterns.items():
        # El perfil puede declarar globs para lenguajes fuera de la tabla
        # (conventions.client_globs). Antes un lenguaje desconocido se saltaba
        # en silencio y el grafo salia incompleto sin aviso (spec 005 H8).
        glob = prof.client_globs.get(lang) or LANG_GLOBS.get(lang)
        if not glob:
            print(f"  AVISO: 'client_patterns.{lang}' no tiene glob asociado; "
                  f"declaralo en 'conventions.client_globs'. Se omite.",
                  file=sys.stderr)
            continue
        for fpath in prof.src_dir.rglob(glob):
            caller = prof.canonical_from_src(str(fpath))
            if not caller:
                continue
            text = fpath.read_text(encoding="utf-8", errors="ignore")
            for match in pattern.finditer(text):
                raw = normalize_client_name(match.group(1), prof.client_suffixes)
                if raw not in known_services:
                    continue
                callee = prof.canonical_from_proto(raw) or raw
                if callee != caller:
                    # Avoid duplicate edges from the same (caller, callee) pair
                    existing = {(e.caller, e.callee) for e in edges}
                    if (caller, callee) not in existing:
                        edges.append(CallEdge(
                            caller=caller,
                            callee=callee,
                            method="gRPC",
                            source_file=str(fpath.relative_to(prof.src_dir))
                        ))
    return edges

# ---------------------------------------------------------------------------
# Step 3: curated CALLS ground truth -> profile ground_truth.calls
# (antes la tabla KNOWN_CALLS vivia hardcodeada aqui)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Step 4: Generate Cypher
# ---------------------------------------------------------------------------

def generate_cypher(services: list[Service], prof: SystemProfile) -> str:
    lines = []
    lines.append("// ============================================================")
    lines.append(f"// Knowledge Graph Base - {prof.name}")
    lines.append("// Generated by phase1_proto_parser.py")
    lines.append("// ============================================================")
    lines.append("")

    # --- Clear existing graph ---
    lines.append("// Clear existing graph")
    lines.append("MATCH (n) DETACH DELETE n;")
    lines.append("")

    # --- Create service nodes ---
    # Profile registry order (deterministic) + any proto service not registered
    lines.append("// --- Microservice nodes ---")
    proto_canonicals = [prof.canonical_from_proto(s.name) or s.name for s in services]
    all_service_names = list(prof.services) + [
        name for name in proto_canonicals if name not in prof.services
    ]
    for svc_name in all_service_names:
        entry = prof.services.get(svc_name)
        lang = entry.language if entry else "unknown"
        port = entry.port if entry else 0
        db   = (entry.db if entry else None) or ""
        lines.append(
            f'CREATE (:{svc_name} {{name: "{svc_name}", language: "{lang}", '
            f'port: {port}, db: "{db}"}});'
        )
    lines.append("")

    # --- Create RPC method nodes and attach to services ---
    lines.append("// --- RPC Method nodes ---")
    for svc in services:
        canonical = prof.canonical_from_proto(svc.name) or svc.name
        for method in svc.methods:
            lines.append(
                f'MATCH (s {{name: "{canonical}"}}) '
                f'CREATE (m:RpcMethod {{name: "{method.name}", '
                f'request: "{method.request_type}", response: "{method.response_type}"}}) '
                f'CREATE (s)-[:EXPOSES]->(m);'
            )
    lines.append("")

    # --- Create CALLS edges ---
    lines.append("// --- CALLS relationships (caller -> callee) ---")
    for call in prof.calls:
        for method in call.methods:
            lines.append(
                f'MATCH (a {{name: "{call.caller}"}}), (b {{name: "{call.callee}"}}) '
                f'CREATE (a)-[:CALLS {{method: "{method}", '
                f'protocol: "{call.protocol}"}}]->(b);'
            )
    lines.append("")

    # --- Create DB persistence nodes ---
    lines.append("// --- Database persistence nodes ---")
    for svc_name, entry in prof.services.items():
        if entry.db:
            lines.append(
                f'MATCH (s {{name: "{svc_name}"}}) '
                f'CREATE (db:Database {{name: "{svc_name}_db", engine: "{entry.db}"}}) '
                f'CREATE (s)-[:OWNS_DB]->(db);'
            )

    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Step 5: Optionally execute against Memgraph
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
        print("ERROR: Install neo4j driver first:  pip install neo4j")
        return

    driver = GraphDatabase.driver(bolt_uri, auth=("", ""))
    with driver.session() as session:
        for statement in split_cypher_statements(cypher):
            # Strip comment lines before checking — section headers like
            # "// --- Nodes ---\nCREATE ..." caused the CREATE to be skipped
            clean_lines = [l for l in statement.split("\n")
                           if not l.strip().startswith("//")]
            stmt = "\n".join(clean_lines).strip()
            if stmt:
                session.run(stmt)
                print(f"  OK: {stmt[:80]}...")
    driver.close()
    print("\nKnowledge graph populated in Memgraph.")

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Phase 1 - Proto Parser")
    parser.add_argument("--output",  choices=["cypher", "json"], default="cypher")
    parser.add_argument("--execute", action="store_true",
                        help="Execute Cypher against local Memgraph instance")
    parser.add_argument("--profile", default=None,
                        help="System profile YAML (default: config/system_profile.yaml)")
    args = parser.parse_args()

    prof = load_profile(args.profile)

    # Parse proto
    print(f"Parsing {prof.proto_file}...")
    services = parse_proto(prof.proto_file)
    print(f"  Found {len(services)} services: {[s.name for s in services]}")

    # Scan source for calls (auto-detection, cross-checked with ground truth)
    known_names = {s.name for s in services} | set(prof._by_proto)
    print(f"\nScanning source files in {prof.src_dir}...")
    detected_edges = scan_calls(prof, known_names)
    print(f"  Detected {len(detected_edges)} unique caller->callee pairs")
    for e in detected_edges:
        print(f"    {e.caller} -> {e.callee}  ({e.source_file})")

    if args.output == "json":
        def meta(svc_name: str):
            canonical = prof.canonical_from_proto(svc_name) or svc_name
            return canonical, prof.services.get(canonical)
        out_services = []
        for s in services:
            canonical, entry = meta(s.name)
            out_services.append({
                "name": canonical,
                "language": entry.language if entry else None,
                "port": entry.port if entry else None,
                "db": entry.db if entry else None,
                "methods": [{"name": m.name, "request": m.request_type, "response": m.response_type}
                            for m in s.methods]
            })
        output = {
            "services": out_services,
            "calls": [
                {"caller": c.caller, "callee": c.callee, "methods": c.methods}
                for c in prof.calls
            ]
        }
        print("\n" + json.dumps(output, indent=2))

    else:  # cypher (default)
        cypher = generate_cypher(services, prof)
        print("\n" + "="*60)
        print(cypher)
        print("="*60)

        # Save to file
        out_file = prof.cypher_dir / "phase1_knowledge_graph.cypher"
        out_file.write_text(cypher, encoding="utf-8")
        print(f"\nCypher saved to: {out_file}")

    if args.execute:
        print("\nExecuting against Memgraph...")
        cypher = generate_cypher(services, prof)
        execute_on_memgraph(cypher, prof.bolt_uri)


if __name__ == "__main__":
    main()
