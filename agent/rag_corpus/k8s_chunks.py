"""Parse Kubernetes manifests into per-service deployment chunks."""

import re

from .chunk import Chunk, K8S_DIR, SERVICES_11


def _classify_env(name: str) -> str:
    if "SERVICE_ADDR" in name or name.endswith("_ADDR"):
        return "service"
    if any(k in name for k in ("DB_", "HOST", "PORT", "PASSWORD", "USER", "NAME")):
        return "db"
    return "other"


def _build_service_chunk(svc: str, raw: str) -> Chunk:
    ports = re.findall(r'containerPort:\s*(\d+)', raw)

    img_m = re.search(r'\bimage:\s*([^\s\n#]+)', raw)
    image = img_m.group(1) if img_m else svc

    env_pairs = re.findall(
        r'-\s+name:\s+(\S+)\s*\n\s+value:\s+"?([^"\n#]+)"?', raw
    )

    buckets = {"service": [], "db": [], "other": []}
    for name, value in env_pairs:
        buckets[_classify_env(name)].append(f"    {name}: {value.strip()}")

    lines = [
        f"Kubernetes Service: {svc}",
        f"  Image: {image}",
        f"  Container port(s): {', '.join(ports) if ports else 'none'}",
    ]
    if buckets["service"]:
        lines.append("  Upstream dependencies (gRPC env vars):\n" + "\n".join(buckets["service"]))
    if buckets["db"]:
        lines.append("  Database connection env vars:\n" + "\n".join(buckets["db"]))
    if buckets["other"]:
        lines.append("  Other env vars:\n" + "\n".join(buckets["other"][:6]))
    if not buckets["service"] and not buckets["db"]:
        lines.append("  No upstream service or database dependencies.")

    return Chunk(
        id=f"k8s_{svc}",
        text="\n".join(lines),
        metadata={"service": svc, "artifact_type": "k8s_manifest", "source": f"{svc}.yaml"},
    )


def _postgres_chunk() -> Chunk | None:
    path = K8S_DIR / "postgres.yaml"
    if not path.exists():
        return None
    raw   = path.read_text(encoding="utf-8")
    ports = re.findall(r'containerPort:\s*(\d+)', raw)
    return Chunk(
        id="k8s_postgres_checkout",
        text=(
            "Kubernetes Deployment: postgres-checkout\n"
            "  Type: PostgreSQL database server\n"
            f"  Port: {', '.join(ports) if ports else '5432'}\n"
            "  Owned by: checkoutservice\n"
            "  Connected from: checkoutservice via DB_HOST=postgres-checkout\n"
            "  Database name: checkout_transactions\n"
            "  Role: Persists order records created by CheckoutService.PlaceOrder.\n"
            "  If CrashLoopBackOff: checkoutservice returns 'connection refused' on PlaceOrder."
        ),
        metadata={"service": "checkoutservice", "artifact_type": "k8s_manifest", "source": "postgres.yaml"},
    )


def parse_manifest_chunks() -> list[Chunk]:
    chunks = []
    for svc in SERVICES_11:
        yaml_path = K8S_DIR / f"{svc}.yaml"
        if yaml_path.exists():
            chunks.append(_build_service_chunk(svc, yaml_path.read_text(encoding="utf-8")))

    pg = _postgres_chunk()
    if pg:
        chunks.append(pg)
    return chunks
