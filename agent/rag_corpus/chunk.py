"""Shared types, paths, and service registry."""

from dataclasses import dataclass
from pathlib import Path

ROOT          = Path(__file__).parent.parent.parent
K8S_ROOT      = ROOT / "infrastructure" / "k8s-cluster"
PROTO_FILE    = K8S_ROOT / "protos" / "demo.proto"
K8S_DIR       = K8S_ROOT / "kubernetes-manifests"
DOCS_DIR      = ROOT / "docs"
SCENARIOS_DIR = ROOT / "experiments" / "fault_scenarios"
CHROMA_DIR    = ROOT / "experiments" / "chroma_db"

SERVICES_11 = [
    "adservice", "cartservice", "checkoutservice", "currencyservice",
    "emailservice", "frontend", "loadgenerator", "paymentservice",
    "productcatalogservice", "recommendationservice", "shippingservice",
]


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict
