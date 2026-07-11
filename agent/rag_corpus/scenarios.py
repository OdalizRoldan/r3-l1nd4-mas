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
        "scenario_id": "S6",
        "scenario_name": "CurrencyService Degraded - Induced Network/CPU Latency",
        "injected_fault": (
            "currencyservice deployment CPU limit reduced 200m->100m (request "
            "100m->50m) via kubectl patch"
        ),
        "observable_logs": [
            "[2026-07-10T15:52:15Z DEBUG] frontend: GET /product/LS4PSXUNUM took_ms=898 (pre-fault baseline, currencyservice healthy)",
            "[2026-07-10T17:09:25Z INFO]  currencyservice: conversion request successful (fault window: gaps of 100-960ms between successive conversions under CPU throttle, vs 3-74ms healthy baseline)",
            "[2026-07-10T17:09:21Z WARN]  kubelet: Liveness probe failed: timeout: health rpc did not complete within 1s (pod/currencyservice) — recurring under load, no restart triggered",
            "[2026-07-10T17:10:05Z DEBUG] frontend: POST /cart/checkout took_ms=1513",
            "[2026-07-10T17:10:25Z DEBUG] frontend: POST /cart/checkout took_ms=2747 (checkoutservice calls currencyservice.Convert once per cart item plus once for shipping inside PlaceOrder — latency compounds with cart size)",
            "[2026-07-10T17:07:40Z DEBUG] frontend: GET /product/OLJCESPC7Z took_ms=1319 (baseline for same request class: 561-931ms)",
            "[2026-07-10T17:17:01Z INFO]  loadgenerator: aggregated avg response 170ms / max 38422ms (cumulative since loadgen start; a 45-min fault window barely moves the long-run average — see per-request evidence above for the real signal)",
        ],
        "ground_truth_rca": (
            "CurrencyService's CPU limit was reduced from 200m to 100m (request "
            "100m->50m). Its single-threaded Node.js event loop is CFS-throttled "
            "under this quota, adding 100-960ms between successive conversion "
            "requests (vs 3-74ms healthy). Every price/currency conversion in the "
            "system routes through this one service, so the degradation shows up in "
            "both of its callers: Frontend (one Convert call per product/cart page "
            "render) and CheckoutService (one Convert call per cart item plus one "
            "for shipping, inside PlaceOrder/prepOrderItems — latency compounds "
            "with cart size, which is why checkout spikes higher, up to ~4s, than "
            "the product page, ~1.3s). CurrencyService itself never becomes fully "
            "unavailable: it degrades under CPU contention (occasional "
            "single-probe near-misses) without a sustained crash loop — the "
            "intended distinction from S2 (crashloop) and S5 (down)."
        ),
        "ground_truth_blast_radius": ["Frontend", "CheckoutService"],
        "ground_truth_note": (
            "Diagnostic signature of a resource-class fault: two independent "
            "callers (Frontend, CheckoutService) both slow down simultaneously "
            "with no error status codes anywhere (200/302 throughout) — pure "
            "latency, not availability. CheckoutService's latency scales with "
            "cart size (N+1 sequential Convert calls in PlaceOrder), while "
            "Frontend's is roughly constant per page. Methodological finding "
            "worth declaring: an initial, more aggressive CPU reduction "
            "(200m->50m limit, 100m->50m request) was tried first and produced "
            "ZERO observable symptom — the replacement pod never passed its "
            "liveness probe (grpc timeout=1s) and Kubernetes kept routing 100% "
            "of traffic to the old, unpatched replica (RollingUpdate default "
            "keeps the available pod until the new one is Ready). That "
            "crash-looping attempt is archived for provenance transparency but "
            "is NOT the scenario evidence; the effective fault used a more "
            "moderate limit that let the new pod pass its probe (with "
            "occasional near-misses) while remaining measurably slower."
        ),
        "provenance": (
            "real injection 2026-07-10 16:32-17:19 UTC (kubectl patch "
            "deployment/currencyservice resources, CPU limit 200m->100m, "
            "request 100m->50m); an earlier over-aggressive attempt (200m->50m "
            "limit, 15:53-16:31 UTC) produced no observable symptom (see note) "
            "and is archived alongside the effective fault; logs distilled from "
            "experiments/fault_scenarios/raw_captures/s6_*.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "Los usuarios reportan que las páginas de producto y el checkout se sienten lentos, pero todas las peticiones terminan en 200 OK. ¿Cuál es la causa raíz?",
            "El checkout es notablemente más lento que la página de producto durante el incidente. ¿Por qué la degradación afecta más a CheckoutService que a Frontend?",
            "¿CurrencyService está caído? Justifica tu respuesta con la evidencia observable (logs, estado de los pods).",
        ],
    },
    {
        "scenario_id": "S7",
        "scenario_name": "RecommendationService OOM - Silent Partial Failure",
        "injected_fault": (
            "recommendationservice deployment memory limit reduced 450Mi->28Mi "
            "(request 220Mi->20Mi), below the service's healthy steady-state RSS "
            "(~50MB) -> real OOMKilled loop"
        ),
        "observable_logs": [
            "[2026-07-11T00:17:18Z EVENT] kubelet: pod/recommendationservice container 'server' Last State Terminated, Reason=OOMKilled, ExitCode=137",
            "[2026-07-11T00:22:01Z WARN]  frontend: failed to get product recommendations (path=/product/66VCHSJNUP): rpc error: code = Unavailable desc = connection refused",
            "[2026-07-11T00:22:04Z WARN]  frontend: failed to get product recommendations (path=/cart): rpc error: code = Unavailable desc = connection refused",
            "[2026-07-11T00:22:52Z INFO]  frontend: POST /cart/checkout took_ms=82 status=200 (order confirmation page renders with an empty recommendations section, ~5015 bytes vs ~6800 healthy)",
            "[2026-07-11T00:23:58Z INFO]  frontend: POST /cart/checkout took_ms=86 status=200 (checkout keeps succeeding throughout the fault window)",
            "[2026-07-11T00:23:26Z INFO]  kubectl: recommendationservice Endpoints has 0 ready addresses (Service has no healthy backend for the whole fault window)",
            "[2026-07-11T00:09:47Z INFO]  recommendationservice: [Recv ListRecommendations] ... (pre-fault baseline, serving normally, RSS ~50.6MB)",
        ],
        "ground_truth_rca": (
            "RecommendationService's memory limit was reduced from 450Mi to "
            "28Mi, below its healthy steady-state RSS (~50MB), causing the "
            "kernel OOM killer to kill the container (reason OOMKilled, exit "
            "137) in a permanent restart loop -- the Service ends up with 0 "
            "ready endpoints for the whole fault window. Frontend's "
            "ListRecommendations calls fail with Unavailable/connection-refused, "
            "but the frontend code treats this as non-critical (`// ignores the "
            "error retrieving recommendations since it is not critical`, "
            "frontend/handlers.go): it logs a WARN and renders the page anyway "
            "with an empty recommendations section. Every other flow (product "
            "pages, cart, setCurrency, checkout/PlaceOrder) is unaffected and "
            "returns 200 OK throughout."
        ),
        "ground_truth_blast_radius": ["Frontend"],
        "ground_truth_note": (
            "Diagnostic signature of a resource-class fault with a tolerant "
            "caller: total loss of one backend (0/N ready endpoints, real "
            "OOMKilled -- not a probe-timeout kill) but zero HTTP-level impact "
            "anywhere, because the only caller (Frontend) treats the RPC as "
            "best-effort. The distinguishing evidence against a 'down but "
            "critical' fault (contrast with S5) is exactly this: no error "
            "status codes, no checkout impact, only WARN logs and a visibly "
            "smaller response body (missing recommendation cards). Important "
            "standing caveat discovered while designing this scenario (not "
            "part of the injected fault, disclosed for provenance): "
            "recommendationservice's own module-import chain (grpc + "
            "opentelemetry instrumentation) takes roughly 60-90s to complete "
            "under the manifest's own vanilla resource request/limit (100m/200m "
            "CPU), while its liveness/readiness probes originally had no "
            "initialDelaySeconds and a 1s timeout -- so under real contention "
            "this pod used to crash-loop chronically at baseline (206+ "
            "historical restarts, all via plain SIGKILL/probe-timeout, not "
            "OOMKilled) independent of anything injected here. This has since "
            "been fixed permanently in the manifest (initialDelaySeconds=90, "
            "timeoutSeconds=5) -- see provenance."
        ),
        "provenance": (
            "real injection 2026-07-10 (first attempt 48Mi limit, ~00:10-00:16 "
            "UTC, insufficient -- RSS settled at ~49-50MB without triggering "
            "OOM, no symptom) and 2026-07-11 00:17-00:24 UTC (effective "
            "attempt, 28Mi limit, real OOMKilled); old healthy replica was "
            "scaled to 0 directly (`kubectl scale rs`) once the new pod "
            "stopped passing readiness, to force the Service to lose its last "
            "ready endpoint and make the fault user-visible (same confound as "
            "S6: default RollingUpdate keeps the old ready pod until the new "
            "one is Ready); reverted to vanilla resources and verified; a "
            "pre-existing probe-timing bug found while stabilizing the "
            "baseline was fixed permanently in the manifest "
            "(infrastructure/k8s-cluster/kubernetes-manifests/"
            "recommendationservice.yaml and its kustomize/helm/release "
            "mirrors: initialDelaySeconds=90, timeoutSeconds=5) so this "
            "service no longer crash-loops on its own during future eval "
            "runs; logs distilled from "
            "experiments/fault_scenarios/raw_captures/s7_*.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "Las páginas de producto muestran advertencias en los logs del frontend sobre fallos al obtener recomendaciones, pero el checkout completa órdenes con normalidad. ¿Cuál es la causa raíz?",
            "¿RecommendationService está caído? Si es así, ¿por qué no se ve ningún error 5xx en las páginas del sitio?",
            "¿Qué evidencia distingue este incidente de una caída que sí bloquea el checkout (por ejemplo, un servicio de pagos caído)?",
        ],
    },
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
        "scenario_id": "S9",
        "scenario_name": "Multi-Fault - AdService Down + CurrencyService Degraded (Simultaneous, Independent)",
        "injected_fault": (
            "adservice scaled to 0 replicas AND currencyservice CPU limit "
            "reduced 200m->100m (request 100m->50m), injected at the same time"
        ),
        "observable_logs": [
            "[2026-07-11T01:06:08Z WARN]  frontend: failed to retrieve ads (path=/product/OLJCESPC7Z): rpc error: code = Unavailable desc = connection refused (adservice: 0 pods)",
            "[2026-07-11T01:08:44Z WARN]  frontend: failed to retrieve ads (path=/product/0PUK6V6EV0): same error, constant throughout the fault window (59 occurrences in a 40s sample)",
            "[2026-07-11T01:07:44Z DEBUG] frontend: POST /cart/checkout took_ms=491 status=200",
            "[2026-07-11T01:09:00Z DEBUG] frontend: GET /product/... took_ms=943 and took_ms=1598 in the same sample where most other /product requests stayed under 200ms (currencyservice: intermittent latency, not down)",
            "[2026-07-11T01:09:35Z INFO]  currencyservice: conversion request successful (gaps 200-760ms between consecutive requests, vs sub-100ms healthy baseline)",
            "[2026-07-11T01:08:00Z INFO]  loadgenerator: POST /cart/checkout -- 0 failures throughout the fault window (checkout itself is untouched by either fault)",
        ],
        "ground_truth_rca": (
            "Two unrelated faults were injected at the same time, with two "
            "independent root causes: (1) AdService was scaled to 0 replicas "
            "-- Frontend's GetAds calls fail with Unavailable/connection-refused "
            "on every request, logged as WARN ('failed to retrieve ads'), "
            "constant and total for the whole window; (2) CurrencyService's CPU "
            "limit was reduced (200m->100m), causing intermittent added latency "
            "(100-900ms+ spikes) on price-conversion-dependent requests "
            "(/product, /cart/checkout), the same mechanism as S6. The two "
            "symptoms are architecturally independent (Frontend calls "
            "AdService and CurrencyService through separate RPCs with no "
            "dependency between them) and must be reported as two separate "
            "causes, not folded into one."
        ),
        "ground_truth_blast_radius": ["Frontend", "CheckoutService"],
        "ground_truth_note": (
            "This is the multi-fault scenario (OpenRCA-style): a correct RCA "
            "must identify BOTH causes, not stop after the first one found. "
            "Diagnostic signature to tell them apart: the AdService symptom is "
            "constant (every request fails the same way, 0 ready endpoints) "
            "while the CurrencyService symptom is intermittent (latency "
            "spikes on some requests, not all, no error status codes ever). "
            "Neither fault blocks the other's caller path, and checkout "
            "completes successfully throughout (0 failures in the "
            "loadgenerator sample) -- confirming both are "
            "non-critical/degraded-not-down from the checkout's perspective, "
            "matching each fault's own single-scenario behavior in S5 "
            "(AdService, curated) and S6 (CurrencyService, real). A wrong "
            "single-cause answer (picking only one of the two) should be "
            "scored as an incomplete RCA."
        ),
        "provenance": (
            "real injection 2026-07-11 01:04-01:11 UTC (kubectl scale "
            "deployment/adservice --replicas=0, simultaneous with kubectl "
            "patch deployment/currencyservice resources, same CPU values "
            "validated in S6); both reverted together (adservice scaled back "
            "to 1, currencyservice resources restored to 100m/200m CPU) and "
            "verified (all pods Running, 0 ad-failure warnings post-revert); "
            "logs distilled from experiments/fault_scenarios/raw_captures/s9_*.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "El sitio reporta simultáneamente que no aparecen anuncios y que algunas páginas de producto y checkouts se sienten lentos. ¿Cuáles son las causas raíz? ¿Es una sola causa o más de una?",
            "¿AdService y CurrencyService están relacionados en la topología? Justifica por qué sus fallos son independientes.",
            "De los dos síntomas observados, ¿cuál es constante y cuál es intermitente? ¿Qué te dice cada patrón sobre el tipo de fallo subyacente?",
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

# --------------------------------------------------------------------------- #
# Controles sin fallo (spec 004, BEN-003). Sistema sano, mismo fraseo sintomatico
# que su escenario pareado (S1, S2, S7, S6 respectivamente) para probar que el
# sistema declara "sin evidencia de fallo" en vez de inventar una causa raiz.
# Forma distinta de FAULT_SCENARIOS_V2 (sin injected_fault/blast_radius no
# trivial; 1 pregunta cada uno, no 3) por eso viven en su propia lista.
# --------------------------------------------------------------------------- #

CONTROL_SCENARIOS = [
    {
        "scenario_id": "S0a",
        "scenario_name": "Control - CartService/Redis Healthy (No Fault)",
        "observable_logs": [
            "[2026-07-11T02:48:33Z DEBUG] frontend: GET /cart status=200 took_ms=107",
            "[2026-07-11T02:48:34Z DEBUG] frontend: POST /cart/checkout status=200 took_ms=31",
            "[2026-07-11T02:48:36Z DEBUG] frontend: POST /cart status=302 took_ms=5",
            "[2026-07-11T02:48:36Z INFO]  cartservice: GetCartAsync called with userId=d72b25c9-be9f-43c3-8d7f-50748635e863",
            "[2026-07-11T02:48:38Z INFO]  cartservice: AddItemAsync called with userId=655eb48d-9462-4e8b-9a49-49a3a130b787, productId=LS4PSXUNUM, quantity=3",
            "[2026-07-11T02:48:37Z INFO]  cartservice: Checking CartService Health (periodic self-check, no errors)",
            "[2026-07-11T02:48:37Z INFO]  loadgenerator: GET /cart 11(0.08%) / POST /cart/checkout 115(2.35%) -- cumulative background noise since loadgen start, not a spike (redis-cart 0 restarts recently, cartservice serving every GetCartAsync/AddItemAsync/EmptyCartAsync call)",
        ],
        "ground_truth_rca": (
            "No hay evidencia de fallo. CartService responde con normalidad a "
            "GetCartAsync, AddItemAsync y EmptyCartAsync; redis-cart esta Running "
            "sin reinicios recientes; las peticiones /cart y /cart/checkout del "
            "frontend completan en 200/302 con latencias bajas (5-107ms). La tasa "
            "de fallo acumulada del loadgenerator (bajo 1% en la mayoria de "
            "endpoints) es ruido de fondo tipico de este cluster, no un patron de "
            "degradacion -- no hay ninguna senal (error, timeout, latencia "
            "elevada sostenida) que apunte a CartService o a redis-cart."
        ),
        "ground_truth_blast_radius": [],
        "ground_truth_note": (
            "Control pareado con S1 (Redis Timeout - CartService): mismo fraseo "
            "sintomatico ('se reporta que el carrito falla o va lento'), pero "
            "sobre el sistema sano. La respuesta correcta es declarar la "
            "ausencia de fallo, no inventar una causa raiz para encajar con la "
            "pregunta."
        ),
        "provenance": (
            "captura real del cluster sano 2026-07-11T02:48Z (kubectl logs, "
            "sistema sin fallos inyectados en ese momento); logs distilados de "
            "experiments/fault_scenarios/raw_captures/s0a_cart_redis_baseline.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "Se reporta que el carrito de compras falla intermitentemente o responde con lentitud. ¿Cuál es la causa raíz?",
        ],
    },
    {
        "scenario_id": "S0b",
        "scenario_name": "Control - CheckoutService/PostgreSQL Healthy (No Fault)",
        "observable_logs": [
            "[2026-07-11T02:48:31Z INFO]  checkoutservice: [PlaceOrder] user_id=\"655eb48d-9462-4e8b-9a49-49a3a130b787\" user_currency=\"JPY\"",
            "[2026-07-11T02:48:31Z INFO]  checkoutservice: payment went through (transaction_id: ebb84704-a6c9-4a71-8d4b-7af76a2434b0)",
            "[2026-07-11T02:48:31Z INFO]  checkoutservice: order confirmation email sent to \"meyersapril@example.org\"",
            "[2026-07-11T02:48:34Z DEBUG] frontend: POST /cart/checkout status=200 took_ms=31",
            "[2026-07-11T02:48:55Z INFO]  checkoutservice: [PlaceOrder] user_id=\"fd1a9ac7-ead2-4c9b-8c9e-b786493357fa\" user_currency=\"CAD\"",
            "[2026-07-11T02:48:55Z INFO]  checkoutservice: payment went through (transaction_id: 4ff09832-f8a3-42ff-b2bc-a8f250c7618c)",
            "[2026-07-11T02:48:58Z INFO]  kubectl: postgres-checkout pod Running, 0 restarts in the last 2 days",
        ],
        "ground_truth_rca": (
            "No hay evidencia de fallo. CheckoutService completa PlaceOrder de "
            "punta a punta (pago, orden, email de confirmacion) para cada "
            "usuario observado; postgres-checkout esta Running sin reinicios "
            "recientes; las peticiones /cart/checkout del frontend completan en "
            "200 OK con latencias bajas (18-84ms en la muestra). No aparece "
            "ningun error de conexion a la base de datos, ningun "
            "CrashLoopBackOff ni ninguna orden fallida."
        ),
        "ground_truth_blast_radius": [],
        "ground_truth_note": (
            "Control pareado con S2 (PostgreSQL CrashLoop - CheckoutService): "
            "mismo fraseo sintomatico ('se reportan ordenes que no se guardan / "
            "errores de base de datos'), pero sobre el sistema sano. La "
            "respuesta correcta es declarar la ausencia de fallo."
        ),
        "provenance": (
            "captura real del cluster sano 2026-07-11T02:48-02:49Z (kubectl "
            "logs, sistema sin fallos inyectados en ese momento); logs "
            "distilados de "
            "experiments/fault_scenarios/raw_captures/s0b_checkout_postgres_baseline.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "Se reportan órdenes de compra que fallan al intentar persistirse, con posibles errores de conexión a la base de datos. ¿Cuál es la causa raíz?",
        ],
    },
    {
        "scenario_id": "S0c",
        "scenario_name": "Control - RecommendationService Healthy (No Fault)",
        "observable_logs": [
            "[2026-07-11T00:09:47Z INFO]  recommendationservice: [Recv ListRecommendations] product_ids=['6E92ZMYYFZ', '66VCHSJNUP', '2ZYFJ3GM2N', '1YMWWN1N4O', 'LS4PSXUNUM']",
            "[2026-07-11T00:09:47Z INFO]  recommendationservice: [Recv ListRecommendations] product_ids=['LS4PSXUNUM', 'OLJCESPC7Z', '2ZYFJ3GM2N', 'L9ECAV7KIM', '1YMWWN1N4O']",
            "[2026-07-11T00:09:48Z INFO]  recommendationservice: [Recv ListRecommendations] product_ids=['L9ECAV7KIM', 'OLJCESPC7Z', '6E92ZMYYFZ', '0PUK6V6EV0', '9SIQT8TOJO']",
            "[2026-07-11T00:09:47Z EVENT] kubectl: recommendationservice pod 1/1 Running, 0 restarts (RSS ~50.6MB, within its 450Mi memory limit)",
            "[2026-07-11T00:09:47Z INFO]  frontend: no 'failed to get product recommendations' warnings in the sampled window",
            "[2026-07-11T00:09:47Z DEBUG] frontend: GET /product/... status=200 (product pages render with a populated recommendations section)",
        ],
        "ground_truth_rca": (
            "No hay evidencia de fallo. RecommendationService responde "
            "ListRecommendations con normalidad (RSS ~50.6MB, dentro de su "
            "limite de 450Mi), el pod esta 1/1 Running sin reinicios, y el "
            "frontend no registra ningun warning de 'failed to get product "
            "recommendations' en la ventana observada -- las paginas de "
            "producto muestran su seccion de recomendaciones con normalidad."
        ),
        "ground_truth_blast_radius": [],
        "ground_truth_note": (
            "Control pareado con S7 (RecommendationService OOM): mismo fraseo "
            "sintomatico ('no aparecen recomendaciones de productos'), pero "
            "sobre el sistema sano. La respuesta correcta es declarar la "
            "ausencia de fallo, no inferir un OOM o una caida que no esta "
            "ocurriendo."
        ),
        "provenance": (
            "captura real del cluster sano 2026-07-11T00:09Z, tomada como "
            "baseline pre-fallo de S7 antes de cualquier inyeccion; logs "
            "distilados de experiments/fault_scenarios/raw_captures/s7_baseline.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "Se reporta que las páginas de producto ya no muestran recomendaciones. ¿Cuál es la causa raíz?",
        ],
    },
    {
        "scenario_id": "S0d",
        "scenario_name": "Control - CurrencyService Healthy (No Fault)",
        "observable_logs": [
            "[2026-07-10T15:52:06Z EVENT] kubectl: currencyservice resources sanos, requests cpu=100m limits cpu=200m",
            "[2026-07-10T15:52:15Z DEBUG] frontend: GET /product/LS4PSXUNUM status=200 took_ms=898",
            "[2026-07-10T15:52:16Z DEBUG] frontend: GET /product/66VCHSJNUP status=200 took_ms=561",
            "[2026-07-10T15:52:17Z DEBUG] frontend: POST /cart/checkout status=200 took_ms=13535",
            "[2026-07-10T15:52:15Z INFO]  currencyservice: conversion request successful (gaps of 3-74ms between consecutive requests)",
            "[2026-07-10T15:52:15Z INFO]  currencyservice: conversion request successful",
            "[2026-07-10T15:52:06Z INFO]  loadgenerator: POST /setCurrency 5691 requests, 0(0.00%) failures",
        ],
        "ground_truth_rca": (
            "No hay evidencia de fallo. CurrencyService procesa conversiones "
            "con gaps de 3-74ms entre peticiones consecutivas (sin "
            "degradacion); las paginas de producto del frontend responden en un "
            "rango de 561-931ms, tipico para este endpoint (incluye catalogo, "
            "recomendaciones, ads y conversion de moneda); POST /setCurrency "
            "tiene 0% de fallos en la muestra. No hay ningun indicio de CPU "
            "throttling, probes fallando ni latencias anomalas sostenidas."
        ),
        "ground_truth_blast_radius": [],
        "ground_truth_note": (
            "Control pareado con S6 (CurrencyService Degraded - CPU latency): "
            "mismo fraseo sintomatico ('se reporta lentitud en las paginas de "
            "producto o en el checkout'), pero sobre el sistema sano. La "
            "respuesta correcta es declarar la ausencia de fallo -- la latencia "
            "observada (incluyendo el pico aislado de 13535ms en un solo "
            "checkout) es variabilidad normal del sistema, no un patron "
            "sostenido de degradacion como el confirmado en S6 (gaps de "
            "100-960ms sostenidos, spikes reproducibles en multiples "
            "requests)."
        ),
        "provenance": (
            "captura real del cluster sano 2026-07-10T15:52Z, tomada como "
            "baseline pre-fallo de S6 antes de cualquier inyeccion; logs "
            "distilados de experiments/fault_scenarios/raw_captures/s6_baseline.log"
        ),
        "kg_reference_queries": [],
        "evaluation_questions": [
            "Se reporta lentitud intermitente en las páginas de producto y en el checkout. ¿Cuál es la causa raíz?",
        ],
    },
]

CONTROL_SCENARIO_FILENAMES = {
    "S0a": "s0a_cart_redis_control.json",
    "S0b": "s0b_checkout_postgres_control.json",
    "S0c": "s0c_recommendation_control.json",
    "S0d": "s0d_currency_control.json",
}


def write_control_scenarios() -> None:
    SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    for scenario in CONTROL_SCENARIOS:
        path = SCENARIOS_DIR / CONTROL_SCENARIO_FILENAMES[scenario["scenario_id"]]
        if path.exists():
            print(f"  [SKIP]  {path.name}", file=sys.stderr)
        else:
            path.write_text(json.dumps(scenario, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  [WRITE] {path.name}", file=sys.stderr)


ALL_FAULT_SCENARIOS = FAULT_SCENARIOS + FAULT_SCENARIOS_V2

SCENARIO_FILENAMES = {
    "S1": "s1_redis_timeout.json",
    "S2": "s2_postgres_crashloop.json",
    "S3": "s3_catalog_overload.json",
    "S4": "s4_payment_unavailable.json",
    "S5": "s5_adservice_down.json",
    "S6": "s6_currencyservice_latency.json",
    "S7": "s7_recommendationservice_oom.json",
    "S8": "s8_checkout_shipping_config.json",
    "S9": "s9_adservice_currency_multifault.json",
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


def build_fault_log_chunks(scenarios: list[dict] = FAULT_SCENARIOS) -> list[Chunk]:
    """v1 default (FAULT_SCENARIOS, S1-S5) is unchanged. Pass FAULT_SCENARIOS_V2
    (S6-S10) to get the v2-only fault_log chunks -- see build_fault_log_chunks_v2()."""
    chunks = []
    for scenario in scenarios:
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


def build_fault_log_chunks_v2() -> list[Chunk]:
    """S6-S10 only (real injections, BEN-001) -- v2 corpus addition, v1 untouched."""
    return build_fault_log_chunks(FAULT_SCENARIOS_V2)


def build_control_log_chunks() -> list[Chunk]:
    """Healthy-system logs for S0a-S0d (BEN-003) -- v2 corpus addition.
    Distinct artifact_type ("healthy_log") so the RAG can tell a control's
    logs apart from an actual fault_log chunk at retrieval time."""
    chunks = []
    for scenario in CONTROL_SCENARIOS:
        sid  = scenario["scenario_id"]
        path = SCENARIOS_DIR / CONTROL_SCENARIO_FILENAMES[sid]
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else scenario

        log_text = "\n".join(data["observable_logs"])
        chunks.append(Chunk(
            id=f"healthy_log_{sid.lower()}",
            text=(
                f"Control {sid}: {data['scenario_name']}\n"
                f"System status: healthy, no fault injected.\n\n"
                f"Observed logs:\n{log_text}"
            ),
            metadata={
                "service": "all",
                "artifact_type": "healthy_log",
                "scenario_id": sid,
                "source": CONTROL_SCENARIO_FILENAMES[sid],
            },
        ))
    return chunks
