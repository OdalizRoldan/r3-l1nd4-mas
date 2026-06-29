# phase2_manifest_parser.py — Documentación Técnica Detallada

> **Contexto:** Este script es el **Paso 2 de la Fase 1**. Su rol es confirmar y enriquecer el Knowledge Graph que construimos en el Paso 1. Mientras el Paso 1 extrajo el conocimiento del *contrato de código* (proto + source), el Paso 2 extrae el conocimiento de la *configuración de despliegue* (manifiestos de Kubernetes). Ambas fuentes hablan del mismo sistema — compararlas nos dice si lo que el código promete es lo que el clúster realmente ejecuta.

---

## Tabla de contenido

1. [Qué agrega este paso al grafo](#1-qué-agrega-este-paso-al-grafo)
2. [Las dos fuentes de verdad](#2-las-dos-fuentes-de-verdad)
3. [Modelo de datos](#3-modelo-de-datos-k8sdependency)
4. [Tablas de mapeo](#4-tablas-de-mapeo)
5. [Pipeline del parser](#5-pipeline-del-parser)
6. [Cross-validation](#6-cross-validation)
7. [Generador de Cypher de enriquecimiento](#7-generador-de-cypher-de-enriquecimiento)
8. [Output del script](#8-output-del-script)
9. [Por qué se diseñó así](#9-por-qué-se-diseñó-así)
10. [Estado del grafo antes y después](#10-estado-del-grafo-antes-y-después)

---

## 1. Qué agrega este paso al grafo

El Paso 1 creó la estructura base del grafo:

```
(Frontend)-[:CALLS {method: "GetCart"}]->(CartService)
(CartService)-[:OWNS_DB]->(Database {engine: "Redis"})
```

El Paso 2 **enriquece** esas aristas con metadata de infraestructura real:

```
(Frontend)-[:CALLS {method: "GetCart", k8s_env_var: "CART_SERVICE_ADDR", k8s_port: 7070}]->(CartService)
(CartService)-[:USES_DB {env_var: "REDIS_ADDR", port: 6379}]->(Database {engine: "Redis"})
(CheckoutService)-[:USES_DB {env_var: "DB_HOST", port: 5432}]->(Database {engine: "PostgreSQL"})
```

No reemplaza nada del Paso 1 — solo añade propiedades a aristas existentes y crea las aristas `USES_DB` que representan la persistencia real.

---

## 2. Las dos fuentes de verdad

| Fuente | Qué captura | Limitación |
|---|---|---|
| **Paso 1** (proto + código fuente) | Qué servicios *pueden* llamarse entre sí según el contrato RPC | No sabe si esa conexión está realmente configurada en producción |
| **Paso 2** (manifiestos k8s) | Qué servicios están *configurados* para llamarse según el despliegue | No sabe si el código realmente usa esa variable de entorno |

La intersección de ambas fuentes es la **verdad confirmada**. Las discrepancias entre ellas son señales de investigación.

```
Paso 1 (proto)  ∩  Paso 2 (k8s)  =  Dependencia confirmada
Paso 1 - Paso 2  =  Declarada en codigo, no configurada en k8s  ← riesgo
Paso 2 - Paso 1  =  Configurada en k8s, no en proto            ← riesgo
```

---

## 3. Modelo de datos: `K8sDependency`

```python
@dataclass
class K8sDependency:
    caller:   str   # servicio que declara la variable de entorno  ej: "Frontend"
    callee:   str   # servicio al que apunta la variable           ej: "CartService"
    env_var:  str   # nombre exacto de la env var                  ej: "CART_SERVICE_ADDR"
    host:     str   # hostname de Kubernetes                       ej: "cartservice"
    port:     int   # puerto del servicio destino                  ej: 7070
    dep_type: str   # tipo de dependencia: "grpc" | "redis" | "postgres"
```

El campo `dep_type` es la distinción clave: no todas las dependencias son gRPC. Redis y PostgreSQL son dependencias de persistencia con semántica diferente — no se modelan como `CALLS` sino como `USES_DB`.

---

## 4. Tablas de mapeo

### `HOST_TO_CANONICAL`

Los manifiestos de Kubernetes usan hostnames internos del clúster (ej: `"cartservice"`, `"redis-cart"`). El grafo usa nombres canónicos (ej: `"CartService"`, `"Redis"`). Esta tabla traduce entre ambos:

```python
HOST_TO_CANONICAL = {
    "cartservice":   "CartService",
    "redis-cart":    "Redis",
    "postgres-checkout": "PostgreSQL",
    ...
}
```

Sin esta tabla, el parser no podría conectar lo que lee en el YAML con los nodos ya existentes en el grafo.

### `DEPLOYMENT_TO_CANONICAL`

Análoga a la anterior pero para el nombre del `Deployment` de Kubernetes, que identifica al *caller*:

```python
DEPLOYMENT_TO_CANONICAL = {
    "checkoutservice": "CheckoutService",
    "frontend":        "Frontend",
    ...
}
```

### `SPECIAL_ENV_VARS`

Las variables de base de datos no siguen el patrón `*_SERVICE_ADDR`, por eso tienen su propia tabla:

```python
SPECIAL_ENV_VARS = {
    "REDIS_ADDR": ("redis-cart",        "redis"),
    "DB_HOST":    ("postgres-checkout", "postgres"),
}
```

El segundo elemento de la tupla es el `dep_type`, que determina qué tipo de arista se crea en el grafo.

### `SKIP_ENV_VARS`

Servicios fuera del scope de la investigación (ej: `shoppingassistantservice`) se ignoran explícitamente:

```python
SKIP_ENV_VARS = {"SHOPPING_ASSISTANT_SERVICE_ADDR"}
```

---

## 5. Pipeline del parser

### Función principal: `parse_manifests()`

```
kubernetes-manifests/*.yaml
         │
         │  yaml.safe_load_all()   ← maneja archivos multi-documento (con ---)
         ▼
   Por cada documento YAML:
         │
         ├── ¿kind == "Deployment"?  NO → ignorar
         │
         └── SI → extraer metadata.name  (nombre del deployment)
                        │
                        └── spec.template.spec.containers[].env
                                   │
                                   └── extract_deps_from_deployment()
                                              │
                                              ├── env var termina en _SERVICE_ADDR → K8sDependency (grpc)
                                              ├── env var en SPECIAL_ENV_VARS      → K8sDependency (redis/postgres)
                                              └── env var en SKIP_ENV_VARS         → ignorar
```

#### Por qué `yaml.safe_load_all()` y no `yaml.safe_load()`

Varios archivos de manifiestos contienen múltiples documentos YAML separados por `---`. Por ejemplo, `checkoutservice.yaml` tiene el `Deployment`, el `Service` y el `ServiceAccount` en el mismo archivo. `safe_load()` solo leería el primero. `safe_load_all()` devuelve un generador con todos los documentos del archivo.

`safe_load` en lugar de `load` es una práctica de seguridad: evita la ejecución de código Python arbitrario si el YAML contuviera constructores personalizados.

### Función auxiliar: `parse_host_port()`

```python
def parse_host_port(value: str) -> tuple[str, int]:
    # "cartservice:7070"  →  ("cartservice", 7070)
    parts = value.split(":")
    host = parts[0].strip()
    port = int(parts[1]) if len(parts) > 1 else 0
    return host, port
```

Separa el hostname del puerto del valor de la variable de entorno. El `or 0` maneja el caso de `DB_HOST` donde el valor es solo `"postgres-checkout"` sin puerto (el puerto 5432 está declarado en un archivo separado `postgres.yaml`).

### Función: `extract_deps_from_deployment()`

Recibe el nombre del deployment y su lista de env vars. Aplica tres filtros en orden:

1. `SKIP_ENV_VARS` → descartar
2. termina en `_SERVICE_ADDR` + tiene valor → crear `K8sDependency(dep_type="grpc")`
3. está en `SPECIAL_ENV_VARS` + tiene valor → crear `K8sDependency(dep_type="redis"|"postgres")`

El orden importa: si una variable estuviera en ambos grupos (caso hipotético), el skip tiene prioridad.

---

## 6. Cross-validation

```python
def cross_validate(k8s_deps: list[K8sDependency]) -> dict:
    k8s_grpc_pairs  = {(d.caller, d.callee) for d in k8s_deps if d.dep_type == "grpc"}
    phase1_pairs    = set(PHASE1_KNOWN_CALLS)

    confirmed      = k8s_grpc_pairs & phase1_pairs   # interseccion
    only_in_k8s    = k8s_grpc_pairs - phase1_pairs   # diferencia A
    only_in_phase1 = phase1_pairs - k8s_grpc_pairs   # diferencia B
```

Se usan **conjuntos de pares `(caller, callee)`** en lugar de listas porque:
- El orden no importa para validación
- La deduplicación es automática
- Las operaciones de intersección y diferencia de conjuntos son expresivas y eficientes

Solo se comparan dependencias `dep_type == "grpc"` porque `PHASE1_KNOWN_CALLS` solo contiene llamadas entre microservicios, no dependencias de base de datos.

### Resultado de la ejecución actual

```
[OK] CONFIRMED (14 pairs) — validacion perfecta, cero discrepancias
```

Los 14 pares que definimos en `KNOWN_CALLS` del Paso 1 están todos declarados en los manifiestos. Esto confirma que el Knowledge Graph construido en la Fase 1 refleja fielmente la arquitectura real del clúster.

---

## 7. Generador de Cypher de enriquecimiento

El Cypher generado tiene dos secciones, cada una con una semántica diferente:

### Enriquecer aristas `CALLS` existentes

```cypher
MATCH (a {name: "Frontend"})-[r:CALLS]->(b {name: "CartService"})
SET r.k8s_env_var = "CART_SERVICE_ADDR", r.k8s_port = 7070;
```

Usa `MATCH` + `SET` (no `CREATE`) porque la arista ya existe desde el Paso 1. Solo agrega propiedades nuevas. Si la arista no existe por alguna razón, la query simplemente no hace nada — no falla ni crea datos incorrectos.

### Crear aristas `USES_DB`

```cypher
MATCH (s {name: "CartService"}), (db:Database {engine: "Redis"})
MERGE (s)-[:USES_DB {env_var: "REDIS_ADDR", port: 6379}]->(db);
```

Usa `MERGE` en lugar de `CREATE` para garantizar idempotencia: si se ejecuta dos veces, no crea aristas duplicadas. El nodo `Database` ya existe en el grafo desde el Paso 1 (creado con `OWNS_DB`), así que el `MATCH` lo encontrará.

La diferencia semántica entre `OWNS_DB` (Paso 1) y `USES_DB` (Paso 2):
- `OWNS_DB`: relación estructural — "este servicio tiene esta base de datos"
- `USES_DB`: relación operacional — "este servicio se conecta a esta base de datos con esta variable de entorno en este puerto"

---

## 8. Output del script

### Tabla de dependencias gRPC

```
CALLER                    CALLEE                    ENV VAR                             PORT
-----------------------------------------------------------------------------------------------
CheckoutService           CartService               CART_SERVICE_ADDR                   7070
CheckoutService           CurrencyService           CURRENCY_SERVICE_ADDR               7000
Frontend                  AdService                 AD_SERVICE_ADDR                     9555
...
```

### Tabla de dependencias de base de datos

```
CALLER          DB              ENV VAR     HOST                PORT
CartService     REDIS           REDIS_ADDR  redis-cart          6379
CheckoutService POSTGRES        DB_HOST     postgres-checkout   0
```

El `PORT = 0` en PostgreSQL es esperado: el manifiesto declara `DB_HOST` separado de `DB_PORT`. No afecta la lógica del grafo; se puede enriquecer manualmente o en el Paso 3.

### Archivo generado

`knowledge_graph/phase2_k8s_enrichment.cypher` — contiene las queries de enriquecimiento listas para ejecutarse sobre el grafo del Paso 1.

---

## 9. Por qué se diseñó así

**PyYAML sobre regex para los manifiestos**

A diferencia del `.proto` (Paso 1), YAML es un formato estructurado con parsers maduros. Usar regex sobre YAML es frágil ante cambios de indentación, comentarios, o valores con caracteres especiales. PyYAML garantiza una representación correcta independiente del estilo del archivo.

**Separar `dep_type` en el dataclass**

Tratar Redis y PostgreSQL como el mismo tipo de dependencia que gRPC hubiera complicado el Cypher: crearían aristas `CALLS` hacia bases de datos, lo cual no tiene sentido semántico. `dep_type` permite generar aristas distintas (`CALLS` vs `USES_DB`) desde la misma lógica de parsing.

**Cross-validation inline en lugar de importar Phase 1**

`PHASE1_KNOWN_CALLS` está declarado directamente en este script en lugar de importarlo desde `phase1_proto_parser.py`. Esto evita acoplamiento entre scripts y permite ejecutar el Paso 2 de forma independiente. El costo es duplicar esa lista — aceptable porque es datos declarativos estables, no lógica.

**`MERGE` para `USES_DB`, `SET` para `CALLS`**

La diferencia es intencional. Las aristas `CALLS` son creadas por el Paso 1; aquí solo las enriquecemos (`SET`). Las aristas `USES_DB` son nuevas; `MERGE` garantiza que múltiples ejecuciones no las dupliquen.

---

## 10. Estado del grafo antes y después

### Antes (solo Paso 1)

```
(Frontend)-[:CALLS {method: "GetCart", protocol: "gRPC"}]->(CartService)
(CartService)-[:OWNS_DB]->(Database {engine: "Redis"})
```

### Después (Paso 1 + Paso 2)

```
(Frontend)-[:CALLS {method: "GetCart", protocol: "gRPC",
                    k8s_env_var: "CART_SERVICE_ADDR",
                    k8s_port: 7070}]->(CartService)

(CartService)-[:OWNS_DB]->(Database {engine: "Redis"})
(CartService)-[:USES_DB {env_var: "REDIS_ADDR", port: 6379}]->(Database {engine: "Redis"})

(CheckoutService)-[:USES_DB {env_var: "DB_HOST", port: 0}]->(Database {engine: "PostgreSQL"})
```

Las aristas ahora llevan suficiente contexto para que el agente pueda responder preguntas como:
- "Si el puerto 7070 no responde, ¿qué servicios están afectados?"
- "¿Qué variable de entorno necesito cambiar para redirigir el tráfico del CartService?"
- "¿Qué servicios tienen dependencias de persistencia que pueden causar fallos en cascada?"

---

---

## 11. Historial de correcciones

| Versión | Corrección | Impacto |
|---|---|---|
| v1 | Versión inicial | `USES_DB` de CartService→Redis nunca se creaba porque `CartService_db` no existía en el grafo (bug heredado del Paso 1) |
| v1 | Bug heredado de `execute_on_memgraph`: mismo problema de comentarios que en Phase 1 | Statements precedidos por líneas `//` eran silenciosamente descartados |
| v2 | Corrección del filtro de comentarios en `execute_on_memgraph` | Todos los statements ejecutan correctamente; ambas `USES_DB` se crean |
| v2 | CartService_db creado correctamente al re-ejecutar Phase 1 corregido | La `USES_DB` CartService→Redis ahora existe en el grafo |

### Estado final verificado del grafo (Paso 1 + Paso 2 correctos)

| Tipo de elemento | Cantidad |
|---|---|
| Nodos de servicio (9 proto + Frontend) | 10 |
| Nodos RpcMethod | 9 |
| Nodos Database | 3 |
| **Total nodos** | **22** |
| Relaciones CALLS | 20 |
| Relaciones EXPOSES | 9 |
| Relaciones OWNS_DB | 3 |
| Relaciones USES_DB | 2 |
| **Total relaciones** | **34** |

---

*Documentación de tesis — Phase 1, Step 2.*
*Autor: Claude (Huston) + Odaliz Roldán, 2026.*
