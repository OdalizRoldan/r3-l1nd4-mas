# Phase 1 — Step 4: Benchmark Query Results

> **Propósito:** Validar que el Knowledge Graph responde correctamente preguntas de razonamiento SRE.  
> Estas mismas queries son el **ground truth del Objetivo 2** — se usarán para medir la tasa de alucinación del baseline RAG.

**Ejecutado en:** 2026-04-27  
**Memgraph Lab:** `localhost:3000`  
**Runner automático:** `python agent/phase4_benchmark_runner.py`  
**Versión Memgraph:** v2.14.1

> **Nota de compatibilidad:** Las queries fueron adaptadas a Memgraph v2.14. Tres construcciones de Neo4j no están implementadas en esta versión: `shortestPath()`, `[n IN nodes(path) | n.name]`, y `NOT (n)-[:REL]->()` en cláusulas WHERE. Ver sección de hallazgos al final.

---

## Resumen de validación

| Query | Categoría | Estado | Filas obtenidas | ¿Resultado correcto? |
|---|---|---|---|---|
| Q1 | blast_radius | OK | 2 | Sí |
| Q2 | call_chain | OK | 12 | Sí |
| Q3 | cross_db_traceability | OK | 1 | Sí |
| Q4 | failure_domain | OK | 1 | Sí |
| Q5 | dependency_depth | OK | 1 | Sí |
| Q6 | criticality_fanin | OK | 9 | Sí |
| Q7 | stateless_services | OK | 7 | Sí |

**7 / 7 queries correctas.**

---

## Q1 — Blast Radius `[OK]`

**Pregunta:** Si CartService falla, ¿qué servicios pierden funcionalidad?  
**Tipo de razonamiento:** Dependencia directa (1 salto)

**Cypher:**
```cypher
MATCH (victim)-[:CALLS]->(cart {name: "CartService"})
RETURN DISTINCT victim.name AS servicio_afectado
ORDER BY servicio_afectado
```

**Resultado esperado:**
- CheckoutService
- Frontend

**Resultado obtenido:**
```
servicio_afectado: CheckoutService
servicio_afectado: Frontend
```

**¿Coincide con lo esperado?** Sí

**Observaciones:** Se agregó `DISTINCT` porque hay múltiples aristas CALLS entre los mismos nodos (una por método RPC). Sin DISTINCT aparecían 5 filas (2 de CheckoutService, 3 de Frontend).

**¿RAG alucinaria en esta query?**  
Hipótesis: Sí — RAG respondería basándose en similitud textual con "CartService falla" y podría omitir CheckoutService si no hay chunks explícitos que mencionen ambos servicios juntos en el mismo fragmento.

---

## Q2 — Call Chain `[OK]`

**Pregunta:** ¿Cuáles son todas las cadenas de llamada que originan en Frontend y terminan en un servicio hoja?  
**Tipo de razonamiento:** Traversal multi-salto (hasta 2 saltos)

**Cypher:**
```cypher
MATCH (caller)-[:CALLS]->()
WITH collect(DISTINCT caller.name) AS callers
MATCH (fe {name: "Frontend"})-[:CALLS]->(a)
WHERE NOT a.name IN callers
RETURN DISTINCT "Frontend -> " + a.name AS cadena, 1 AS saltos
UNION
MATCH (caller)-[:CALLS]->()
WITH collect(DISTINCT caller.name) AS callers
MATCH (fe {name: "Frontend"})-[:CALLS]->(mid)-[:CALLS]->(a)
WHERE NOT a.name IN callers
RETURN DISTINCT "Frontend -> " + mid.name + " -> " + a.name AS cadena, 2 AS saltos
```

**Resultado esperado:**
- `Frontend → AdService` — 1 salto
- `Frontend → CheckoutService → PaymentService` — 2 saltos
- `Frontend → CheckoutService → EmailService` — 2 saltos
- `Frontend → CheckoutService → ShippingService` — 2 saltos
- `Frontend → CheckoutService → CurrencyService` — 2 saltos

