"""Hardcoded chunks: DB schemas + topology analysis (static knowledge)."""

from .chunk import Chunk

_DB_SCHEMA_CHUNKS = [
    Chunk(
        id="db_redis_cart",
        text=(
            "Redis session store: redis-cart\n"
            "Connected from: cartservice (env var REDIS_ADDR=redis-cart:6379)\n"
            "Port: 6379\n"
            "Key pattern: cart:{user_id}\n"
            "Value: serialized protobuf Cart message → CartItem list (product_id, quantity)\n"
            "If redis-cart is unavailable:\n"
            "  - cartservice.GetCart() fails with Unavailable\n"
            "  - Frontend /cart returns HTTP 500\n"
            "  - CheckoutService.PlaceOrder aborts (cannot retrieve cart items)"
        ),
        metadata={"service": "cartservice", "artifact_type": "db_schema", "db_type": "redis"},
    ),
    Chunk(
        id="db_postgres_checkout",
        text=(
            "PostgreSQL database: checkout_transactions (host: postgres-checkout:5432)\n"
            "Connected from: checkoutservice (env vars DB_HOST, DB_PORT, DB_NAME)\n"
            "Owner service: checkoutservice\n"
            "Tables: orders, order_items\n"
            "If postgres-checkout crashes: checkoutservice cannot persist orders → PlaceOrder fails."
        ),
        metadata={"service": "checkoutservice", "artifact_type": "db_schema", "db_type": "postgres"},
    ),
    Chunk(
        id="db_postgres_orders",
        text=(
            "PostgreSQL table: orders (database checkout_transactions, owner checkoutservice)\n"
            "Columns:\n"
            "  order_id (uuid PK), user_id (text), transaction_id (text),\n"
            "  total_price (numeric), currency (text), created_at (timestamp)\n"
            "The transaction_id column stores the ChargeResponse.transaction_id\n"
            "returned by the PaymentService.Charge RPC call during checkout."
        ),
        metadata={"service": "checkoutservice", "artifact_type": "db_schema", "db_type": "postgres",
                  "table": "orders"},
    ),
    Chunk(
        id="db_postgres_order_items",
        text=(
            "PostgreSQL table: order_items (database checkout_transactions, owner checkoutservice)\n"
            "Columns:\n"
            "  id (serial PK), order_id (uuid FK→orders), product_id (text),\n"
            "  quantity (int), unit_price (numeric)\n"
            "One row per line item of an order; order_id references orders.order_id."
        ),
        metadata={"service": "checkoutservice", "artifact_type": "db_schema", "db_type": "postgres",
                  "table": "order_items"},
    ),
    Chunk(
        id="db_json_productcatalog",
        text=(
            "JSON file store: products.json (in-container, productcatalogservice)\n"
            "Owner service: productcatalogservice\n"
            "Loaded at startup as static catalog data.\n"
            "Product fields (from proto): id, name, description, picture, price_usd (Money), categories\n"
            "Services that call productcatalogservice:\n"
            "  - frontend (via PRODUCT_CATALOG_SERVICE_ADDR env var, port 3550)\n"
            "  - checkoutservice (PRODUCT_CATALOG_SERVICE_ADDR)\n"
            "  - recommendationservice (PRODUCT_CATALOG_SERVICE_ADDR)\n"
            "fan-in = 3 (highest in the cluster)\n"
            "If productcatalogservice is overloaded/down: frontend, checkoutservice,\n"
            "and recommendationservice all degrade simultaneously."
        ),
        metadata={"service": "productcatalogservice", "artifact_type": "db_schema", "db_type": "json_file"},
    ),
]

