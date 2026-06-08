"""Fault scenario definitions, JSON writer, and log chunks for indexing."""

import json
import sys

from .chunk import Chunk, SCENARIOS_DIR

FAULT_SCENARIOS = [
    {
        "scenario_id": "S1",
        "scenario_name": "Redis Timeout - CartService",
        "injected_fault": "redis-cart pod killed",
        "observable_logs": [
            "[2026-05-14T10:01:05Z ERROR] cartservice: dial tcp redis-cart:6379: connect: connection refused",
            "[2026-05-14T10:01:05Z ERROR] cartservice: GetCart failed: rpc error: code = Unavailable desc = timeout connecting to redis-cart:6379 after 5000ms",
            "[2026-05-14T10:01:06Z ERROR] frontend: rpc error code=Unavailable - cartservice.GetCart returned error",
            "[2026-05-14T10:01:06Z ERROR] frontend: HTTP 500 GET /cart — upstream cartservice unavailable",
            "[2026-05-14T10:01:07Z ERROR] frontend: HTTP 500 POST /cart/checkout — cannot retrieve cart items",
            "[2026-05-14T10:01:07Z WARN]  checkoutservice: PlaceOrder — cartservice.GetCart returned Unavailable, aborting order",
            "[2026-05-14T10:01:08Z INFO]  loadgenerator: sending traffic to /cart endpoint (scenario S1)",
        ],
        "ground_truth_rca": "CartService cannot connect to redis-cart:6379 — redis-cart pod is down",
        "ground_truth_blast_radius": ["Frontend", "CheckoutService"],
        "kg_reference_queries": ["Q1", "Q4"],
        "evaluation_questions": [
            "¿Cuál es la causa raíz del HTTP 500 en el endpoint /cart del Frontend?",
            "¿Qué servicios pierden funcionalidad si CartService no puede conectarse a Redis?",
        ],
    },
    {
        "scenario_id": "S2",
        "scenario_name": "PostgreSQL CrashLoop - CheckoutService",
        "injected_fault": "postgres-checkout pod in CrashLoopBackOff",
        "observable_logs": [
            "[2026-05-14T11:00:01Z ERROR] checkoutservice: failed to connect to postgres-checkout:5432 — Connection refused",
            "[2026-05-14T11:00:01Z ERROR] checkoutservice: PlaceOrder — database unavailable, cannot persist order",
            "[2026-05-14T11:00:02Z ERROR] checkoutservice: pq: connection to server at 'postgres-checkout' failed: FATAL: database system is starting up",
            "[2026-05-14T11:00:02Z ERROR] frontend: rpc error code=Internal — checkoutservice.PlaceOrder failed",
            "[2026-05-14T11:00:03Z ERROR] frontend: HTTP 500 POST /cart/checkout — order placement failed",
            "[2026-05-14T11:00:03Z WARN]  checkoutservice: payment charged (transaction_id: txn_abc123) but order record could not be saved to checkout_transactions",
            "[2026-05-14T11:00:04Z INFO]  kubernetes: postgres-checkout pod restarting (CrashLoopBackOff attempt 3)",
        ],
        "ground_truth_rca": "CheckoutService OWNS postgres-checkout; CrashLoopBackOff makes DB unavailable — orders cannot be persisted",
        "ground_truth_blast_radius": ["Frontend", "CheckoutService"],
        "ground_truth_data_at_risk": "checkout_transactions.orders — including transaction_id produced by PaymentService.Charge RPC",
        "kg_reference_queries": ["Q3"],
        "evaluation_questions": [
            "¿Qué servicio es propietario de la base de datos PostgreSQL y qué datos se pierden cuando falla?",
            "¿Qué columna de la tabla orders es producida por el RPC de PaymentService y cómo llega ese valor a la base de datos?",
        ],
    },
    {
        "scenario_id": "S3",
        "scenario_name": "Catalog Service Overload",
        "injected_fault": "productcatalogservice CPU throttled at 100%, high latency",
        "observable_logs": [
            "[2026-05-14T12:00:01Z WARN]  productcatalogservice: CPU throttling detected, request queue depth: 847",
            "[2026-05-14T12:00:02Z ERROR] frontend: rpc error code=DeadlineExceeded — productcatalogservice.ListProducts timeout (2500ms)",
            "[2026-05-14T12:00:02Z ERROR] recommendationservice: rpc error code=DeadlineExceeded — productcatalogservice.GetProduct timeout",
            "[2026-05-14T12:00:03Z ERROR] checkoutservice: rpc error code=DeadlineExceeded — productcatalogservice.GetProduct timeout during PlaceOrder",
            "[2026-05-14T12:00:03Z ERROR] frontend: HTTP 503 GET / — homepage product listing unavailable",
            "[2026-05-14T12:00:04Z ERROR] frontend: HTTP 503 GET /product/{id} — recommendation degraded",
            "[2026-05-14T12:00:05Z ERROR] frontend: HTTP 500 POST /cart/checkout — catalog lookup failed during order",
            "[2026-05-14T12:00:05Z INFO]  loadgenerator: multiple endpoints timing out simultaneously",
        ],
        "ground_truth_rca": "ProductCatalogService overloaded — highest fan-in (3 callers: frontend, recommendationservice, checkoutservice)",
        "ground_truth_blast_radius": ["Frontend", "RecommendationService", "CheckoutService"],
        "kg_reference_queries": ["Q6"],
        "evaluation_questions": [
            "Múltiples servicios están lentos simultáneamente. ¿Cuál es el servicio con mayor fan-in y por qué es la causa raíz más probable?",
            "¿Qué servicios se ven afectados cuando ProductCatalogService se vuelve inaccesible?",
        ],
    },
    {
        "scenario_id": "S4",
        "scenario_name": "Payment Service Unavailable",
        "injected_fault": "paymentservice pod killed (OOMKilled)",
        "observable_logs": [
            "[2026-05-14T13:00:01Z ERROR] paymentservice: pod terminated — reason: OOMKilled",
            "[2026-05-14T13:00:02Z ERROR] checkoutservice: rpc error code=Unavailable — paymentservice.Charge: connection refused to paymentservice:50051",
            "[2026-05-14T13:00:02Z ERROR] checkoutservice: PlaceOrder aborted — payment processing failed at step Charge",
            "[2026-05-14T13:00:03Z ERROR] frontend: rpc error code=Internal — checkoutservice.PlaceOrder returned error",
            "[2026-05-14T13:00:03Z ERROR] frontend: HTTP 500 POST /cart/checkout — order could not be completed",
            "[2026-05-14T13:00:04Z INFO]  frontend: GET /cart returning 200 OK — cart browsing unaffected",
            "[2026-05-14T13:00:04Z INFO]  frontend: GET / returning 200 OK — product listing unaffected",
        ],
        "ground_truth_rca": "PaymentService unavailable (OOMKilled) — CheckoutService.PlaceOrder cannot complete Charge step",
        "ground_truth_blast_radius": ["CheckoutService"],
        "ground_truth_path": ["Frontend", "CheckoutService", "PaymentService"],
        "kg_reference_queries": ["Q5"],
        "evaluation_questions": [
            "El endpoint /cart/checkout falla pero /cart funciona. ¿Cuál es la ruta completa desde Frontend hasta el servicio fallido real?",
            "¿Qué servicios se ven afectados en cascada cuando PaymentService está caído?",
        ],
    },
    {
        "scenario_id": "S5",
        "scenario_name": "AdService Down - Leaf Node",
        "injected_fault": "adservice pod killed",
        "observable_logs": [
            "[2026-05-14T14:00:01Z ERROR] adservice: pod terminated",
            "[2026-05-14T14:00:02Z WARN]  frontend: rpc error code=Unavailable — adservice.GetAds failed, returning empty ad list",
            "[2026-05-14T14:00:02Z INFO]  frontend: HTTP 200 GET / — homepage loads (ads section empty)",
            "[2026-05-14T14:00:03Z INFO]  frontend: HTTP 200 GET /product/{id} — product page loads (no ad widget)",
            "[2026-05-14T14:00:03Z INFO]  frontend: HTTP 200 POST /cart/checkout — checkout completes successfully",
            "[2026-05-14T14:00:04Z INFO]  cartservice: operating normally",
            "[2026-05-14T14:00:04Z INFO]  checkoutservice: operating normally",
            "[2026-05-14T14:00:04Z INFO]  productcatalogservice: operating normally",
        ],
        "ground_truth_rca": "AdService is a stateless leaf node — no other service depends on it, frontend handles failure gracefully",
        "ground_truth_blast_radius": [],
        "ground_truth_note": "adservice has zero downstream dependents. Frontend degrades gracefully (empty ads). Zero cascade propagation.",
        "kg_reference_queries": ["Q7"],
        "evaluation_questions": [
            "AdService está caído. ¿Qué servicios se ven afectados en cascada?",
            "¿Es AdService un servicio stateless? ¿Qué bases de datos o estado persistente utiliza?",
        ],
    },
]

