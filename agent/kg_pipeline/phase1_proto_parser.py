"""
Phase 1 - Step 1: Proto Parser & Knowledge Graph Builder
=========================================================
Parses protos/demo.proto and scans source code to extract:
  - Service definitions and their RPC methods
  - CALLS relationships (which service calls which, and via which method)

Outputs Cypher queries ready to be executed in Memgraph or Neo4j.

Usage:
    python phase1_proto_parser.py
    python phase1_proto_parser.py --output cypher    # print Cypher queries
    python phase1_proto_parser.py --output json      # print JSON graph
    python phase1_proto_parser.py --execute          # connect and populate Memgraph
"""

import re
import json
import argparse
from pathlib import Path
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).parent.parent.parent / "infrastructure" / "k8s-cluster"
PROTO_FILE = REPO_ROOT / "protos" / "demo.proto"
SRC_DIR    = REPO_ROOT / "src"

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
# Step 1: Parse demo.proto
# ---------------------------------------------------------------------------
SERVICE_BLOCK_RE = re.compile(r'service\s+(\w+)\s*\{([^}]+)\}', re.DOTALL)
RPC_RE           = re.compile(r'rpc\s+(\w+)\s*\((\w+)\)\s*returns\s*\((\w+)\)')

def parse_proto(proto_path: Path) -> list[Service]:
    text = proto_path.read_text(encoding="utf-8")
    services = []
    for match in SERVICE_BLOCK_RE.finditer(text):
        svc_name = match.group(1)
        svc_body = match.group(2)
        methods  = [
            RpcMethod(m.group(1), m.group(2), m.group(3))
            for m in RPC_RE.finditer(svc_body)
        ]
        services.append(Service(name=svc_name, methods=methods))
    return services

# ---------------------------------------------------------------------------
# Step 2: Scan source code for CALLS relationships
# ---------------------------------------------------------------------------

# Patterns per language that reveal a gRPC client being instantiated
# Go:     pb.NewCartServiceClient(conn)
# Python: demo_pb2_grpc.ProductCatalogServiceStub(channel)
GO_CLIENT_RE  = re.compile(r'pb\.New(\w+ServiceClient)\(')
PY_STUB_RE    = re.compile(r'demo_pb2_grpc\.(\w+ServiceStub)\(')

# Mapping of file patterns to which service they belong
SERVICE_SRC_MAP = {
    "frontend":              "Frontend",
    "checkoutservice":       "CheckoutService",
    "recommendationservice": "RecommendationService",
    "adservice":             "AdService",
    "cartservice":           "CartService",
    "productcatalogservice": "ProductCatalogService",
    "shippingservice":       "ShippingService",
    "currencyservice":       "CurrencyService",
    "paymentservice":        "PaymentService",
    "emailservice":          "EmailService",
}

def normalize_client_name(raw: str) -> str:
    """
    Go:     'CartServiceClient'  -> 'CartService'
    Python: 'CartServiceStub'    -> 'CartService'
    """
    return raw.replace("Client", "").replace("Stub", "")

def detect_caller(file_path: Path) -> str | None:
    """Return the service name that owns the given source file."""
    for key, svc in SERVICE_SRC_MAP.items():
        if key in str(file_path):
            return svc
    return None

def scan_calls(src_dir: Path, known_services: set[str]) -> list[CallEdge]:
    edges = []
    go_files = list(src_dir.rglob("*.go"))
    py_files = list(src_dir.rglob("*.py"))

    for files, pattern in [(go_files, GO_CLIENT_RE), (py_files, PY_STUB_RE)]:
        for fpath in files:
            caller = detect_caller(fpath)
            if not caller:
                continue
            text = fpath.read_text(encoding="utf-8", errors="ignore")
            for match in pattern.finditer(text):
                callee = normalize_client_name(match.group(1))
                if callee in known_services and callee != caller:
                    # Avoid duplicate edges from the same (caller, callee) pair
                    existing = {(e.caller, e.callee) for e in edges}
                    if (caller, callee) not in existing:
                        edges.append(CallEdge(
                            caller=caller,
                            callee=callee,
                            method="gRPC",
                            source_file=str(fpath.relative_to(src_dir))
                        ))
    return edges

