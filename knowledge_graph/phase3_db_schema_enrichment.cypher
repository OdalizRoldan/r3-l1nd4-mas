// ============================================================
// Phase 1 Step 3 — Database Schema Enrichment
// Adds schema nodes to existing Database nodes in the graph
// ============================================================

// --- PostgreSQL: SchemaTable and SchemaColumn nodes ---
// Certainty: inferred | Database: checkout_transactions

MERGE (t_orders:SchemaTable {name: "orders", database: "checkout_transactions", certainty: "inferred"});
MATCH (db:Database {engine: "PostgreSQL"}), (t_orders:SchemaTable {name: "orders"}) MERGE (db)-[:HAS_TABLE]->(t_orders);
MERGE (c_orders_order_id:SchemaColumn {name: "order_id", data_type: "UUID", nullable: false, is_primary_key: true, is_foreign_key: false, note: "uuid.NewUUID() from PlaceOrder", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_order_id:SchemaColumn {name: "order_id", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_order_id);
MERGE (c_orders_user_id:SchemaColumn {name: "user_id", data_type: "VARCHAR(128)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "req.UserId", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_user_id:SchemaColumn {name: "user_id", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_user_id);
MERGE (c_orders_email:SchemaColumn {name: "email", data_type: "VARCHAR(256)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "req.Email — used by sendOrderConfirmation", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_email:SchemaColumn {name: "email", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_email);
MERGE (c_orders_user_currency:SchemaColumn {name: "user_currency", data_type: "VARCHAR(3)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "req.UserCurrency — ISO-4217 code", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_user_currency:SchemaColumn {name: "user_currency", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_user_currency);
MERGE (c_orders_transaction_id:SchemaColumn {name: "transaction_id", data_type: "VARCHAR(128)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "PaymentService.Charge response — txID", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_transaction_id:SchemaColumn {name: "transaction_id", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_transaction_id);
MERGE (c_orders_shipping_tracking_id:SchemaColumn {name: "shipping_tracking_id", data_type: "VARCHAR(128)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "ShippingService.ShipOrder response", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_shipping_tracking_id:SchemaColumn {name: "shipping_tracking_id", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_shipping_tracking_id);
MERGE (c_orders_total_currency_code:SchemaColumn {name: "total_currency_code", data_type: "VARCHAR(3)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "pb.Money.CurrencyCode of total", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_total_currency_code:SchemaColumn {name: "total_currency_code", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_total_currency_code);
MERGE (c_orders_total_units:SchemaColumn {name: "total_units", data_type: "BIGINT", nullable: false, is_primary_key: false, is_foreign_key: false, note: "pb.Money.Units of total — whole amount", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_total_units:SchemaColumn {name: "total_units", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_total_units);
MERGE (c_orders_total_nanos:SchemaColumn {name: "total_nanos", data_type: "INTEGER", nullable: false, is_primary_key: false, is_foreign_key: false, note: "pb.Money.Nanos of total — fractional part", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_total_nanos:SchemaColumn {name: "total_nanos", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_total_nanos);
MERGE (c_orders_shipping_currency_code:SchemaColumn {name: "shipping_currency_code", data_type: "VARCHAR(3)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "shippingCostLocalized.CurrencyCode", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_shipping_currency_code:SchemaColumn {name: "shipping_currency_code", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_shipping_currency_code);
MERGE (c_orders_shipping_units:SchemaColumn {name: "shipping_units", data_type: "BIGINT", nullable: false, is_primary_key: false, is_foreign_key: false, note: "shippingCostLocalized.Units", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_shipping_units:SchemaColumn {name: "shipping_units", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_shipping_units);
MERGE (c_orders_shipping_nanos:SchemaColumn {name: "shipping_nanos", data_type: "INTEGER", nullable: false, is_primary_key: false, is_foreign_key: false, note: "shippingCostLocalized.Nanos", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_shipping_nanos:SchemaColumn {name: "shipping_nanos", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_shipping_nanos);
MERGE (c_orders_created_at:SchemaColumn {name: "created_at", data_type: "TIMESTAMPTZ", nullable: false, is_primary_key: false, is_foreign_key: false, note: "order creation timestamp", table: "orders"});
MATCH (t_orders:SchemaTable {name: "orders"}), (c_orders_created_at:SchemaColumn {name: "created_at", table: "orders"}) MERGE (t_orders)-[:HAS_COLUMN]->(c_orders_created_at);

MERGE (t_order_items:SchemaTable {name: "order_items", database: "checkout_transactions", certainty: "inferred"});
MATCH (db:Database {engine: "PostgreSQL"}), (t_order_items:SchemaTable {name: "order_items"}) MERGE (db)-[:HAS_TABLE]->(t_order_items);
MERGE (c_order_items_id:SchemaColumn {name: "id", data_type: "BIGSERIAL", nullable: false, is_primary_key: true, is_foreign_key: false, table: "order_items"});
MATCH (t_order_items:SchemaTable {name: "order_items"}), (c_order_items_id:SchemaColumn {name: "id", table: "order_items"}) MERGE (t_order_items)-[:HAS_COLUMN]->(c_order_items_id);
MERGE (c_order_items_order_id:SchemaColumn {name: "order_id", data_type: "UUID", nullable: false, is_primary_key: false, is_foreign_key: true, references: "orders.order_id", note: "FK to orders", table: "order_items"});
MATCH (t_order_items:SchemaTable {name: "order_items"}), (c_order_items_order_id:SchemaColumn {name: "order_id", table: "order_items"}) MERGE (t_order_items)-[:HAS_COLUMN]->(c_order_items_order_id);
MERGE (c_order_items_product_id:SchemaColumn {name: "product_id", data_type: "VARCHAR(64)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "pb.CartItem.ProductId", table: "order_items"});
MATCH (t_order_items:SchemaTable {name: "order_items"}), (c_order_items_product_id:SchemaColumn {name: "product_id", table: "order_items"}) MERGE (t_order_items)-[:HAS_COLUMN]->(c_order_items_product_id);
MERGE (c_order_items_quantity:SchemaColumn {name: "quantity", data_type: "INTEGER", nullable: false, is_primary_key: false, is_foreign_key: false, note: "pb.CartItem.Quantity", table: "order_items"});
MATCH (t_order_items:SchemaTable {name: "order_items"}), (c_order_items_quantity:SchemaColumn {name: "quantity", table: "order_items"}) MERGE (t_order_items)-[:HAS_COLUMN]->(c_order_items_quantity);
MERGE (c_order_items_cost_currency_code:SchemaColumn {name: "cost_currency_code", data_type: "VARCHAR(3)", nullable: false, is_primary_key: false, is_foreign_key: false, note: "converted price currency — convertCurrency()", table: "order_items"});
MATCH (t_order_items:SchemaTable {name: "order_items"}), (c_order_items_cost_currency_code:SchemaColumn {name: "cost_currency_code", table: "order_items"}) MERGE (t_order_items)-[:HAS_COLUMN]->(c_order_items_cost_currency_code);
MERGE (c_order_items_cost_units:SchemaColumn {name: "cost_units", data_type: "BIGINT", nullable: false, is_primary_key: false, is_foreign_key: false, note: "pb.Money.Units of item price", table: "order_items"});
MATCH (t_order_items:SchemaTable {name: "order_items"}), (c_order_items_cost_units:SchemaColumn {name: "cost_units", table: "order_items"}) MERGE (t_order_items)-[:HAS_COLUMN]->(c_order_items_cost_units);
MERGE (c_order_items_cost_nanos:SchemaColumn {name: "cost_nanos", data_type: "INTEGER", nullable: false, is_primary_key: false, is_foreign_key: false, note: "pb.Money.Nanos of item price", table: "order_items"});
MATCH (t_order_items:SchemaTable {name: "order_items"}), (c_order_items_cost_nanos:SchemaColumn {name: "cost_nanos", table: "order_items"}) MERGE (t_order_items)-[:HAS_COLUMN]->(c_order_items_cost_nanos);

MERGE (t_shipping_addresses:SchemaTable {name: "shipping_addresses", database: "checkout_transactions", certainty: "inferred"});
MATCH (db:Database {engine: "PostgreSQL"}), (t_shipping_addresses:SchemaTable {name: "shipping_addresses"}) MERGE (db)-[:HAS_TABLE]->(t_shipping_addresses);
MERGE (c_shipping_addresses_id:SchemaColumn {name: "id", data_type: "BIGSERIAL", nullable: false, is_primary_key: true, is_foreign_key: false, table: "shipping_addresses"});
MATCH (t_shipping_addresses:SchemaTable {name: "shipping_addresses"}), (c_shipping_addresses_id:SchemaColumn {name: "id", table: "shipping_addresses"}) MERGE (t_shipping_addresses)-[:HAS_COLUMN]->(c_shipping_addresses_id);
MERGE (c_shipping_addresses_order_id:SchemaColumn {name: "order_id", data_type: "UUID", nullable: false, is_primary_key: false, is_foreign_key: true, references: "orders.order_id", note: "FK to orders", table: "shipping_addresses"});
MATCH (t_shipping_addresses:SchemaTable {name: "shipping_addresses"}), (c_shipping_addresses_order_id:SchemaColumn {name: "order_id", table: "shipping_addresses"}) MERGE (t_shipping_addresses)-[:HAS_COLUMN]->(c_shipping_addresses_order_id);
MERGE (c_shipping_addresses_street_address:SchemaColumn {name: "street_address", data_type: "VARCHAR(256)", nullable: true, is_primary_key: false, is_foreign_key: false, note: "pb.Address.StreetAddress", table: "shipping_addresses"});
MATCH (t_shipping_addresses:SchemaTable {name: "shipping_addresses"}), (c_shipping_addresses_street_address:SchemaColumn {name: "street_address", table: "shipping_addresses"}) MERGE (t_shipping_addresses)-[:HAS_COLUMN]->(c_shipping_addresses_street_address);
MERGE (c_shipping_addresses_city:SchemaColumn {name: "city", data_type: "VARCHAR(128)", nullable: true, is_primary_key: false, is_foreign_key: false, note: "pb.Address.City", table: "shipping_addresses"});
MATCH (t_shipping_addresses:SchemaTable {name: "shipping_addresses"}), (c_shipping_addresses_city:SchemaColumn {name: "city", table: "shipping_addresses"}) MERGE (t_shipping_addresses)-[:HAS_COLUMN]->(c_shipping_addresses_city);
MERGE (c_shipping_addresses_state:SchemaColumn {name: "state", data_type: "VARCHAR(128)", nullable: true, is_primary_key: false, is_foreign_key: false, note: "pb.Address.State", table: "shipping_addresses"});
MATCH (t_shipping_addresses:SchemaTable {name: "shipping_addresses"}), (c_shipping_addresses_state:SchemaColumn {name: "state", table: "shipping_addresses"}) MERGE (t_shipping_addresses)-[:HAS_COLUMN]->(c_shipping_addresses_state);
MERGE (c_shipping_addresses_country:SchemaColumn {name: "country", data_type: "VARCHAR(64)", nullable: true, is_primary_key: false, is_foreign_key: false, note: "pb.Address.Country", table: "shipping_addresses"});
MATCH (t_shipping_addresses:SchemaTable {name: "shipping_addresses"}), (c_shipping_addresses_country:SchemaColumn {name: "country", table: "shipping_addresses"}) MERGE (t_shipping_addresses)-[:HAS_COLUMN]->(c_shipping_addresses_country);
MERGE (c_shipping_addresses_zip_code:SchemaColumn {name: "zip_code", data_type: "VARCHAR(16)", nullable: true, is_primary_key: false, is_foreign_key: false, note: "pb.Address.ZipCode", table: "shipping_addresses"});
MATCH (t_shipping_addresses:SchemaTable {name: "shipping_addresses"}), (c_shipping_addresses_zip_code:SchemaColumn {name: "zip_code", table: "shipping_addresses"}) MERGE (t_shipping_addresses)-[:HAS_COLUMN]->(c_shipping_addresses_zip_code);

// --- Redis: RedisKeyPattern node ---
// Certainty: inferred

MERGE (rk:RedisKeyPattern {pattern: "<user_id>", key_type: "string", value_encoding: "protobuf", value_proto_type: "hipstershop.Cart", ttl: "none", certainty: "inferred"});
MATCH (db:Database {engine: "Redis"}), (rk:RedisKeyPattern {pattern: "<user_id>"}) MERGE (db)-[:HAS_SCHEMA]->(rk);
MERGE (rf_user_id:SchemaField {name: "user_id", json_type: "protobuf", proto_type: "string", note: "Cart owner"});
MATCH (rk:RedisKeyPattern {pattern: "<user_id>"}), (rf_user_id:SchemaField {name: "user_id"}) MERGE (rk)-[:HAS_FIELD]->(rf_user_id);
MERGE (rf_items:SchemaField {name: "items", json_type: "protobuf", proto_type: "repeated CartItem", note: ""});
MATCH (rk:RedisKeyPattern {pattern: "<user_id>"}), (rf_items:SchemaField {name: "items"}) MERGE (rk)-[:HAS_FIELD]->(rf_items);
MERGE (rf_items_product_id:SchemaField {name: "product_id", json_type: "protobuf", proto_type: "string", note: "ProductCatalogService id"});
MATCH (rf_items:SchemaField {name: "items"}), (rf_items_product_id:SchemaField {name: "product_id"}) MERGE (rf_items)-[:HAS_FIELD]->(rf_items_product_id);
MERGE (rf_items_quantity:SchemaField {name: "quantity", json_type: "protobuf", proto_type: "int32", note: "item count"});
MATCH (rf_items:SchemaField {name: "items"}), (rf_items_quantity:SchemaField {name: "quantity"}) MERGE (rf_items)-[:HAS_FIELD]->(rf_items_quantity);

// --- JSON: SchemaField nodes (products.json) ---
// Source: infrastructure\k8s-cluster\src\productcatalogservice\products.json | Records: 9

MERGE (:SchemaField {name: "products", json_type: "array", nullable: false, array_item_type: "object", child_fields: ["id", "name", "description", "picture", "priceUsd", "categories"]});
MATCH (pdb:Database {engine: "JSON"}), (cf:SchemaField {name: "products"}) MERGE (pdb)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "id", json_type: "string", nullable: false});
MATCH (pf:SchemaField {name: "products"}), (cf:SchemaField {name: "id"}) MERGE (pf)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "name", json_type: "string", nullable: false});
MATCH (pf:SchemaField {name: "products"}), (cf:SchemaField {name: "name"}) MERGE (pf)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "description", json_type: "string", nullable: false});
MATCH (pf:SchemaField {name: "products"}), (cf:SchemaField {name: "description"}) MERGE (pf)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "picture", json_type: "string", nullable: false});
MATCH (pf:SchemaField {name: "products"}), (cf:SchemaField {name: "picture"}) MERGE (pf)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "priceUsd", json_type: "object", nullable: false, child_fields: ["currencyCode", "units", "nanos"]});
MATCH (pf:SchemaField {name: "products"}), (cf:SchemaField {name: "priceUsd"}) MERGE (pf)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "currencyCode", json_type: "string", nullable: false});
MATCH (pf:SchemaField {name: "priceUsd"}), (cf:SchemaField {name: "currencyCode"}) MERGE (pf)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "units", json_type: "integer", nullable: false});
MATCH (pf:SchemaField {name: "priceUsd"}), (cf:SchemaField {name: "units"}) MERGE (pf)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "nanos", json_type: "integer", nullable: false});
MATCH (pf:SchemaField {name: "priceUsd"}), (cf:SchemaField {name: "nanos"}) MERGE (pf)-[:HAS_FIELD]->(cf);
MERGE (:SchemaField {name: "categories", json_type: "array", nullable: false, array_item_type: "string"});
MATCH (pf:SchemaField {name: "products"}), (cf:SchemaField {name: "categories"}) MERGE (pf)-[:HAS_FIELD]->(cf);
