// ============================================================
// Phase 1 Step 2 — K8s manifest enrichment
// Adds port, env_var, and DB relationships to the graph
// ============================================================

// --- Enrich CALLS edges with k8s metadata ---
MATCH (a {name: "OrderGateway"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_SERVICE_ADDR", r.k8s_port = 3550;
MATCH (a {name: "OrderGateway"})-[r:CALLS]->(b {name: "DispatchService"}) SET r.k8s_env_var = "SHIPPING_SERVICE_ADDR", r.k8s_port = 50051;
MATCH (a {name: "OrderGateway"})-[r:CALLS]->(b {name: "PaymentService"}) SET r.k8s_env_var = "PAYMENT_SERVICE_ADDR", r.k8s_port = 50051;
MATCH (a {name: "OrderGateway"})-[r:CALLS]->(b {name: "NotifyService"}) SET r.k8s_env_var = "EMAIL_SERVICE_ADDR", r.k8s_port = 5000;
MATCH (a {name: "OrderGateway"})-[r:CALLS]->(b {name: "ExchangeCore"}) SET r.k8s_env_var = "CURRENCY_SERVICE_ADDR", r.k8s_port = 7000;
MATCH (a {name: "OrderGateway"})-[r:CALLS]->(b {name: "LedgerHub"}) SET r.k8s_env_var = "CART_SERVICE_ADDR", r.k8s_port = 7070;
MATCH (a {name: "WebEdge"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_SERVICE_ADDR", r.k8s_port = 3550;
MATCH (a {name: "WebEdge"})-[r:CALLS]->(b {name: "ExchangeCore"}) SET r.k8s_env_var = "CURRENCY_SERVICE_ADDR", r.k8s_port = 7000;
MATCH (a {name: "WebEdge"})-[r:CALLS]->(b {name: "LedgerHub"}) SET r.k8s_env_var = "CART_SERVICE_ADDR", r.k8s_port = 7070;
MATCH (a {name: "WebEdge"})-[r:CALLS]->(b {name: "InsightEngine"}) SET r.k8s_env_var = "RECOMMENDATION_SERVICE_ADDR", r.k8s_port = 8080;
MATCH (a {name: "WebEdge"})-[r:CALLS]->(b {name: "DispatchService"}) SET r.k8s_env_var = "SHIPPING_SERVICE_ADDR", r.k8s_port = 50051;
MATCH (a {name: "WebEdge"})-[r:CALLS]->(b {name: "OrderGateway"}) SET r.k8s_env_var = "CHECKOUT_SERVICE_ADDR", r.k8s_port = 5050;
MATCH (a {name: "WebEdge"})-[r:CALLS]->(b {name: "PromoService"}) SET r.k8s_env_var = "AD_SERVICE_ADDR", r.k8s_port = 9555;
MATCH (a {name: "InsightEngine"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_SERVICE_ADDR", r.k8s_port = 3550;

// --- USES_DB edges (Redis, PostgreSQL) ---
MATCH (s {name: "LedgerHub"}), (db:Database {engine: "Redis"}) MERGE (s)-[:USES_DB {env_var: "REDIS_ADDR", port: 6379}]->(db);
MATCH (s {name: "OrderGateway"}), (db:Database {engine: "PostgreSQL"}) MERGE (s)-[:USES_DB {env_var: "DB_HOST", port: 0}]->(db);