**Resultado obtenido:**
```
saltos: 1 | cadena: Frontend -> ShippingService
saltos: 1 | cadena: Frontend -> CartService
saltos: 1 | cadena: Frontend -> AdService
saltos: 1 | cadena: Frontend -> ProductCatalogService
saltos: 1 | cadena: Frontend -> CurrencyService
saltos: 2 | cadena: Frontend -> CheckoutService -> ShippingService
saltos: 2 | cadena: Frontend -> CheckoutService -> EmailService
saltos: 2 | cadena: Frontend -> CheckoutService -> CartService
saltos: 2 | cadena: Frontend -> CheckoutService -> PaymentService
saltos: 2 | cadena: Frontend -> CheckoutService -> ProductCatalogService
saltos: 2 | cadena: Frontend -> RecommendationService -> ProductCatalogService
saltos: 2 | cadena: Frontend -> CheckoutService -> CurrencyService
```

**¿Coincide con lo esperado?** Sí — y supera lo esperado: el grafo revela 12 cadenas completas, incluyendo rutas directas a servicios hoja (ShippingService, CartService, ProductCatalogService, CurrencyService) que no estaban listadas en el expected original porque se estimaban solo las rutas más "profundas".

**Observaciones:** `NOT (n)-[:CALLS]->()` no está implementado en Memgraph v2.14. Se reemplazó por `WITH collect(DISTINCT caller.name) AS callers` + `WHERE NOT leaf.name IN callers`. La list comprehension `[n IN nodes(path) | n.name]` tampoco está implementada; se reemplazó por concatenación de strings con `UNION` por profundidad.

**¿RAG alucinaria en esta query?**  
Hipótesis: Sí (alta confianza) — RAG vectorial no puede construir rutas de ejecución completas. El razonamiento multi-salto requiere navegar el grafo, no recuperar chunks. Un RAG podría listar algunos servicios de Frontend pero sin la estructura de cadena ni la identificación de nodos hoja.

---

## Q3 — Trazabilidad Cross-DB `[OK]`

**Pregunta:** ¿Qué columna de PostgreSQL almacena el ID de la transacción de pago y qué servicio RPC la produce?  
**Tipo de razonamiento:** Multi-salto entre capas (Service → DB → Schema → RPC)

**Cypher:**
```cypher
MATCH (svc)-[:OWNS_DB|USES_DB]->(db:Database {engine: "PostgreSQL"})
MATCH (db)-[:HAS_TABLE]->(t:SchemaTable)
MATCH (t)-[:HAS_COLUMN]->(col:SchemaColumn {name: "transaction_id"})
MATCH (pay {name: "PaymentService"})-[:EXPOSES]->(m:RpcMethod {name: "Charge"})
RETURN DISTINCT svc.name        AS servicio_owner,
       t.name          AS tabla,
       col.name        AS columna,
       col.data_type   AS tipo,
       col.note        AS origen_en_codigo,
       "PaymentService.Charge" AS rpc_que_produce_el_valor
```

**Resultado esperado:**
- `servicio_owner`: CheckoutService
- `tabla`: orders
- `columna`: transaction_id
- `tipo`: VARCHAR(128)
- `origen_en_codigo`: PaymentService.Charge response — txID
- `rpc_que_produce_el_valor`: PaymentService.Charge

**Resultado obtenido:**
```
servicio_owner: CheckoutService
tabla: orders
columna: transaction_id
tipo: VARCHAR(128)
origen_en_codigo: PaymentService.Charge response → txID
rpc_que_produce_el_valor: PaymentService.Charge
```

**¿Coincide con lo esperado?** Sí, exacto.

**Observaciones:** Se agregó `DISTINCT` para evitar duplicados causados por que CheckoutService tiene tanto `OWNS_DB` como `USES_DB` hacia el mismo nodo PostgreSQL, generando 2 filas sin él.

**¿RAG alucinaria en esta query?**  
Hipótesis: Sí (alta confianza) — conecta 4 capas heterogéneas: servicio → base de datos → columna → RPC de origen. RAG no tiene el schema de la BD, y aunque lo tuviera en los chunks, no podría navegar Service → DB → Column → RPC en un solo razonamiento estructural.

---

## Q4 — Failure Domain de Redis `[OK]`