_TOPOLOGY_CHUNKS = [
    Chunk(
        id="topology_call_graph",
        text=(
            "Service call graph (derived from Kubernetes manifest env vars):\n\n"
            "frontend (HTTP:8080) calls:\n"
            "  - adservice:9555              (AD_SERVICE_ADDR)\n"
            "  - cartservice:7070            (CART_SERVICE_ADDR)\n"
            "  - checkoutservice:5050        (CHECKOUT_SERVICE_ADDR)\n"
            "  - currencyservice:7000        (CURRENCY_SERVICE_ADDR)\n"
            "  - productcatalogservice:3550  (PRODUCT_CATALOG_SERVICE_ADDR)\n"
            "  - recommendationservice:8080  (RECOMMENDATION_SERVICE_ADDR)\n"
            "  - shippingservice:50051       (SHIPPING_SERVICE_ADDR)\n\n"
            "checkoutservice (gRPC:5050) calls:\n"
            "  - cartservice:7070            (CART_SERVICE_ADDR)\n"
            "  - currencyservice:7000        (CURRENCY_SERVICE_ADDR)\n"
            "  - emailservice:5000           (EMAIL_SERVICE_ADDR)\n"
            "  - paymentservice:50051        (PAYMENT_SERVICE_ADDR)\n"
            "  - productcatalogservice:3550  (PRODUCT_CATALOG_SERVICE_ADDR)\n"
            "  - shippingservice:50051       (SHIPPING_SERVICE_ADDR)\n\n"
            "recommendationservice (gRPC:8080) calls:\n"
            "  - productcatalogservice:3550  (PRODUCT_CATALOG_SERVICE_ADDR)\n\n"
            "Leaf services (not called by other application services):\n"
            "  adservice, emailservice, paymentservice, shippingservice, currencyservice"
        ),
        metadata={"service": "all", "artifact_type": "topology", "source": "k8s_manifests"},
    ),
    Chunk(
        id="topology_criticality",
        text=(
            "Service criticality by fan-in (number of callers):\n\n"
            "productcatalogservice  fan-in=3  callers: frontend, checkoutservice, recommendationservice\n"
            "cartservice            fan-in=2  callers: frontend, checkoutservice\n"
            "currencyservice        fan-in=2  callers: frontend, checkoutservice\n"
            "shippingservice        fan-in=2  callers: frontend, checkoutservice\n"
            "paymentservice         fan-in=1  callers: checkoutservice\n"
            "recommendationservice  fan-in=1  callers: frontend\n"
            "adservice              fan-in=1  callers: frontend  (non-critical leaf)\n"
            "emailservice           fan-in=1  callers: checkoutservice  (non-critical leaf)\n\n"
            "Most critical service: productcatalogservice (fan-in=3)\n"
            "  A failure in productcatalogservice simultaneously affects frontend,\n"
            "  checkoutservice, and recommendationservice.\n\n"
            "Least critical: adservice\n"
            "  Stateless leaf node. Frontend handles ad failures gracefully.\n"
            "  Zero cascade propagation when adservice is down."
        ),
        metadata={"service": "all", "artifact_type": "topology", "source": "k8s_manifests"},
    ),
    Chunk(
        id="topology_checkout_flow",
        text=(
            "Checkout flow call chain (PlaceOrder path):\n\n"
            "Frontend → CheckoutService.PlaceOrder\n"
            "  CheckoutService calls in sequence:\n"
            "  1. CartService.GetCart         — retrieve cart items\n"
            "  2. ProductCatalogService.GetProduct  — get product details for each item\n"
            "  3. CurrencyService.Convert     — convert prices to user currency\n"
            "  4. ShippingService.GetQuote    — get shipping cost\n"
            "  5. PaymentService.Charge       — charge credit card → returns transaction_id\n"
            "  6. ShippingService.ShipOrder   — dispatch shipment → returns tracking_id\n"
            "  7. EmailService.SendOrderConfirmation — send receipt email\n"
            "  8. postgres-checkout INSERT    — persist order record with transaction_id\n\n"
            "Blast radius of PaymentService failure:\n"
            "  CheckoutService.PlaceOrder aborts at step 5.\n"
            "  Frontend returns HTTP 500 on /cart/checkout.\n"
            "  Cart browsing (/cart) still works — not affected.\n"
            "  Product listing (/) still works — not affected."
        ),
        metadata={"service": "all", "artifact_type": "topology", "source": "static_knowledge"},
    ),
    Chunk(
        id="topology_adservice_leaf",
        text=(
            "AdService — stateless leaf node analysis:\n\n"
            "adservice (gRPC:9555) serves contextual ads via GetAds(AdRequest) → AdResponse.\n"
            "  AdRequest fields: context_keys (repeated string)\n"
            "  AdResponse fields: ads (repeated Ad)\n"
            "  Ad fields: redirect_url (string), text (string)\n\n"
            "Callers: frontend only (AD_SERVICE_ADDR=adservice:9555)\n"
            "Callees: none (leaf node)\n"
            "Persistence: none (stateless — no database, no Redis, no file store)\n\n"
            "Frontend behavior when adservice is down:\n"
            "  Frontend catches the Unavailable error and renders the page with empty ads.\n"
            "  All other functionality (cart, checkout, catalog) continues normally.\n"
            "  No cascade propagation. Blast radius = zero application services."
        ),
        metadata={"service": "adservice", "artifact_type": "topology", "source": "static_knowledge"},
    ),
]


def build_db_schema_chunks() -> list[Chunk]:
    return list(_DB_SCHEMA_CHUNKS)


def build_topology_chunks() -> list[Chunk]:
    return list(_TOPOLOGY_CHUNKS)
