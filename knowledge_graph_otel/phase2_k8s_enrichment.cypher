// ============================================================
// Phase 1 Step 2 — K8s manifest enrichment
// Adds port, env_var, and DB relationships to the graph
// ============================================================

// --- Enrich CALLS edges with k8s metadata ---
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "CartService"}) SET r.k8s_env_var = "CART_ADDR", r.k8s_port = 8080;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "CurrencyService"}) SET r.k8s_env_var = "CURRENCY_ADDR", r.k8s_port = 8080;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "EmailService"}) SET r.k8s_env_var = "EMAIL_ADDR", r.k8s_port = 8080;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "PaymentService"}) SET r.k8s_env_var = "PAYMENT_ADDR", r.k8s_port = 8080;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_ADDR", r.k8s_port = 8080;
MATCH (a {name: "CheckoutService"})-[r:CALLS]->(b {name: "ShippingService"}) SET r.k8s_env_var = "SHIPPING_ADDR", r.k8s_port = 8080;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "AdService"}) SET r.k8s_env_var = "AD_ADDR", r.k8s_port = 8080;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "CartService"}) SET r.k8s_env_var = "CART_ADDR", r.k8s_port = 8080;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "CheckoutService"}) SET r.k8s_env_var = "CHECKOUT_ADDR", r.k8s_port = 8080;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "CurrencyService"}) SET r.k8s_env_var = "CURRENCY_ADDR", r.k8s_port = 8080;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_ADDR", r.k8s_port = 8080;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "RecommendationService"}) SET r.k8s_env_var = "RECOMMENDATION_ADDR", r.k8s_port = 8080;
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "ShippingService"}) SET r.k8s_env_var = "SHIPPING_ADDR", r.k8s_port = 8080;
MATCH (a {name: "RecommendationService"})-[r:CALLS]->(b {name: "ProductCatalogService"}) SET r.k8s_env_var = "PRODUCT_CATALOG_ADDR", r.k8s_port = 8080;
MATCH (a {name: "ShippingService"})-[r:CALLS]->(b {name: "Quote"}) SET r.k8s_env_var = "QUOTE_ADDR", r.k8s_port = 8080;

// --- USES_DB edges (Redis, PostgreSQL) ---
MATCH (s {name: "Accounting"}), (db:Database {engine: "PostgreSQL"}) MERGE (s)-[:USES_DB {env_var: "DB_CONNECTION_STRING", port: 0}]->(db);
MATCH (s {name: "CartService"}), (db:Database {engine: "Redis"}) MERGE (s)-[:USES_DB {env_var: "VALKEY_ADDR", port: 6379}]->(db);
MATCH (s {name: "ProductCatalogService"}), (db:Database {engine: "PostgreSQL"}) MERGE (s)-[:USES_DB {env_var: "DB_CONNECTION_STRING", port: 0}]->(db);