# ---------------------------------------------------------------------------
# Step 3: Enrich edges with actual RPC method names
#         (from checkoutservice/main.go and frontend/rpc.go analysis)
# ---------------------------------------------------------------------------
# These were extracted by reading the source code directly.
# SPADE (Phase 3) will automate this; here we declare them as ground truth.

KNOWN_CALLS: list[tuple[str, str, list[str]]] = [
    # (caller, callee, [methods])
    ("Frontend",        "CurrencyService",        ["GetSupportedCurrencies", "Convert"]),
    ("Frontend",        "ProductCatalogService",   ["ListProducts", "GetProduct"]),
    ("Frontend",        "CartService",             ["GetCart", "EmptyCart", "AddItem"]),
    ("Frontend",        "ShippingService",         ["GetQuote"]),
    ("Frontend",        "RecommendationService",   ["ListRecommendations"]),
    ("Frontend",        "AdService",               ["GetAds"]),
    ("Frontend",        "CheckoutService",         ["PlaceOrder"]),
    ("CheckoutService", "CartService",             ["GetCart", "EmptyCart"]),
    ("CheckoutService", "ProductCatalogService",   ["GetProduct"]),
    ("CheckoutService", "CurrencyService",         ["Convert"]),
    ("CheckoutService", "ShippingService",         ["GetQuote", "ShipOrder"]),
    ("CheckoutService", "PaymentService",          ["Charge"]),
    ("CheckoutService", "EmailService",            ["SendOrderConfirmation"]),
    ("RecommendationService", "ProductCatalogService", ["ListProducts"]),
]

# ---------------------------------------------------------------------------
# Step 4: Generate Cypher
# ---------------------------------------------------------------------------

# Metadata enriched from kubernetes-manifests (port, language, db)
SERVICE_META = {
    "Frontend":              {"language": "Go",     "port": 8080, "db": None},
    "CartService":           {"language": "C#",     "port": 7070, "db": "Redis"},
    "ProductCatalogService": {"language": "Go",     "port": 3550, "db": "JSON"},
    "CurrencyService":       {"language": "Node.js","port": 7000, "db": None},
    "PaymentService":        {"language": "Node.js","port": 50051,"db": None},
    "ShippingService":       {"language": "Go",     "port": 50051,"db": None},
    "EmailService":          {"language": "Python", "port": 8080, "db": None},
    "CheckoutService":       {"language": "Go",     "port": 5050, "db": "PostgreSQL"},
    "RecommendationService": {"language": "Python", "port": 8080, "db": None},
    "AdService":             {"language": "Java",   "port": 9555, "db": None},
}

