// ============================================================
// Phase 1 Step 3 — Database Schema Enrichment
// Adds schema nodes to existing Database nodes in the graph
// ============================================================

// --- PostgreSQL: SchemaTable and SchemaColumn nodes ---
// Certainty: live | Database: astronomy_db

MERGE (t_accounting_order:SchemaTable {name: "accounting.order", database: "astronomy_db", certainty: "live"});
MATCH (db:Database {engine: "PostgreSQL"}), (t_accounting_order:SchemaTable {name: "accounting.order"}) MERGE (db)-[:HAS_TABLE]->(t_accounting_order);
MERGE (c_accounting_order_order_id:SchemaColumn {name: "order_id", data_type: "TEXT", nullable: false, is_primary_key: true, is_foreign_key: false, table: "accounting.order"});
MATCH (t_accounting_order:SchemaTable {name: "accounting.order"}), (c_accounting_order_order_id:SchemaColumn {name: "order_id", table: "accounting.order"}) MERGE (t_accounting_order)-[:HAS_COLUMN]->(c_accounting_order_order_id);

MERGE (t_accounting_orderitem:SchemaTable {name: "accounting.orderitem", database: "astronomy_db", certainty: "live"});
MATCH (db:Database {engine: "PostgreSQL"}), (t_accounting_orderitem:SchemaTable {name: "accounting.orderitem"}) MERGE (db)-[:HAS_TABLE]->(t_accounting_orderitem);
MERGE (c_accounting_orderitem_item_cost_currency_code:SchemaColumn {name: "item_cost_currency_code", data_type: "TEXT", nullable: false, is_primary_key: false, is_foreign_key: false, table: "accounting.orderitem"});
MATCH (t_accounting_orderitem:SchemaTable {name: "accounting.orderitem"}), (c_accounting_orderitem_item_cost_currency_code:SchemaColumn {name: "item_cost_currency_code", table: "accounting.orderitem"}) MERGE (t_accounting_orderitem)-[:HAS_COLUMN]->(c_accounting_orderitem_item_cost_currency_code);
MERGE (c_accounting_orderitem_item_cost_units:SchemaColumn {name: "item_cost_units", data_type: "BIGINT", nullable: false, is_primary_key: false, is_foreign_key: false, table: "accounting.orderitem"});
MATCH (t_accounting_orderitem:SchemaTable {name: "accounting.orderitem"}), (c_accounting_orderitem_item_cost_units:SchemaColumn {name: "item_cost_units", table: "accounting.orderitem"}) MERGE (t_accounting_orderitem)-[:HAS_COLUMN]->(c_accounting_orderitem_item_cost_units);
MERGE (c_accounting_orderitem_item_cost_nanos:SchemaColumn {name: "item_cost_nanos", data_type: "INTEGER", nullable: false, is_primary_key: false, is_foreign_key: false, table: "accounting.orderitem"});
MATCH (t_accounting_orderitem:SchemaTable {name: "accounting.orderitem"}), (c_accounting_orderitem_item_cost_nanos:SchemaColumn {name: "item_cost_nanos", table: "accounting.orderitem"}) MERGE (t_accounting_orderitem)-[:HAS_COLUMN]->(c_accounting_orderitem_item_cost_nanos);
MERGE (c_accounting_orderitem_product_id:SchemaColumn {name: "product_id", data_type: "TEXT", nullable: false, is_primary_key: true, is_foreign_key: false, table: "accounting.orderitem"});
MATCH (t_accounting_orderitem:SchemaTable {name: "accounting.orderitem"}), (c_accounting_orderitem_product_id:SchemaColumn {name: "product_id", table: "accounting.orderitem"}) MERGE (t_accounting_orderitem)-[:HAS_COLUMN]->(c_accounting_orderitem_product_id);
MERGE (c_accounting_orderitem_quantity:SchemaColumn {name: "quantity", data_type: "INTEGER", nullable: false, is_primary_key: false, is_foreign_key: false, table: "accounting.orderitem"});
MATCH (t_accounting_orderitem:SchemaTable {name: "accounting.orderitem"}), (c_accounting_orderitem_quantity:SchemaColumn {name: "quantity", table: "accounting.orderitem"}) MERGE (t_accounting_orderitem)-[:HAS_COLUMN]->(c_accounting_orderitem_quantity);
MERGE (c_accounting_orderitem_order_id:SchemaColumn {name: "order_id", data_type: "TEXT", nullable: false, is_primary_key: true, is_foreign_key: true, references: "order.order_id", table: "accounting.orderitem"});
MATCH (t_accounting_orderitem:SchemaTable {name: "accounting.orderitem"}), (c_accounting_orderitem_order_id:SchemaColumn {name: "order_id", table: "accounting.orderitem"}) MERGE (t_accounting_orderitem)-[:HAS_COLUMN]->(c_accounting_orderitem_order_id);