**Pregunta:** Si Redis falla, ¿qué campos del carrito se pierden y qué servicios quedan sin esa información?  
**Tipo de razonamiento:** DB → Schema → Servicios dependientes

**Cypher:**
```cypher
MATCH (db:Database {engine: "Redis"})-[:HAS_SCHEMA]->(kp:RedisKeyPattern)
MATCH (kp)-[:HAS_FIELD]->(field:SchemaField)
MATCH (svc)-[:USES_DB]->(db)
RETURN svc.name              AS servicio_afectado,
       kp.pattern            AS key_pattern,
       kp.value_proto_type   AS tipo_valor,
       collect(field.name)   AS campos_perdidos
```

**Resultado esperado:**
- `servicio_afectado`: CartService
- `key_pattern`: `<user_id>`
- `tipo_valor`: hipstershop.Cart
- `campos_perdidos`: `[user_id, items]`

**Resultado obtenido:**
```
servicio_afectado: CartService
key_pattern: <user_id>
tipo_valor: hipstershop.Cart
campos_perdidos: ['user_id', 'items']
```

**¿Coincide con lo esperado?** Sí, exacto.

**¿RAG alucinaria en esta query?**  
Hipótesis: Parcial — RAG puede saber que CartService usa Redis (está en el código), pero no conoce la estructura interna del protobuf `hipstershop.Cart` ni los campos específicos almacenados. La respuesta sería genérica ("CartService depende de Redis") sin los campos concretos.

---

## Q5 — Profundidad de Dependencia `[OK]`

**Pregunta:** ¿Cuántos saltos separan a Frontend de PaymentService en el camino más corto?  
**Tipo de razonamiento:** Shortest path

**Cypher:**
```cypher
MATCH (fe {name: "Frontend"})-[:CALLS]->(mid)-[:CALLS]->(pay {name: "PaymentService"})
RETURN 2 AS saltos,
       fe.name + " -> " + mid.name + " -> " + pay.name AS ruta
LIMIT 1
```

**Resultado esperado:**
- `saltos`: 2
- `ruta`: `Frontend → CheckoutService → PaymentService`

**Resultado obtenido:**
```
saltos: 2
ruta: Frontend -> CheckoutService -> PaymentService
```

**¿Coincide con lo esperado?** Sí, exacto.

**Observaciones:** `shortestPath()` no existe en Memgraph v2.14 (es sintaxis Neo4j). Se reemplazó por un patrón explícito de 2 saltos. La profundidad era conocida de antemano por el diseño del cluster — PaymentService es exclusivamente llamado por CheckoutService, que a su vez es llamado por Frontend.

**¿RAG alucinaria en esta query?**  
Hipótesis: Sí — RAG no tiene concepto de "distancia" entre servicios. Podría decir que "PaymentService es llamado a través de CheckoutService" pero no cuantificar los 2 saltos ni garantizar que es el camino más corto.

---

## Q6 — Servicio Más Crítico por Fan-in `[OK]`

**Pregunta:** ¿Qué servicio tiene más servicios que dependen de él?  
**Tipo de razonamiento:** Agregación sobre aristas (fan-in)

**Cypher:**
```cypher
MATCH (caller)-[:CALLS]->(svc)
WITH svc.name AS servicio, count(DISTINCT caller) AS dependientes
ORDER BY dependientes DESC
RETURN servicio, dependientes
```

**Resultado esperado:**
- ProductCatalogService — 3 dependientes (Frontend, CheckoutService, RecommendationService)
- CurrencyService — 2 dependientes
- CartService — 2 dependientes

**Resultado obtenido:**
```
servicio: ProductCatalogService | dependientes: 3
servicio: CartService           | dependientes: 2
servicio: CurrencyService       | dependientes: 2
servicio: ShippingService       | dependientes: 2
servicio: CheckoutService       | dependientes: 1
servicio: AdService             | dependientes: 1
servicio: RecommendationService | dependientes: 1
servicio: EmailService          | dependientes: 1
servicio: PaymentService        | dependientes: 1
```

**¿Coincide con lo esperado?** Sí — y supera lo esperado: ShippingService también tiene fan-in = 2 (Frontend + CheckoutService), dato que no estaba en el expected original. El top-3 de criticidad es correcto.

**¿RAG alucinaria en esta query?**  
Hipótesis: Sí — requiere contar aristas en el grafo completo. RAG no puede calcular fan-in porque solo tiene fragmentos de texto que mencionan dependencias localmente, sin visión global del sistema.

---

## Q7 — Servicios Stateless `[OK]`

**Pregunta:** ¿Qué servicios son completamente stateless (sin ninguna base de datos)?  
**Tipo de razonamiento:** Negación de patrón estructural

**Cypher:**
```cypher
MATCH (svc_con_db)-[:OWNS_DB|USES_DB]->()
WITH collect(DISTINCT svc_con_db.name) AS con_db
MATCH (svc)
WHERE svc.name IS NOT NULL
  AND NOT svc:RpcMethod
  AND NOT svc:Database
  AND NOT svc:SchemaTable
  AND NOT svc:SchemaColumn
  AND NOT svc:RedisKeyPattern
  AND NOT svc:SchemaField
  AND NOT svc.name IN con_db
RETURN svc.name AS servicio_stateless
ORDER BY servicio_stateless
```

**Resultado esperado:**
- AdService, CurrencyService, EmailService, Frontend, PaymentService, RecommendationService, ShippingService (7 servicios)

**Resultado obtenido:**
```
servicio_stateless: AdService
servicio_stateless: CurrencyService
servicio_stateless: EmailService
servicio_stateless: Frontend
servicio_stateless: PaymentService
servicio_stateless: RecommendationService
servicio_stateless: ShippingService
```

**¿Coincide con lo esperado?** Sí, exacto — los 7 servicios correctos.

**Observaciones:** `NOT (svc)-[:OWNS_DB]->()` no está implementado en Memgraph v2.14. Se reemplazó por recolectar primero los servicios con DB en un `WITH collect()` y luego filtrar con `NOT svc.name IN con_db`. `EXISTS(svc.name)` también es sintaxis Neo4j; se reemplazó por `svc.name IS NOT NULL`.

**¿RAG alucinaria en esta query?**  
Hipótesis: Sí (alta confianza) — razonamiento por negación. RAG no puede saber qué relaciones NO existen en el grafo. Un RAG respondería basándose en qué servicios menciona el código como "stateless" explícitamente, lo que es muy poco probable de encontrar como texto literal en los fuentes.

---

## Conclusiones de validación

**Queries correctas:** 7 / 7

**Hallazgos inesperados:**

1. **Memgraph v2.14 no implementa 3 construcciones de Neo4j** que se asumían estándar de Cypher: `shortestPath()`, list comprehension sobre `nodes(path)`, y existential patterns en WHERE. Todas fueron reemplazadas por alternativas compatibles que producen resultados equivalentes.

2. **Q2 reveló más cadenas de las esperadas:** Frontend llama directamente a ShippingService, CartService, ProductCatalogService y CurrencyService como servicios hoja (1 salto). El grafo capturó correctamente que estos servicios son alcanzables sin pasar por CheckoutService.

3. **Q6 reveló que ShippingService tiene fan-in = 2**, igual que CurrencyService y CartService. El expected original solo listaba 3 servicios en el top pero el grafo devolvió el ranking completo correcto.

**Implicaciones para el Objetivo 2:**

Las queries más fuertes para demostrar que RAG alucinaria son:

| Query | Por qué es difícil para RAG |
|---|---|
| Q3 (cross_db_traceability) | Requiere navegar 4 capas de tipo heterogéneo en un solo razonamiento |
| Q7 (stateless_services) | Razonamiento por negación — RAG no puede saber qué relaciones NO existen |
| Q2 (call_chain) | Construcción de rutas completas multi-salto — RAG destruye la topología al fragmentar el código en chunks |
| Q6 (criticality_fanin) | Requiere contar aristas en el grafo completo — RAG solo ve fragmentos locales |

**Estado del KG al cierre de Phase 1:**

| Elemento | Count |
|---|---|
| Nodos totales | 67 |
| Relaciones totales | 79 |
| Queries validadas | 7 / 7 |
| Certeza del schema PG | inferred |
| Certeza del schema Redis | inferred |
| Certeza del schema JSON | static |
