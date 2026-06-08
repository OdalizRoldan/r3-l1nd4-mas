// ============================================================
// Phase 1 Step 2 — K8s manifest enrichment
// Adds port, env_var, and DB relationships to the graph
// ============================================================

// --- Enrich CALLS edges with k8s metadata ---
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_SERVICE_ADDR", r.k8s_port = 3550;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "ShippingService"}) SET r.k8s_env_var = "SHIPPING_SERVICE_ADDR", r.k8s_port = 50051;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "PaymentService"}) SET r.k8s_env_var = "PAYMENT_SERVICE_ADDR", r.k8s_port = 50051;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "EmailService"}) SET r.k8s_env_var = "EMAIL_SERVICE_ADDR", r.k8s_port = 5000;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "CurrencyService"}) SET r.k8s_env_var = "CURRENCY_SERVICE_ADDR", r.k8s_port = 7000;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "CartService"}) SET r.k8s_env_var = "CART_SERVICE_ADDR", r.k8s_port = 7070;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_SERVICE_ADDR", r.k8s_port = 3550;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "CurrencyService"}) SET r.k8s_env_var = "CURRENCY_SERVICE_ADDR", r.k8s_port = 7000;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "CartService"}) SET r.k8s_env_var = "CART_SERVICE_ADDR", r.k8s_port = 7070;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "RecommendationService"}) SET r.k8s_env_var = "RECOMMENDATION_SERVICE_ADDR", r.k8s_port = 8080;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "ShippingService"}) SET r.k8s_env_var = "SHIPPING_SERVICE_ADDR", r.k8s_port = 50051;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "CheckoutService"}) SET r.k8s_env_var = "CHECKOUT_SERVICE_ADDR", r.k8s_port = 5050;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "AdService"}) SET r.k8s_env_var = "AD_SERVICE_ADDR", r.k8s_port = 9555;
MATCH (a {name: "RecommendationService"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_SERVICE_ADDR", r.k8s_port = 3550;

// --- USES_DB edges (Redis, PostgreSQL) ---
MATCH (s {name: "CartService"}), (db:Database {engine: "Redis"}) MERGE (s)-[:USES_DB {env_var: "REDIS_ADDR", port: 6379}]->(db);
MATCH (s {name: "CheckoutService"}), (db:Database {engine: "PostgreSQL"}) MERGE (s)-[:USES_DB {env_var: "DB_HOST", port: 0}]->(db);