# phase3_db_schema_extractor.py — Documentación Técnica Detallada

> **Contexto:** Este script es el **Paso 3 de la Fase 1**. Su misión es descubrir qué datos viven dentro de cada base de datos del clúster y representarlos como nodos en el Knowledge Graph. Los pasos anteriores modelaron *quién habla con quién* (proto) y *cómo está configurado el despliegue* (k8s). Este paso modela *qué forma tienen los datos que persiste cada servicio* — el tercer y último nivel de conocimiento estructural del clúster.

---

## Tabla de contenido

1. [Qué agrega este paso al grafo](#1-qué-agrega-este-paso-al-grafo)
2. [El problema de la heterogeneidad](#2-el-problema-de-la-heterogeneidad)
3. [Estrategia por motor de base de datos](#3-estrategia-por-motor-de-base-de-datos)
4. [Modelos de datos](#4-modelos-de-datos)
5. [Extractor de PostgreSQL](#5-extractor-de-postgresql)
6. [Extractor de Redis](#6-extractor-de-redis)
7. [Extractor de JSON](#7-extractor-de-json)
8. [Generador de Cypher](#8-generador-de-cypher)
9. [Output del script](#9-output-del-script)
10. [Por qué se diseñó así](#10-por-qué-se-diseñó-así)
11. [Estado del grafo antes y después](#11-estado-del-grafo-antes-y-después)
12. [Limitaciones conocidas](#12-limitaciones-conocidas)

---

## 1. Qué agrega este paso al grafo

Los pasos anteriores dejaron el grafo con nodos `Database` conectados a sus servicios, pero sin ningún detalle de lo que esas bases de datos contienen:

```
(CheckoutService)-[:USES_DB]->(Database {engine: "PostgreSQL"})
(CartService)-[:USES_DB]->(Database {engine: "Redis"})
(ProductCatalogService)-[:OWNS_DB]->(Database {engine: "JSON"})
```

El Paso 3 **enriquece** esos nodos `Database` con la estructura interna de sus datos:

```
// PostgreSQL
(Database {engine: "PostgreSQL"})
  -[:HAS_TABLE]->(SchemaTable {name: "orders"})
    -[:HAS_COLUMN]->(SchemaColumn {name: "order_id", data_type: "UUID", is_primary_key: true})
    -[:HAS_COLUMN]->(SchemaColumn {name: "transaction_id", data_type: "VARCHAR(128)"})
    ...

// Redis
(Database {engine: "Redis"})
  -[:HAS_SCHEMA]->(RedisKeyPattern {pattern: "<user_id>", value_encoding: "protobuf"})
    -[:HAS_FIELD]->(SchemaField {name: "items", proto_type: "repeated CartItem"})
      -[:HAS_FIELD]->(SchemaField {name: "product_id", proto_type: "string"})

// JSON
(Database {engine: "JSON"})
  -[:HAS_FIELD]->(SchemaField {name: "products", json_type: "array"})
    -[:HAS_FIELD]->(SchemaField {name: "priceUsd", json_type: "object"})
      -[:HAS_FIELD]->(SchemaField {name: "units", json_type: "integer"})
```

Con esto, el agente SRE puede responder preguntas como:
- *"¿Qué columna de PostgreSQL almacena el ID de la transacción de pago?"*
- *"¿Qué campos tiene un Cart en Redis?"*
- *"¿Qué producto tiene la descripción más larga en el catálogo?"* (previa consulta al JSON)

---

## 2. El problema de la heterogeneidad

El clúster de investigación tiene tres bases de datos con tecnologías radicalmente distintas:

| Servicio | Motor | Paradigma | Schema | Introspección posible |
|---|---|---|---|---|
| CheckoutService | PostgreSQL 15 | Relacional / tablas | DDL explícito | `information_schema` (si hay tablas) |
| CartService | Redis 7 | Key-Value | Implícito en código | `SCAN` + `TYPE` + `TTL` |
| ProductCatalogService | JSON file | Documental | Inferido de los datos | Parseo directo del archivo |

No existe un mecanismo único que sirva para los tres. El script adopta una **estrategia diferenciada por motor**, con un principio común: *intentar primero la introspección en vivo; si falla, recurrir al análisis estático del código fuente*.

Esta dualidad se llama **modo live vs inferred** y queda registrada como propiedad `certainty` en los nodos generados. El agente SRE puede consultarla para calibrar su confianza en el schema que está viendo.

---

## 3. Estrategia por motor de base de datos

```
PostgreSQL  →  psycopg2 + information_schema
               Si vacío o sin conexión: DDL inferido de main.go (PlaceOrder)

Redis       →  redis-py + SCAN/TYPE/TTL
               Si sin conexión: patrón inferido de RedisCartStore.cs + proto Cart

JSON        →  parseo directo de products.json (siempre disponible)
               Inferencia de tipos campo a campo sobre todos los registros
```

El JSON nunca falla porque el archivo vive en el repositorio, no en el clúster. PostgreSQL y Redis pueden fallar si el clúster no está accesible (caso habitual en desarrollo local), pero el fallback estático es suficientemente preciso para la investigación.

---

## 4. Modelos de datos

El script define cinco `@dataclass` que representan los distintos tipos de schema:

### `SchemaColumn`
Representa una columna de tabla relacional.

```python
@dataclass
class SchemaColumn:
    name: str
    data_type: str          # "UUID", "VARCHAR(128)", "BIGINT", etc.
    nullable: bool = True
    is_primary_key: bool = False
    is_foreign_key: bool = False
    references: str | None = None   # "orders.order_id"
    note: str = ""          # proveniencia: qué campo del proto/código origina esta columna
```

El campo `note` es crítico para la tesis: permite al agente razonar sobre la trazabilidad entre el proto (ej. `pb.Money.Units`) y la columna de PostgreSQL (`total_units`).

### `SchemaTable` y `PostgresSchema`

```python
@dataclass
class SchemaTable:
    name: str
    columns: list[SchemaColumn]

@dataclass
class PostgresSchema:
    database: str       # "checkout_transactions"
    certainty: str      # "live" | "inferred"
    tables: list[SchemaTable]
```

### `RedisKeyPattern`

```python
@dataclass
class RedisKeyPattern:
    pattern: str            # "<user_id>"
    key_type: str           # "string" (Redis tipo de dato)
    value_encoding: str     # "protobuf"
    value_proto_type: str   # "hipstershop.Cart"
    value_fields: list[dict]
    certainty: str          # "live" | "inferred"
    ttl: str                # "none" | valor en segundos si hay TTL configurado
```

Redis no tiene schema formal. `RedisKeyPattern` captura el *patrón semántico* de uso: qué significa la clave, cómo está codificado el valor, y qué estructura tiene ese valor.

### `JsonSchemaField` y `JsonSchema`

```python
@dataclass
class JsonSchemaField:
    name: str
    json_type: str          # "string" | "integer" | "number" | "boolean" | "array" | "object" | "null"
    nullable: bool = False  # True si algún registro no tiene este campo
    children: list["JsonSchemaField"]
    array_item_type: str | None = None  # tipo de los ítems si json_type == "array"

@dataclass
class JsonSchema:
    source_file: str
    root_type: str          # siempre "object"
    fields: list[JsonSchemaField]
    record_count: int       # cuántos registros se analizaron para inferir el schema
```

---

## 5. Extractor de PostgreSQL

### Fuente primaria: `information_schema` (modo live)

Cuando `psycopg2` está instalado y el pod `postgres-checkout` es accesible, el script ejecuta:

```sql
-- Fetch tables
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'public'
ORDER BY table_name;

-- Fetch columns con FK/PK annotations
SELECT c.column_name, c.data_type, c.is_nullable,
       pk.column_name IS NOT NULL AS is_pk,
       fk.column_name IS NOT NULL AS is_fk,
       fk.foreign_table_name || '.' || fk.foreign_column_name AS fk_ref
FROM information_schema.columns c
LEFT JOIN (...PRIMARY KEY constraint...) pk ON ...
LEFT JOIN (...FOREIGN KEY constraint...) fk ON ...
WHERE c.table_name = %s AND c.table_schema = 'public'
ORDER BY c.ordinal_position;
```

El resultado es un `PostgresSchema` con `certainty="live"`.

### Fallback: DDL inferido del código fuente (modo inferred)

La base de datos `checkout_transactions` existe en el clúster pero actualmente no tiene tablas — el código Go de `CheckoutService` no ejecuta ningún `CREATE TABLE` (la integración con PostgreSQL es infraestructura de tesis, no lógica de aplicación aún).

En este caso, el script infiere el DDL leyendo la función `PlaceOrder` en `checkoutservice/main.go`:

```go
// PlaceOrder genera estos datos que deben persistirse:
orderID, _ := uuid.NewUUID()               → orders.order_id  UUID PK
txID, _    := cs.chargeCard(...)           → orders.transaction_id
trackingID, _ := cs.shipOrder(...)         → orders.shipping_tracking_id
total      := pb.Money{...}                → orders.total_units, total_nanos, total_currency_code
prep.shippingCostLocalized                 → orders.shipping_units, shipping_nanos, ...
req.UserId, req.Email, req.UserCurrency    → orders.user_id, email, user_currency

// prep.orderItems → tabla order_items
item.GetProductId(), item.GetQuantity()    → order_items.product_id, quantity
it.Cost (pb.Money convertido)              → order_items.cost_units, cost_nanos, ...

// req.Address → tabla shipping_addresses
pb.Address{StreetAddress, City, State, Country, ZipCode}
```

El resultado es un DDL de 3 tablas con 27 columnas totales, cada una con su campo `note` que traza el origen en el código:

```
orders (13 columnas):
  order_id          UUID     PK  — uuid.NewUUID() from PlaceOrder
  user_id           VARCHAR(128) — req.UserId
  email             VARCHAR(256) — req.Email — usado por sendOrderConfirmation
  user_currency     VARCHAR(3)   — req.UserCurrency — ISO-4217 code
  transaction_id    VARCHAR(128) — PaymentService.Charge response — txID
  shipping_tracking_id VARCHAR(128) — ShippingService.ShipOrder response
  total_currency_code  VARCHAR(3)
  total_units       BIGINT       — pb.Money.Units of total — whole amount
  total_nanos       INTEGER      — pb.Money.Nanos of total — fractional part
  shipping_currency_code VARCHAR(3)
  shipping_units    BIGINT       — shippingCostLocalized.Units
  shipping_nanos    INTEGER
  created_at        TIMESTAMPTZ

order_items (7 columnas):
  id                BIGSERIAL  PK
  order_id          UUID       FK → orders.order_id
  product_id        VARCHAR(64)  — pb.CartItem.ProductId
  quantity          INTEGER      — pb.CartItem.Quantity
  cost_currency_code VARCHAR(3)  — convertCurrency() result
  cost_units        BIGINT       — pb.Money.Units of item price
  cost_nanos        INTEGER

shipping_addresses (7 columnas):
  id             BIGSERIAL  PK
  order_id       UUID       FK → orders.order_id
  street_address VARCHAR(256)? — pb.Address.StreetAddress
  city           VARCHAR(128)?
  state          VARCHAR(128)?
  country        VARCHAR(64)?
  zip_code       VARCHAR(16)?
```

### Parámetros de conexión

```bash
python phase3_db_schema_extractor.py \
  --pg-host localhost \   # default: localhost
  --pg-port 5432 \        # default: 5432
  --pg-db   checkout_transactions \
  --pg-user admin_db \
  --pg-password secretpassword
```

Los valores por defecto coinciden con los declarados en `kubernetes-manifests/postgres.yaml`.

---

## 6. Extractor de Redis

### Fuente primaria: keyspace inspection (modo live)

Cuando `redis-py` está instalado y `redis-cart:6379` es accesible:

```python
# SCAN incremental — no bloquea el servidor
cursor, keys = r.scan(cursor, count=50)   # hasta 100 claves de muestra

# Por cada clave muestreada:
r.type(k)   # "string", "hash", "list", etc.
r.ttl(k)    # -1 = sin TTL, >0 = segundos
r.dbsize()  # total de claves en la instancia
```

Los resultados enriquecen el nodo `RedisKeyPattern` con propiedades de la instancia real:
- `live_total_keys`: cuántos carts activos hay
- `live_key_types`: distribución de tipos de clave (confirma que todo es "string")

### Fallback: análisis estático de `RedisCartStore.cs`

La inferencia estática se basa en tres fuentes:

**1. `RedisCartStore.cs` — patrón de clave y valor:**
```csharp
// Clave: el userId directamente como string
var value = await _cache.GetAsync(userId);            // key = userId
await _cache.SetAsync(userId, cart.ToByteArray());    // value = Cart proto serializado
```

**2. Proto `hipstershop.Cart`:**
```proto
message Cart {
  string user_id = 1;
  repeated CartItem items = 2;
}
message CartItem {
  string product_id = 1;
  int32  quantity   = 2;
}
```

**3. Ausencia de TTL:** `_cache.SetAsync(userId, ...)` sin `DistributedCacheEntryOptions` → sin expiración.

El `RedisKeyPattern` resultante documenta todo esto con `certainty="inferred"`:
```
pattern        : <user_id>
key_type       : string
value_encoding : protobuf
value_proto_type: hipstershop.Cart
ttl            : none
value_fields   :
  user_id  (string)         # Cart owner
  items    (repeated CartItem)
    └─ product_id (string)  # ProductCatalogService id
    └─ quantity   (int32)   # item count
```

---

## 7. Extractor de JSON

El JSON siempre está disponible en el repositorio (`infrastructure/k8s-cluster/src/productcatalogservice/products.json`), por lo que no hay modo live/inferred — siempre es `certainty="static"`.

### Algoritmo de inferencia de schema

La función `_infer_fields` recorre recursivamente un registro JSON, detectando tipos Python y mapeándolos a tipos JSON:

```python
bool   → "boolean"
int    → "integer"
float  → "number"
str    → "string"
list   → "array"
dict   → "object"
None   → "null"
```

Para detectar campos **opcionales**, el script combina todos los registros en un objeto `merged` y marca como `nullable=True` cualquier campo ausente en al menos un registro:

```python
for rec in value:
    if isinstance(rec, dict):
        for k in merged:
            if k not in rec:
                optional_keys.add(k)
```

En `products.json` los 9 productos tienen todos los mismos campos, por lo que ninguno resulta nullable. Si en el futuro algún producto no tuviera `picture`, ese campo aparecería como `nullable: true` en el grafo.

### Schema inferido de `products.json`

```
products: array[object]   (9 registros)
  id           : string
  name         : string
  description  : string
  picture      : string
  priceUsd     : object
    currencyCode : string
    units        : integer
    nanos        : integer
  categories   : array[string]
```

---

## 8. Generador de Cypher

El script genera statements Cypher completamente autónomos — ningún statement depende de variables de statements anteriores. Esto es un requisito del driver `neo4j` (y Memgraph) que ejecuta cada statement de forma independiente.

### Tipo 1: nodos PostgreSQL

```cypher
-- Crear tabla
MERGE (t:SchemaTable {name: "orders", database: "checkout_transactions", certainty: "inferred"});

-- Vincular al nodo Database existente
MATCH (db:Database {engine: "PostgreSQL"}), (t:SchemaTable {name: "orders"})
MERGE (db)-[:HAS_TABLE]->(t);

-- Crear columna
MERGE (c:SchemaColumn {name: "order_id", data_type: "UUID",
       nullable: false, is_primary_key: true, is_foreign_key: false,
       note: "uuid.NewUUID() from PlaceOrder", table: "orders"});

-- Vincular columna a tabla
MATCH (t:SchemaTable {name: "orders"}), (c:SchemaColumn {name: "order_id", table: "orders"})
MERGE (t)-[:HAS_COLUMN]->(c);
```

La propiedad `table` en `SchemaColumn` actúa como discriminador: permite que dos columnas con el mismo nombre en tablas distintas (ej. `order_id` en `orders` y en `order_items`) sean nodos separados en el grafo.

### Tipo 2: nodo Redis

```cypher
MERGE (rk:RedisKeyPattern {
  pattern: "<user_id>",
  key_type: "string",
  value_encoding: "protobuf",
  value_proto_type: "hipstershop.Cart",
  ttl: "none",
  certainty: "inferred"
});

MATCH (db:Database {engine: "Redis"}), (rk:RedisKeyPattern {pattern: "<user_id>"})
MERGE (db)-[:HAS_SCHEMA]->(rk);

-- Campos anidados del protobuf
MERGE (:SchemaField {name: "items", json_type: "protobuf", proto_type: "repeated CartItem"});
MATCH (rk:RedisKeyPattern {pattern: "<user_id>"}), (f:SchemaField {name: "items"})
MERGE (rk)-[:HAS_FIELD]->(f);
```

### Tipo 3: nodos JSON (recursivos)

```cypher
-- Nivel raíz
MERGE (:SchemaField {name: "products", json_type: "array",
       array_item_type: "object",
       child_fields: ["id","name","description","picture","priceUsd","categories"]});

MATCH (db:Database {engine: "JSON"}), (f:SchemaField {name: "products"})
MERGE (db)-[:HAS_FIELD]->(f);

-- Nivel 1 — campo de producto
MERGE (:SchemaField {name: "priceUsd", json_type: "object",
       child_fields: ["currencyCode","units","nanos"]});

MATCH (pf:SchemaField {name: "products"}), (cf:SchemaField {name: "priceUsd"})
MERGE (pf)-[:HAS_FIELD]->(cf);

-- Nivel 2 — campo anidado
MERGE (:SchemaField {name: "units", json_type: "integer", nullable: false});

MATCH (pf:SchemaField {name: "priceUsd"}), (cf:SchemaField {name: "units"})
MERGE (pf)-[:HAS_FIELD]->(cf);
```

La propiedad `child_fields` en nodos `object` y `array` permite al agente saber qué esperar sin tener que traversar el grafo.

---

## 9. Output del script

```bash
# Modo tabla (default) — output a stdout, progreso a stderr
python phase3_db_schema_extractor.py

# Modo JSON — JSON puro en stdout, progreso en stderr
python phase3_db_schema_extractor.py --output json

# Ejecución contra Memgraph
python phase3_db_schema_extractor.py --execute

# Apuntar a clúster real (port-forward al pod)
python phase3_db_schema_extractor.py \
  --pg-host 127.0.0.1 --pg-port 5432 \
  --redis-host 127.0.0.1 --redis-port 6379
```

### Separación stdout/stderr

El script separa cuidadosamente los mensajes de progreso (`[PG] Could not connect...`, `[JSON] Schema inferred from 9 records`) hacia `stderr`, y reserva `stdout` exclusivamente para el output estructurado (tabla o JSON). Esto permite composición con pipes:

```bash
# Guardar schema a archivo sin mezclar con mensajes de progreso
python phase3_db_schema_extractor.py --output json > schema.json
```

---

## 10. Por qué se diseñó así

### Live vs inferred — el flag `certainty`

El script no falla si no hay conectividad al clúster. Esta fue una decisión deliberada: durante la investigación, el entorno de desarrollo local no siempre tiene el clúster corriendo. El fallback estático permite generar un grafo funcional desde el código fuente, marcando explícitamente qué se sabe con certeza (`live`) y qué se infirió (`inferred`). El agente SRE puede consultar `certainty` para ajustar sus respuestas.

### DDL inferido de `PlaceOrder`, no inventado

El schema de PostgreSQL no se diseñó arbitrariamente. Se derivó línea por línea de la función `PlaceOrder` en `main.go`: cada campo de `PlaceOrderRequest`, cada campo del proto `OrderResult`, cada llamada a servicios downstream cuyo ID de respuesta tiene valor de negocio. El campo `note` en cada `SchemaColumn` preserva esta trazabilidad para que el agente (y futuros desarrolladores) entiendan el origen de cada columna.

### `SchemaColumn.table` como discriminador

En Memgraph/Neo4j no existe el concepto de "columna pertenece a tabla" de forma nativa — todo es un nodo. Para evitar que nodos `SchemaColumn {name: "order_id"}` de distintas tablas colisionen al hacer `MERGE`, cada columna lleva la propiedad `table` como parte de su identidad. Sin esto, `MERGE` uniría las columnas `order_id` de `orders` y de `order_items` en un solo nodo.

### JSON: detectar campos opcionales sobre todos los registros, no solo el primero

Si el script analizara solo el primer producto de `products.json`, concluiría que todos los campos son obligatorios (el primer producto los tiene todos). Analizando los 9 registros y marcando como `nullable` cualquier campo ausente en alguno, el schema es más fiel a la realidad. Esta distinción importa: si un campo es opcional en los datos, el agente no debe asumir que siempre estará presente al hacer inferencias.

### Sin dependencias externas opcionales en el path crítico

`psycopg2` y `redis` son dependencias opcionales. El script las importa dentro de bloques `try/except` y nunca falla si no están instaladas. La única dependencia obligatoria es la librería estándar de Python — `json`, `re`, `sys`, `dataclasses`, `pathlib`. Esto garantiza que el script siempre genera un Cypher válido independientemente del entorno.

---

## 11. Estado del grafo antes y después

**Antes del Paso 3:**

| Elemento | Nodos | Relaciones |
|---|---|---|
| Services | 10 | — |
| RpcMethod | 9 | — |
| Database | 3 | — |
| **Total** | **22** | **34** |

**Después del Paso 3:**

| Tipo de nodo añadido | Cantidad |
|---|---|
| `SchemaTable` (PostgreSQL) | 3 |
| `SchemaColumn` (PostgreSQL) | 27 |
| `RedisKeyPattern` | 1 |
| `SchemaField` (Redis value fields) | 4 |
| `SchemaField` (JSON fields, todos los niveles) | 10 |
| **Total nodos nuevos** | **45** |

| Tipo de relación añadida | Cantidad |
|---|---|
| `HAS_TABLE` (Database → SchemaTable) | 3 |
| `HAS_COLUMN` (SchemaTable → SchemaColumn) | 27 |
| `HAS_SCHEMA` (Database → RedisKeyPattern) | 1 |
| `HAS_FIELD` (RedisKeyPattern/SchemaField → SchemaField) | 5 |
| `HAS_FIELD` (Database/SchemaField → SchemaField, JSON) | 10 |
| **Total relaciones nuevas** | **46** |

**Estado final del grafo (Fases 1+2+3):**

| Elemento | Count |
|---|---|
| Nodos totales | ~67 |
| Relaciones totales | ~80 |

---

## 12. Limitaciones conocidas

**PostgreSQL sin tablas reales:**
El schema de PostgreSQL es inferred porque el código Go de `CheckoutService` no ejecuta DDL — la base de datos existe a nivel infraestructura pero sin tablas. El DDL inferido representa la *intención de diseño*, no el estado actual. En la Fase 2 de la tesis se implementará el DDL real y se migrará `certainty` a `"live"`.

**Redis: sin sample de valores reales:**
El extractor en modo live obtiene metadatos del keyspace (cantidad de claves, tipos) pero no deserializa los valores protobuf. Para obtener el contenido real de un cart habría que usar `GET <user_id>` y deserializar con el schema del proto. Esto se implementará en la fase de análisis dinámico.

**JSON: schema plano, sin validación de formatos:**
El extractor infiere `json_type: "string"` para todos los strings, pero no detecta subtipos semánticos como IDs, URLs, códigos de moneda, etc. El campo `id` del producto (`"OLJCESPC7Z"`) es técnicamente un string opaco — el agente no sabe aún que es el identificador único que conecta con `CartItem.product_id` en Redis y `order_items.product_id` en PostgreSQL. Esta trazabilidad cross-DB es un objetivo de la Fase 3 de la tesis (SPADE).

**Colisiones potenciales de `SchemaField` por nombre:**
Los nodos `SchemaField {name: "id"}` del JSON y potenciales `SchemaField {name: "id"}` de Redis se crean como nodos separados porque tienen propiedades distintas (`json_type: "string"` vs `json_type: "protobuf"`). Sin embargo, si en el futuro se añaden más fuentes de datos con campos del mismo nombre y tipo, podría haber colisiones de `MERGE`. La solución es añadir una propiedad `source_db` como discriminador adicional.
