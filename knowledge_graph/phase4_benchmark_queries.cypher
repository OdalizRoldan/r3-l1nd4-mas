// ============================================================
// Phase 1 - Step 4: Benchmark Queries — SRE Reasoning Validation
// ============================================================
// Propósito: Verificar que el Knowledge Graph puede responder
// preguntas de razonamiento SRE de forma determinista.
// Estas mismas preguntas se usarán en el Objetivo 2 para medir
// la tasa de alucinación del baseline RAG.
//
// Cómo usar: pega cada query en Memgraph Lab (localhost:3000)
// una a la vez. Cada query está separada por una línea de comentario.
// ============================================================


// ------------------------------------------------------------
// Q1 — BLAST RADIUS
// Pregunta: Si CartService falla, ¿qué servicios pierden funcionalidad?
// Tipo de razonamiento: dependencia directa (1 salto)
// Resultado esperado: Frontend, CheckoutService
// ------------------------------------------------------------

MATCH (victim)-[:CALLS]->(cart {name: "CartService"})
RETURN victim.name AS servicio_afectado
ORDER BY servicio_afectado;


// ------------------------------------------------------------
// Q2 — CALL CHAIN
// Pregunta: ¿Cuáles son todas las cadenas de llamada que
// originan en Frontend y terminan en un servicio hoja (sin salidas)?
// Tipo de razonamiento: traversal multi-salto (hasta 3 saltos)
// Resultado esperado: rutas completas Frontend → ... → leaf
// ------------------------------------------------------------

MATCH path = (fe {name: "Frontend"})-[:CALLS*1..3]->(leaf)
WHERE NOT (leaf)-[:CALLS]->()
RETURN [n IN nodes(path) | n.name] AS cadena,
       length(path) AS saltos
ORDER BY saltos DESC, cadena;


// ------------------------------------------------------------
// Q3 — TRAZABILIDAD CROSS-DB
// Pregunta: ¿Qué columna de PostgreSQL almacena el ID de la
// transacción de pago y qué servicio RPC la produce?
// Tipo de razonamiento: multi-salto entre capas (Service → DB → Schema)
// Resultado esperado: CheckoutService, tabla orders, columna transaction_id,
//                    producida por PaymentService.Charge
// ------------------------------------------------------------

MATCH (svc)-[:OWNS_DB|USES_DB]->(db:Database {engine: "PostgreSQL"})
MATCH (db)-[:HAS_TABLE]->(t:SchemaTable)
MATCH (t)-[:HAS_COLUMN]->(col:SchemaColumn {name: "transaction_id"})
MATCH (pay {name: "PaymentService"})-[:EXPOSES]->(m:RpcMethod {name: "Charge"})
RETURN svc.name        AS servicio_owner,
       t.name          AS tabla,
       col.name        AS columna,
       col.data_type   AS tipo,
       col.note        AS origen_en_codigo,
       "PaymentService.Charge" AS rpc_que_produce_el_valor;


// ------------------------------------------------------------
// Q4 — FAILURE DOMAIN DE REDIS
// Pregunta: Si Redis falla, ¿qué campos del carrito se pierden
// y qué servicios quedan sin esa información?
// Tipo de razonamiento: DB → schema → servicios dependientes
// Resultado esperado: CartService pierde user_id + items (product_id, quantity)
// ------------------------------------------------------------

MATCH (db:Database {engine: "Redis"})-[:HAS_SCHEMA]->(kp:RedisKeyPattern)
MATCH (kp)-[:HAS_FIELD]->(field:SchemaField)
MATCH (svc)-[:USES_DB]->(db)
RETURN svc.name              AS servicio_afectado,
       kp.pattern            AS key_pattern,
       kp.value_proto_type   AS tipo_valor,
       collect(field.name)   AS campos_perdidos;


// ------------------------------------------------------------
// Q5 — PROFUNDIDAD DE DEPENDENCIA
// Pregunta: ¿Cuántos saltos separan a Frontend de PaymentService
// en el camino más corto?
// Tipo de razonamiento: shortest path
// Resultado esperado: 2 saltos (Frontend → CheckoutService → PaymentService)
// ------------------------------------------------------------

MATCH path = shortestPath(
    (fe {name: "Frontend"})-[:CALLS*]->(pay {name: "PaymentService"})
)
RETURN length(path)                     AS saltos,
       [n IN nodes(path) | n.name]      AS ruta;


// ------------------------------------------------------------
// Q6 — SERVICIO MÁS CRÍTICO (fan-in)
// Pregunta: ¿Qué servicio tiene más servicios que dependen de él?
// El de mayor fan-in es el punto de falla más impactante.
// Tipo de razonamiento: agregación sobre aristas
// Resultado esperado: ProductCatalogService (3 callers) o CurrencyService
// ------------------------------------------------------------

MATCH (caller)-[:CALLS]->(svc)
WITH svc.name AS servicio, count(DISTINCT caller) AS dependientes
ORDER BY dependientes DESC
RETURN servicio, dependientes;


// ------------------------------------------------------------
// Q7 — BONUS: SERVICIOS SIN BASE DE DATOS
// Pregunta: ¿Qué servicios son completamente stateless?
// (no poseen ni usan ninguna DB)
// Tipo de razonamiento: negación de patrón
// Resultado esperado: Frontend, ShippingService, PaymentService,
//                    CurrencyService, EmailService, RecommendationService, AdService
// ------------------------------------------------------------

MATCH (svc)
WHERE NOT (svc)-[:OWNS_DB]->()
  AND NOT (svc)-[:USES_DB]->()
  AND EXISTS(svc.name)
  AND NOT svc:RpcMethod
  AND NOT svc:Database
  AND NOT svc:SchemaTable
  AND NOT svc:SchemaColumn
  AND NOT svc:RedisKeyPattern
  AND NOT svc:SchemaField
RETURN svc.name AS servicio_stateless
ORDER BY servicio_stateless;