MERGE (t_accounting_shipping:SchemaTable {name: "accounting.shipping", database: "astronomy_db", certainty: "live"});
MATCH (db:Database {engine: "PostgreSQL"}), (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}) MERGE (db)-[:HAS_TABLE]->(t_accounting_shipping);
MERGE (c_accounting_shipping_shipping_tracking_id:SchemaColumn {name: "shipping_tracking_id", data_type: "TEXT", nullable: false, is_primary_key: true, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_shipping_tracking_id:SchemaColumn {name: "shipping_tracking_id", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_shipping_tracking_id);
MERGE (c_accounting_shipping_shipping_cost_currency_code:SchemaColumn {name: "shipping_cost_currency_code", data_type: "TEXT", nullable: false, is_primary_key: false, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_shipping_cost_currency_code:SchemaColumn {name: "shipping_cost_currency_code", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_shipping_cost_currency_code);
MERGE (c_accounting_shipping_shipping_cost_units:SchemaColumn {name: "shipping_cost_units", data_type: "BIGINT", nullable: false, is_primary_key: false, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_shipping_cost_units:SchemaColumn {name: "shipping_cost_units", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_shipping_cost_units);
MERGE (c_accounting_shipping_shipping_cost_nanos:SchemaColumn {name: "shipping_cost_nanos", data_type: "INTEGER", nullable: false, is_primary_key: false, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_shipping_cost_nanos:SchemaColumn {name: "shipping_cost_nanos", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_shipping_cost_nanos);
MERGE (c_accounting_shipping_street_address:SchemaColumn {name: "street_address", data_type: "TEXT", nullable: true, is_primary_key: false, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_street_address:SchemaColumn {name: "street_address", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_street_address);
MERGE (c_accounting_shipping_city:SchemaColumn {name: "city", data_type: "TEXT", nullable: true, is_primary_key: false, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_city:SchemaColumn {name: "city", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_city);
MERGE (c_accounting_shipping_state:SchemaColumn {name: "state", data_type: "TEXT", nullable: true, is_primary_key: false, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_state:SchemaColumn {name: "state", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_state);
MERGE (c_accounting_shipping_country:SchemaColumn {name: "country", data_type: "TEXT", nullable: true, is_primary_key: false, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_country:SchemaColumn {name: "country", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_country);
MERGE (c_accounting_shipping_zip_code:SchemaColumn {name: "zip_code", data_type: "TEXT", nullable: true, is_primary_key: false, is_foreign_key: false, table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_zip_code:SchemaColumn {name: "zip_code", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_zip_code);
MERGE (c_accounting_shipping_order_id:SchemaColumn {name: "order_id", data_type: "TEXT", nullable: false, is_primary_key: false, is_foreign_key: true, references: "order.order_id", table: "accounting.shipping"});
MATCH (t_accounting_shipping:SchemaTable {name: "accounting.shipping"}), (c_accounting_shipping_order_id:SchemaColumn {name: "order_id", table: "accounting.shipping"}) MERGE (t_accounting_shipping)-[:HAS_COLUMN]->(c_accounting_shipping_order_id);

MERGE (t_catalog_products:SchemaTable {name: "catalog.products", database: "astronomy_db", certainty: "live"});
MATCH (db:Database {engine: "PostgreSQL"}), (t_catalog_products:SchemaTable {name: "catalog.products"}) MERGE (db)-[:HAS_TABLE]->(t_catalog_products);
MERGE (c_catalog_products_id:SchemaColumn {name: "id", data_type: "TEXT", nullable: false, is_primary_key: true, is_foreign_key: false, table: "catalog.products"});
MATCH (t_catalog_products:SchemaTable {name: "catalog.products"}), (c_catalog_products_id:SchemaColumn {name: "id", table: "catalog.products"}) MERGE (t_catalog_products)-[:HAS_COLUMN]->(c_catalog_products_id);
MERGE (c_catalog_products_name:SchemaColumn {name: "name", data_type: "TEXT", nullable: false, is_primary_key: false, is_foreign_key: false, table: "catalog.products"});
MATCH (t_catalog_products:SchemaTable {name: "catalog.products"}), (c_catalog_products_name:SchemaColumn {name: "name", table: "catalog.products"}) MERGE (t_catalog_products)-[:HAS_COLUMN]->(c_catalog_products_name);
MERGE (c_catalog_products_description:SchemaColumn {name: "description", data_type: "TEXT", nullable: true, is_primary_key: false, is_foreign_key: false, table: "catalog.products"});
MATCH (t_catalog_products:SchemaTable {name: "catalog.products"}), (c_catalog_products_description:SchemaColumn {name: "description", table: "catalog.products"}) MERGE (t_catalog_products)-[:HAS_COLUMN]->(c_catalog_products_description);
MERGE (c_catalog_products_picture:SchemaColumn {name: "picture", data_type: "TEXT", nullable: true, is_primary_key: false, is_foreign_key: false, table: "catalog.products"});
MATCH (t_catalog_products:SchemaTable {name: "catalog.products"}), (c_catalog_products_picture:SchemaColumn {name: "picture", table: "catalog.products"}) MERGE (t_catalog_products)-[:HAS_COLUMN]->(c_catalog_products_picture);
MERGE (c_catalog_products_price_currency_code:SchemaColumn {name: "price_currency_code", data_type: "TEXT", nullable: false, is_primary_key: false, is_foreign_key: false, table: "catalog.products"});
MATCH (t_catalog_products:SchemaTable {name: "catalog.products"}), (c_catalog_products_price_currency_code:SchemaColumn {name: "price_currency_code", table: "catalog.products"}) MERGE (t_catalog_products)-[:HAS_COLUMN]->(c_catalog_products_price_currency_code);
MERGE (c_catalog_products_price_units:SchemaColumn {name: "price_units", data_type: "BIGINT", nullable: false, is_primary_key: false, is_foreign_key: false, table: "catalog.products"});
MATCH (t_catalog_products:SchemaTable {name: "catalog.products"}), (c_catalog_products_price_units:SchemaColumn {name: "price_units", table: "catalog.products"}) MERGE (t_catalog_products)-[:HAS_COLUMN]->(c_catalog_products_price_units);
MERGE (c_catalog_products_price_nanos:SchemaColumn {name: "price_nanos", data_type: "INTEGER", nullable: false, is_primary_key: false, is_foreign_key: false, table: "catalog.products"});
MATCH (t_catalog_products:SchemaTable {name: "catalog.products"}), (c_catalog_products_price_nanos:SchemaColumn {name: "price_nanos", table: "catalog.products"}) MERGE (t_catalog_products)-[:HAS_COLUMN]->(c_catalog_products_price_nanos);
MERGE (c_catalog_products_categories:SchemaColumn {name: "categories", data_type: "TEXT", nullable: true, is_primary_key: false, is_foreign_key: false, table: "catalog.products"});
MATCH (t_catalog_products:SchemaTable {name: "catalog.products"}), (c_catalog_products_categories:SchemaColumn {name: "categories", table: "catalog.products"}) MERGE (t_catalog_products)-[:HAS_COLUMN]->(c_catalog_products_categories);

// --- Redis: RedisKeyPattern node ---
// Certainty: inferred

MERGE (rk:RedisKeyPattern {pattern: "<user_id>", key_type: "hash", value_encoding: "protobuf", value_proto_type: "oteldemo.Cart", ttl: "none", certainty: "inferred"});
MATCH (db:Database {engine: "Redis"}), (rk:RedisKeyPattern {pattern: "<user_id>"}) MERGE (db)-[:HAS_SCHEMA]->(rk);
MERGE (rf_cart:SchemaField {name: "cart", json_type: "protobuf", proto_type: "bytes", note: "campo del hash (CartFieldName); Cart serializado con ToByteArray()"});
MATCH (rk:RedisKeyPattern {pattern: "<user_id>"}), (rf_cart:SchemaField {name: "cart"}) MERGE (rk)-[:HAS_FIELD]->(rf_cart);

