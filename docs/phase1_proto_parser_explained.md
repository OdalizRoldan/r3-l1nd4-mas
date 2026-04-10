# phase1_proto_parser.py — Documentación Técnica Detallada

> **Contexto:** Este script es el **Paso 1 de la Fase 1** de la tesis. Su misión es construir la base del *Knowledge Graph* (grafo de conocimiento) que el agente de IA usará para razonar sobre el clúster de Kubernetes. Sin este grafo, el agente solo tendría acceso a salidas crudas de `kubectl` — texto sin estructura semántica.

---

## Tabla de contenido

1. [Qué problema resuelve](#1-qué-problema-resuelve)
2. [Arquitectura del script (pipeline de 5 pasos)](#2-arquitectura-del-script-pipeline-de-5-pasos)
3. [Modelos de datos (`@dataclass`)](#3-modelos-de-datos-dataclass)
4. [Paso 1 — Parser del archivo `.proto`](#4-paso-1--parser-del-archivo-proto)
5. [Paso 2 — Escáner de código fuente (detección de llamadas)](#5-paso-2--escáner-de-código-fuente-detección-de-llamadas)
6. [Paso 3 — `KNOWN_CALLS`: verdad de tierra, no inferencia](#6-paso-3--known_calls-verdad-de-tierra-no-inferencia)
7. [Paso 4 — Generador de Cypher](#7-paso-4--generador-de-cypher)
8. [Paso 5 — Ejecución contra Memgraph](#8-paso-5--ejecución-contra-memgraph)
9. [Función `main()` — Orquestador](#9-función-main--orquestador)
10. [Por qué se diseñó así (decisiones de arquitectura)](#10-por-qué-se-diseñó-así-decisiones-de-arquitectura)
11. [Grafo resultante — estructura visual](#11-grafo-resultante--estructura-visual)
12. [Limitaciones conocidas y evolución hacia Phase 2/3](#12-limitaciones-conocidas-y-evolución-hacia-phase-23)

---

## 1. Qué problema resuelve

El clúster de Online Boutique tiene 11 microservicios que se comunican entre sí exclusivamente por **gRPC**. El contrato de esa comunicación vive en un único archivo: `protos/demo.proto`.

El problema: **un agente de IA que solo puede ejecutar `kubectl` no entiende las relaciones entre servicios**. Solo ve pods, deployments y logs aislados. No sabe que si el `CartService` falla, el `CheckoutService` también fallará porque lo llama directamente.

La solución de Phase 1: **convertir el conocimiento estático del código fuente en un grafo de propiedades** (Neo4j/Memgraph) que el agente pueda consultar con Cypher. Esto le da al agente contexto causal, no solo datos operacionales.

```
demo.proto  +  código fuente  →  Knowledge Graph  →  Agente razona sobre dependencias
```

---

## 2. Arquitectura del script (pipeline de 5 pasos)

```
┌─────────────────────────────────────────────────────────────────┐
│  demo.proto                                                      │
│  (definición de servicios y RPCs)                               │
└────────────────────┬────────────────────────────────────────────┘
                     │ parse_proto()
                     ▼
             list[Service]  ←── @dataclass con sus métodos RPC

┌─────────────────────────────────────────────────────────────────┐
│  src/**/*.go  +  src/**/*.py                                    │
│  (código fuente de cada servicio)                               │
└────────────────────┬────────────────────────────────────────────┘
                     │ scan_calls()
                     ▼
             list[CallEdge]  ←── pares caller→callee detectados

             KNOWN_CALLS  ←── verdad declarativa con métodos exactos
                     │
                     │ generate_cypher()
                     ▼
             string Cypher  ←── queries listas para Memgraph/Neo4j
                     │
                     ├── guardado en phase1_knowledge_graph.cypher
                     └── (opcional) execute_on_memgraph()
```

---

## 3. Modelos de datos (`@dataclass`)

```python
@dataclass
class RpcMethod:
    name: str           # ej: "GetCart", "PlaceOrder"
    request_type: str   # tipo del mensaje de entrada,  ej: "GetCartRequest"
    response_type: str  # tipo del mensaje de salida,   ej: "Cart"
```

Representa un **método RPC individual** tal como está declarado en el `.proto`. Cada servicio expone uno o más de estos.

```python
@dataclass
class Service:
    name: str
    methods: list[RpcMethod] = field(default_factory=list)
```

Agrupa el nombre del servicio con todos sus métodos. `field(default_factory=list)` evita el clásico bug de Python donde una lista mutable como valor por defecto es compartida entre todas las instancias.

```python
@dataclass
class CallEdge:
    caller: str       # servicio que inicia la llamada,  ej: "Frontend"
    callee: str       # servicio que recibe la llamada,  ej: "CartService"
    method: str       # nombre del RPC invocado,         ej: "GetCart"
    source_file: str  # ruta del archivo donde se detectó
```

Representa una **relación de dependencia en tiempo de ejecución**: A llama a B para hacer X.

---

## 4. Paso 1 — Parser del archivo `.proto`

```python
SERVICE_BLOCK_RE = re.compile(r'service\s+(\w+)\s*\{([^}]+)\}', re.DOTALL)
RPC_RE           = re.compile(r'rpc\s+(\w+)\s*\((\w+)\)\s*returns\s*\((\w+)\)')
```

### Por qué regex y no un parser de Protobuf real

Usar `protoc` o la librería `grpc_tools.protoc` hubiera requerido instalar el compilador de Protocol Buffers, manejar plugins, y ejecutar subprocesos. Para el objetivo de Phase 1 — extraer nombres de servicios y firmas de RPCs — regex es suficiente y elimina dependencias externas.

**`SERVICE_BLOCK_RE`** captura dos grupos:
- Grupo 1: el nombre del servicio (`\w+` después de `service`)
- Grupo 2: todo el cuerpo entre `{` y `}` (`[^}]+` con `re.DOTALL` para capturar saltos de línea)

**`RPC_RE`** dentro del cuerpo captura tres grupos:
- Grupo 1: nombre del método (`GetCart`)
- Grupo 2: tipo del request (`GetCartRequest`)
- Grupo 3: tipo del response (`Cart`)

```python
def parse_proto(proto_path: Path) -> list[Service]:
    text = proto_path.read_text(encoding="utf-8")
    services = []
    for match in SERVICE_BLOCK_RE.finditer(text):
        svc_name = match.group(1)
        svc_body = match.group(2)
        methods = [
            RpcMethod(m.group(1), m.group(2), m.group(3))
            for m in RPC_RE.finditer(svc_body)
        ]
        services.append(Service(name=svc_name, methods=methods))
    return services
```

El flujo es de dos pasadas: primero extraer cada bloque `service { }`, luego dentro de cada bloque encontrar todos los `rpc`. Esto es importante porque `RPC_RE` solo se aplica dentro del cuerpo del servicio correcto.

---

## 5. Paso 2 — Escáner de código fuente (detección de llamadas)

### El problema de la detección automática

Saber que `CartService` *existe* (del proto) no dice quién lo *llama*. Para eso hay que leer el código fuente de cada servicio y buscar dónde se instancia un cliente gRPC.

### Patrones de detección por lenguaje

```python
GO_CLIENT_RE = re.compile(r'pb\.New(\w+ServiceClient)\(')
PY_STUB_RE   = re.compile(r'demo_pb2_grpc\.(\w+ServiceStub)\(')
```

**Go** genera código gRPC con el patrón `pb.NewXxxServiceClient(conn)`. Si encontramos esto en el código del `frontend`, sabemos que `frontend` llama a `XxxService`.

**Python** usa stubs con el patrón `demo_pb2_grpc.XxxServiceStub(channel)`.

Node.js y Java no se escanean porque sus clientes gRPC se inicializan de formas más variadas y no aportan nueva información respecto a `KNOWN_CALLS` (que ya los cubre).

### Mapeo de archivos a servicios

```python
SERVICE_SRC_MAP = {
    "frontend":              "Frontend",
    "checkoutservice":       "CheckoutService",
    ...
}

def detect_caller(file_path: Path) -> str | None:
    for key, svc in SERVICE_SRC_MAP.items():
        if key in str(file_path):
            return svc
    return None
```

El truco es simple: el path del archivo contiene el nombre del directorio del servicio. `src/frontend/main.go` → el caller es `Frontend`. Esto es robusto porque la estructura de directorios del proyecto es estable.

### Deduplicación de aristas

```python
existing = {(e.caller, e.callee) for e in edges}
if (caller, callee) not in existing:
    edges.append(...)
```

Un servicio puede instanciar el cliente gRPC en múltiples archivos (inicialización, helpers, handlers). Sin deduplicación, el grafo tendría aristas duplicadas que distorsionarían consultas de conteo o visualización.

---

## 6. Paso 3 — `KNOWN_CALLS`: verdad de tierra, no inferencia

```python
KNOWN_CALLS: list[tuple[str, str, list[str]]] = [
    ("Frontend",        "CurrencyService",      ["GetSupportedCurrencies", "Convert"]),
    ("Frontend",        "CartService",          ["GetCart", "EmptyCart", "AddItem"]),
    ("CheckoutService", "PaymentService",       ["Charge"]),
    ...
]
```

### Por qué no confiar solo en el escáner automático

El escáner del Paso 2 detecta *si* A llama a B, pero no sabe *cuál método RPC específico* invoca A en B. Para saber que `Frontend` llama `GetCart` (y no solo `CartService` en general), hay que leer el código de llamada — lo cual requiere un análisis más profundo del flujo de control.

`KNOWN_CALLS` es una tabla declarativa extraída leyendo `frontend/rpc.go` y `checkoutservice/main.go`. Es **ground truth** (verdad de tierra): se construyó una vez manualmente y será la fuente de verdad hasta que Phase 3 automatice este análisis con SPADE.

### Ventaja de este diseño

Separar el *descubrimiento automático* (Paso 2) de la *verdad declarativa* (Paso 3) permite:
1. Usar el escáner como **validación cruzada**: si detecta un par que no está en `KNOWN_CALLS`, puede ser un bug o una llamada nueva.
2. Evolucionar ambos independientemente.

---

## 7. Paso 4 — Generador de Cypher

```python
SERVICE_META = {
    "Frontend":    {"language": "Go",     "port": 8080, "db": None},
    "CartService": {"language": "C#",     "port": 7070, "db": "Redis"},
    ...
}
```

Esta tabla enriquece los nodos del grafo con metadatos extraídos de `kubernetes-manifests.yaml`: lenguaje de implementación, puerto gRPC, y base de datos asociada (si la hay).

### Estructura del Cypher generado

El output Cypher tiene 4 secciones:

#### a) Limpieza del grafo
```cypher
MATCH (n) DETACH DELETE n;
```
Garantiza idempotencia: ejecutar el script dos veces produce el mismo grafo, no duplicados.

#### b) Nodos de servicio
```cypher
CREATE (:CartService {name: "CartService", language: "C#", port: 7070, db: "Redis"});
```
Cada servicio es un nodo con su nombre como label (permite queries como `MATCH (n:CartService)`). Los metadatos son propiedades del nodo.

#### c) Nodos de método RPC y relación `EXPOSES`
```cypher
MATCH (s {name: "CartService"})
CREATE (m:RpcMethod {name: "GetCart", request: "GetCartRequest", response: "Cart"})
CREATE (s)-[:EXPOSES]->(m);
```
Los métodos RPC son nodos de primer nivel, no solo propiedades. Esto permite consultar "¿qué servicios exponen un método que recibe `OrderItem`?" o "¿cuántos métodos tiene cada servicio?".

#### d) Relaciones `CALLS`
```cypher
MATCH (a {name: "Frontend"}), (b {name: "CartService"})
CREATE (a)-[:CALLS {method: "GetCart", protocol: "gRPC"}]->(b);
```
Las aristas llevan propiedades (`method`, `protocol`). Esto permite consultas como "¿qué métodos usa `Frontend` para hablar con `CartService`?" directamente en la arista, sin navegar a nodos intermedios.

#### e) Nodos de base de datos y relación `OWNS_DB`
```cypher
MATCH (s {name: "CartService"})
CREATE (db:Database {name: "CartService_db", engine: "Redis"})
CREATE (s)-[:OWNS_DB]->(db);
```
Solo se crean para servicios que tienen `db != None`. El agente puede usar esto para razonar sobre fallos de persistencia: "si Redis cae, ¿qué servicios se ven afectados?".

---

## 8. Paso 5 — Ejecución contra Memgraph

```python
def execute_on_memgraph(cypher: str):
    from neo4j import GraphDatabase
    driver = GraphDatabase.driver("bolt://localhost:7687", auth=("", ""))
    with driver.session() as session:
        for statement in cypher.split(";"):
            stmt = statement.strip()
            if stmt and not stmt.startswith("//"):
                session.run(stmt)
    driver.close()
```

### Por qué el driver de Neo4j para Memgraph

Memgraph es 100% compatible con el protocolo Bolt y el lenguaje Cypher de Neo4j. Usar el driver oficial de Neo4j (`pip install neo4j`) evita depender de un driver separado de Memgraph.

### El split por `;`

El string Cypher generado concatena múltiples statements separados por `;`. El loop los divide y ejecuta uno por uno, saltando líneas vacías y comentarios (`//`). Esto es necesario porque el driver de Neo4j no acepta múltiples statements en una sola llamada a `session.run()`.

---

## 9. Función `main()` — Orquestador

```python
def main():
    parser = argparse.ArgumentParser(...)
    parser.add_argument("--output",  choices=["cypher", "json"], default="cypher")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
```

Tres modos de uso:

| Comando | Qué hace |
|---|---|
| `python phase1_proto_parser.py` | Genera Cypher, lo imprime y guarda en `phase1_knowledge_graph.cypher` |
| `python phase1_proto_parser.py --output json` | Genera JSON del grafo (útil para debugging o integración con otras herramientas) |
| `python phase1_proto_parser.py --execute` | Genera Cypher y lo ejecuta directamente en Memgraph local |

El modo JSON es especialmente útil en desarrollo: permite ver la estructura completa del grafo sin necesitar una instancia de Memgraph corriendo.

---

## 10. Por qué se diseñó así (decisiones de arquitectura)

### Sin dependencias externas para parsear el proto

Usar `protoc` o `grpc_tools` requeriría instalar el compilador de Protobuf. Regex es suficiente para el subconjunto de sintaxis proto que necesitamos y elimina una dependencia de build complicada.

### Separar detección automática de verdad declarativa

El escáner automático (`scan_calls`) es útil como validación pero no es suficientemente preciso para saber qué métodos específicos se invocan. `KNOWN_CALLS` es explícito, verificable y extensible sin cambiar la lógica de parsing. Esta separación sigue el principio de que **el conocimiento derivable automáticamente y el conocimiento declarado explícitamente deben vivir en lugares distintos**.

### Nodos para métodos RPC, no solo propiedades

Se podría haber guardado los métodos como una lista en la propiedad del nodo servicio. Pero hacerlos nodos separados con relación `EXPOSES` permite consultas de grafo mucho más ricas: encontrar servicios que comparten métodos similares, calcular el "surface area" de cada API, rastrear flujos de datos por tipo de request/response.

### Idempotencia con `MATCH (n) DETACH DELETE n`

El script puede ejecutarse N veces sin efectos secundarios acumulativos. Esto es crítico en un entorno de desarrollo donde el proto puede cambiar y el grafo necesita ser regenerado.

### Guardar el Cypher a archivo

`phase1_knowledge_graph.cypher` es un artefacto que puede ser:
- Versionado en git (snapshot del grafo de conocimiento)
- Revisado manualmente para verificar corrección
- Ejecutado directamente con la CLI de Memgraph sin Python

---

## 11. Grafo resultante — estructura visual

```
[Frontend] ──CALLS {method:"GetCart"}──────────────────► [CartService]
    │                                                          │
    │                                                          │
    ├──CALLS {method:"PlaceOrder"}──────► [CheckoutService]   └──OWNS_DB──► [Database {engine:"Redis"}]
    │                                          │
    ├──CALLS {method:"ListProducts"}──► [ProductCatalogService]
    │                                          ▲
    │                                          │
    └──CALLS {method:"GetAds"}──────────► [AdService]     [RecommendationService] ──CALLS──┘

[CartService] ──EXPOSES──► [RpcMethod {name:"GetCart", request:"GetCartRequest", response:"Cart"}]
```

Los nodos principales son los 10 microservicios (más `Frontend`). Los nodos secundarios son `RpcMethod` y `Database`. Las relaciones son `CALLS`, `EXPOSES` y `OWNS_DB`.

---

## 12. Limitaciones conocidas y evolución hacia Phase 2/3

| Limitación | Impacto | Plan futuro |
|---|---|---|
| `KNOWN_CALLS` es manual | Si se agrega un nuevo RPC, hay que actualizar la tabla a mano | Phase 3 (SPADE) automatiza el análisis de flujo de control |
| No se escanean Node.js ni Java | Posibles llamadas no detectadas en `currencyservice`, `paymentservice`, `adservice` | Extender `scan_calls` con patrones para `@grpc/grpc-js` y gRPC Java |
| No captura llamadas condicionales | Una llamada que solo ocurre en ciertos paths de código aparece igual que una siempre-activa | Requiere análisis estático más profundo (fuera del scope de Phase 1) |
| Sin pesos en aristas | No hay frecuencia estimada de llamada (QPS) | Phase 2 puede enriquecer las aristas con métricas de Prometheus |
| Regex frágil ante cambios de estilo | Si el proto usa streaming (`stream XxxRequest`) el regex captura el tipo incorrectamente | Extender `RPC_RE` para detectar y marcar métodos streaming |

---

*Generado como documentación de tesis — Phase 1, Step 1.*
*Autor del script: Claude (Huston) + Roland Dávila, 2026.*