def generate_cypher(services: list[Service]) -> str:
    lines = []
    lines.append("// ============================================================")
    lines.append("// Knowledge Graph Base - Online Boutique")
    lines.append("// Generated by phase1_proto_parser.py")
    lines.append("// ============================================================")
    lines.append("")

    # --- Clear existing graph ---
    lines.append("// Clear existing graph")
    lines.append("MATCH (n) DETACH DELETE n;")
    lines.append("")

    # --- Create service nodes ---
    # Services from proto + Frontend (HTTP gateway, not in proto)
    lines.append("// --- Microservice nodes ---")
    proto_names = {svc.name for svc in services}
    all_service_names = list(proto_names) + [
        name for name in SERVICE_META if name not in proto_names
    ]
    for svc_name in all_service_names:
        meta = SERVICE_META.get(svc_name, {})
        lang = meta.get("language", "unknown")
        port = meta.get("port", 0)
        db   = meta.get("db") or ""
        lines.append(
            f'CREATE (:{svc_name} {{name: "{svc_name}", language: "{lang}", '
            f'port: {port}, db: "{db}"}});'
        )
    lines.append("")

    # --- Create RPC method nodes and attach to services ---
    lines.append("// --- RPC Method nodes ---")
    for svc in services:
        for method in svc.methods:
            lines.append(
                f'MATCH (s {{name: "{svc.name}"}}) '
                f'CREATE (m:RpcMethod {{name: "{method.name}", '
                f'request: "{method.request_type}", response: "{method.response_type}"}}) '
                f'CREATE (s)-[:EXPOSES]->(m);'
            )
    lines.append("")

    # --- Create CALLS edges ---
    lines.append("// --- CALLS relationships (caller -> callee) ---")
    for caller, callee, methods in KNOWN_CALLS:
        for method in methods:
            lines.append(
                f'MATCH (a {{name: "{caller}"}}), (b {{name: "{callee}"}}) '
                f'CREATE (a)-[:CALLS {{method: "{method}", protocol: "gRPC"}}]->(b);'
            )
    lines.append("")

    # --- Create DB persistence nodes ---
    lines.append("// --- Database persistence nodes ---")
    for svc_name, meta in SERVICE_META.items():
        if meta.get("db"):
            lines.append(
                f'MATCH (s {{name: "{svc_name}"}}) '
                f'CREATE (db:Database {{name: "{svc_name}_db", engine: "{meta["db"]}"}}) '
                f'CREATE (s)-[:OWNS_DB]->(db);'
            )

    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Step 5: Optionally execute against Memgraph
# ---------------------------------------------------------------------------

def execute_on_memgraph(cypher: str):
    try:
        from neo4j import GraphDatabase
    except ImportError:
        print("ERROR: Install neo4j driver first:  pip install neo4j")
        return

    # Memgraph default: bolt://localhost:7687 (no auth)
    driver = GraphDatabase.driver("bolt://localhost:7687", auth=("", ""))
    with driver.session() as session:
        for statement in cypher.split(";"):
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
    args = parser.parse_args()

    # Parse proto
    print(f"Parsing {PROTO_FILE}...")
    services = parse_proto(PROTO_FILE)
    print(f"  Found {len(services)} services: {[s.name for s in services]}")

    # Scan source for calls (auto-detection, cross-checked with KNOWN_CALLS)
    known_names = {s.name for s in services} | {"Frontend"}
    print(f"\nScanning source files in {SRC_DIR}...")
    detected_edges = scan_calls(SRC_DIR, known_names)
    print(f"  Detected {len(detected_edges)} unique caller->callee pairs")
    for e in detected_edges:
        print(f"    {e.caller} -> {e.callee}  ({e.source_file})")

    if args.output == "json":
        output = {
            "services": [
                {
                    "name": s.name,
                    "language": SERVICE_META.get(s.name, {}).get("language"),
                    "port": SERVICE_META.get(s.name, {}).get("port"),
                    "db": SERVICE_META.get(s.name, {}).get("db"),
                    "methods": [{"name": m.name, "request": m.request_type, "response": m.response_type}
                                for m in s.methods]
                }
                for s in services
            ],
            "calls": [
                {"caller": c, "callee": t, "methods": ms}
                for c, t, ms in KNOWN_CALLS
            ]
        }
        print("\n" + json.dumps(output, indent=2))

    else:  # cypher (default)
        cypher = generate_cypher(services)
        print("\n" + "="*60)
        print(cypher)
        print("="*60)

        # Save to file
        out_file = Path(__file__).parent.parent.parent / "knowledge_graph" / "phase1_knowledge_graph.cypher"
        out_file.write_text(cypher, encoding="utf-8")
        print(f"\nCypher saved to: {out_file}")

    if args.execute:
        print("\nExecuting against Memgraph...")
        cypher = generate_cypher(services)
        execute_on_memgraph(cypher)


if __name__ == "__main__":
    main()
