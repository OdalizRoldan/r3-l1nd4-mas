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

# --------------------------------------------------------------------------- #
# Escenarios v2 (spec 004, BEN-001/002). Lista SEPARADA: FAULT_SCENARIOS (v1)
# define el set congelado de la evaluacion v1 y no debe crecer. El set v2 los
# combina explicitamente (ALL_FAULT_SCENARIOS); el corpus v1 tampoco los indexa.
# Procedencia (opcion B): fallo inyectado sobre el cluster real; logs destilados
# de las capturas crudas archivadas en experiments/fault_scenarios/raw_captures/.
# --------------------------------------------------------------------------- #

FAULT_SCENARIOS_V2 = [
    {
        "scenario_id": "S8",
        "scenario_name": "Config Error - CheckoutService Shipping Address Typo",
        "injected_fault": (
            "checkoutservice env var SHIPPING_SERVICE_ADDR misconfigured to "
            "shipingservice:50051 (typo) — ShippingService itself healthy"
        ),
        "observable_logs": [
            "[2026-07-10T14:02:02Z INFO]  checkoutservice: [PlaceOrder] user_id=\"fd1a9ac7\" user_currency=\"EUR\"",
            "[2026-07-10T14:02:02Z ERROR] frontend: failed to complete the order: rpc error: code = Internal desc = shipping quote failure: failed to get shipping quote: rpc error: code = Unavailable desc = dns: A record lookup error: lookup shipingservice on 10.96.0.10:53: server misbehaving",
            "[2026-07-10T14:02:02Z ERROR] frontend: HTTP 500 POST /cart/checkout — request error",
            "[2026-07-10T14:02:27Z ERROR] frontend: failed to complete the order: rpc error: code = Internal desc = shipping quote failure (lookup shipingservice: server misbehaving)",
            "[2026-07-10T14:05:00Z INFO]  loadgenerator: GET /cart — 0.01% failures (cart page and shipping estimate working normally)",
            "[2026-07-10T14:05:00Z INFO]  shippingservice: [GetQuote] received request (serving normally throughout the window)",
            "[2026-07-10T14:07:50Z ERROR] frontend: HTTP 500 POST /cart/checkout — all checkout attempts failing (76 failures in fault window)",
        ],
        "ground_truth_rca": (
            "CheckoutService's SHIPPING_SERVICE_ADDR env var points to a non-existent "
            "host 'shipingservice' (typo). DNS lookup fails and PlaceOrder aborts with "
            "Internal/shipping-quote-failure. ShippingService itself is healthy — the "
            "frontend's own shipping calls keep working; the fault is in "
            "CheckoutService's configuration, not in ShippingService."
        ),
        "ground_truth_blast_radius": ["Frontend"],
        "ground_truth_note": (
            "Diagnostic signature of a config-class fault: asymmetry (frontend's "
            "GetQuote works, checkout's fails) + the looked-up hostname matches no "
            "service in the topology. The CALLS edge CheckoutService->ShippingService "
            "carries k8s_env_var=SHIPPING_SERVICE_ADDR in the KG. The archived "
            "capture shows ShippingService serving GetQuote continuously with "
            "zero errors during and after the fault window."
        ),
        "provenance": (
            "real injection 2026-07-10 14:00-14:08 UTC (kubectl set env); logs "
            "distilled from experiments/fault_scenarios/raw_captures/s8_*.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "El checkout falla con HTTP 500 para todos los usuarios, pero la página del carrito muestra cotizaciones de envío con normalidad. ¿Cuál es la causa raíz?",
            "Los logs muestran 'lookup shipingservice: server misbehaving'. ¿Está caído ShippingService? Justifica tu respuesta con la topología.",
            "¿Qué variable de entorno de qué servicio explica el fallo del checkout, y a qué valor debería apuntar?",
        ],
    },
    {
        "scenario_id": "S10",
        "scenario_name": "EmailService Down - Silent Partial Failure",
        "injected_fault": "emailservice deployment scaled to 0 replicas",
        "observable_logs": [
            "[2026-07-09T14:58:10Z INFO]  checkoutservice: [PlaceOrder] user_id=\"a601bc3a\" user_currency=\"EUR\"",
            "[2026-07-09T14:58:10Z INFO]  checkoutservice: payment went through (transaction_id: 804dc739-1454-499d-bab1-78ae94dab7a7)",
            "[2026-07-09T14:58:10Z WARN]  checkoutservice: failed to send order confirmation to \"john56@example.org\": rpc error: code = Unavailable desc = dial tcp 10.99.105.243:5000: connect: connection refused",
            "[2026-07-09T14:58:13Z INFO]  checkoutservice: payment went through (transaction_id: a06f25ef-20d5-43d6-b75d-f0c4cb56d2ba)",
            "[2026-07-09T14:58:13Z WARN]  checkoutservice: failed to send order confirmation to \"alexander71@example.net\": rpc error: code = Unavailable desc = connection refused",
            "[2026-07-09T14:59:31Z INFO]  loadgenerator: POST /cart/checkout — 109 requests, 0 failures (0.00%)",
            "[2026-07-09T15:00:03Z WARN]  checkoutservice: failed to send order confirmation to \"anorris@example.com\": rpc error: code = Unavailable desc = connection refused",
        ],
        "ground_truth_rca": (
            "EmailService is down (deployment scaled to 0 replicas) — CheckoutService's "
            "SendOrderConfirmation RPC fails with Unavailable, but PlaceOrder completes "
            "anyway because the email call is best-effort (logged as warning). Orders "
            "succeed; confirmation emails are silently lost."
        ),
        "ground_truth_blast_radius": [],
        "ground_truth_note": (
            "EmailService's only caller is CheckoutService, which tolerates the failure "
            "(warning, not error). Zero functional cascade: 109/109 checkouts succeeded "
            "during the fault window. Lost capability: order-confirmation notifications only."
        ),
        "provenance": (
            "real injection 2026-07-09 14:52-15:01 UTC; logs distilled from "
            "experiments/fault_scenarios/raw_captures/s10_*.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "Los clientes completan sus compras con normalidad pero han dejado de recibir correos de confirmación. ¿Cuál es la causa raíz?",
            "¿Qué funcionalidad se pierde y qué servicios siguen operando con normalidad mientras EmailService está caído?",
            "¿Por qué el checkout sigue completando órdenes a pesar de que EmailService está caído?",
        ],
    },
]

ALL_FAULT_SCENARIOS = FAULT_SCENARIOS + FAULT_SCENARIOS_V2

SCENARIO_FILENAMES = {
    "S1": "s1_redis_timeout.json",
    "S2": "s2_postgres_crashloop.json",
    "S3": "s3_catalog_overload.json",
    "S4": "s4_payment_unavailable.json",
    "S5": "s5_adservice_down.json",
    "S8": "s8_checkout_shipping_config.json",
    "S10": "s10_emailservice_silent.json",
}


def write_fault_scenarios() -> None:
    SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    for scenario in ALL_FAULT_SCENARIOS:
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