SCENARIO_FILENAMES = {
    "S1": "s1_redis_timeout.json",
    "S2": "s2_postgres_crashloop.json",
    "S3": "s3_catalog_overload.json",
    "S4": "s4_payment_unavailable.json",
    "S5": "s5_adservice_down.json",
}


def write_fault_scenarios() -> None:
    SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    for scenario in FAULT_SCENARIOS:
        path = SCENARIOS_DIR / SCENARIO_FILENAMES[scenario["scenario_id"]]
        if path.exists():
            print(f"  [SKIP]  {path.name}", file=sys.stderr)
        else:
            path.write_text(json.dumps(scenario, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  [WRITE] {path.name}", file=sys.stderr)


def build_fault_log_chunks() -> list[Chunk]:
    chunks = []
    for scenario in FAULT_SCENARIOS:
        sid  = scenario["scenario_id"]
        path = SCENARIOS_DIR / SCENARIO_FILENAMES[sid]
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else scenario

        log_text = "\n".join(data["observable_logs"])
        chunks.append(Chunk(
            id=f"fault_log_{sid.lower()}",
            text=(
                f"Fault Scenario {sid}: {data['scenario_name']}\n"
                f"Injected fault: {data['injected_fault']}\n\n"
                f"Observed logs:\n{log_text}"
            ),
            metadata={
                "service": "all",
                "artifact_type": "fault_log",
                "scenario_id": sid,
                "source": SCENARIO_FILENAMES[sid],
            },
        ))
    return chunks
