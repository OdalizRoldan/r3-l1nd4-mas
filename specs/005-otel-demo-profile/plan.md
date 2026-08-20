# Plan — 005 · Perfil del OpenTelemetry Demo (COMO)

> Implementa `spec.md`. Gobernado por `specs/constitution.md`.

## 1. Candidatos evaluados y clausula incumplida

El contrato de entrada (`docs/kg/system_profile_contract.md` §1) exige X (IDL
protobuf/gRPC), Y (manifests k8s con dependencias descubribles por env vars) y Z
(persistencia identificable por servicio). Sistemas publicos evaluados:

| Candidato | Veredicto | Clausula incumplida |
|---|---|---|
| **OpenTelemetry Demo** | **Elegido** | ninguna |
| Train Ticket (FudanSELab) | Descartado | **X** — 40+ servicios Java, REST/Feign, sin proto |
| DeathStarBench · Hotel Reservation | Descartado | **Y** — descubrimiento via Consul, no env vars |
| DeathStarBench · Social Network | Descartado | **X** — interfaces Thrift |
| Sock Shop (Weaveworks) | Descartado | **X** — REST/HTTP; ademas sin mantenimiento |
| Bank of Anthos (Google) | Descartado | **X** — REST + JWT |

Train Ticket es el sistema de referencia de la literatura de RCA (lo usan RCAEval
y trabajos derivados) y triplicaria la escala, pero exige un extractor REST/OpenAPI
— extension del parser, no perfil. Queda declarado como trabajo futuro con la
justificacion ya escrita.

## 2. Mapeo del contrato al sistema elegido

**Versiones fijadas (OTEL-003, OTEL-004).** Citables en el articulo:

| Componente | Version |
|---|---|
| Submodulo `infrastructure/otel-demo` | tag `3.0.0` (2026-07-24), SHA `1755859a` |
| Helm chart `opentelemetry-demo` | `0.41.0` (`appVersion: 3.0.0`) |
| `helm` (imagen `alpine/helm`) | v4.2.4 |

El release 3.0.0 elimino los manifests de k8s del repositorio, de ahi el paso de
renderizado (`infrastructure/otel-demo-manifests/README.md`). Resultado: 28
documentos `Deployment`, 834 KB.

| Clausula | Evidencia en el OpenTelemetry Demo |
|---|---|
| **X** — IDL proto3 | `pb/demo.proto`: `CartService`, `RecommendationService`, `ProductCatalogService`, `ShippingService`, `CurrencyService`, `PaymentService`, `EmailService`, `CheckoutService`, `AdService`, `FeatureFlagService` |
| **X** — clientes detectables | Codegen por lenguaje; requiere `client_patterns` nuevos (§3) |
| **Y** — sufijo convencional | `_ADDR`: `CART_ADDR`, `CHECKOUT_ADDR`, `CURRENCY_ADDR`, `PAYMENT_ADDR`, `PRODUCT_CATALOG_ADDR`, `RECOMMENDATION_ADDR`, `AD_ADDR`, `SHIPPING_ADDR`, `QUOTE_ADDR`, `EMAIL_ADDR` |
| **Y** — especiales | `VALKEY_ADDR: valkey-cart:6379`, `KAFKA_ADDR: kafka:9092`, `DB_CONNECTION_STRING` |
| **Z** — motores | PostgreSQL (`astronomy-db`), Valkey (protocolo Redis), Kafka (fuera de alcance por RNF4) |

**Heterogeneidad de protocolo (RF4).** Nueve servicios hablan gRPC (Ad, Cart,
Checkout, Currency, Fraud Detection, Frontend, Payment, Product Catalog,
Recommendation) y tres hablan HTTP (Email, Shipping, Quote) pese a estar
declarados en el proto. La arista `CALLS` ya tiene propiedad `protocol` en la
taxonomia actual, asi que esto se modela sin cambio de esquema.

**Datastore compartido (RF6).** `accounting` y `product-catalog` apuntan ambos a
`astronomy-db` via `DB_CONNECTION_STRING`. Online Boutique no tiene este caso:
cada servicio con estado tiene motor exclusivo.

## 3. Esquema del perfil nuevo

Misma estructura que `config/system_profile.yaml` (003 §2). Claves que cambian de
valor y las que cambian de forma:

```yaml
profile_version: 1

system:
  name: otel-demo
  repo_path: infrastructure/otel-demo
  proto_file: pb/demo.proto
  src_dir: src
  manifests_dir: ../otel-demo-manifests   # salida de `helm template`, versionada

conventions:
  client_patterns:            # AMPLIA la cobertura actual (go, python)
    go:         '...'
    dotnet:     '...'         # Cart, Accounting
    typescript: '...'         # Frontend
    python:     '...'         # Recommendation
    java:       '...'         # Ad
    kotlin:     '...'         # Fraud Detection
    rust:       '...'         # Shipping
    cpp:        '...'         # Currency
    php:        '...'         # Quote
    ruby:       '...'         # Email
    javascript: '...'         # Payment
  client_suffixes: [Client, Stub]
  dep_env_var_suffix: _ADDR
  special_env_vars:
    VALKEY_ADDR:          {default_host: valkey-cart, dep_type: redis}
    DB_CONNECTION_STRING: {dep_type: postgres, parse: uri}   # ver §5
  skip_env_vars:
    - FLAGD_HOST
    - FLAGD_PORT
    - PROMETHEUS_ADDR
    - AGENT_ADDR
    - MCP_ENDPOINT
    - FRONTEND_PROXY_ADDR
    - KAFKA_ADDR            # RNF4: Kafka fuera del grafo
    - OTEL_EXPORTER_OTLP_ENDPOINT

services:                    # registro canonico; se cierra en OTEL-004
  # ...

non_graph_workloads:         # sin nodo en el KG
  load-generator: LoadGenerator
  flagd: Flagd
  frontend-proxy: FrontendProxy
  image-provider: ImageProvider

infrastructure:
  astronomy-db: {engine: PostgreSQL}
  valkey-cart:  {engine: Redis}

memgraph:
  bolt_uri: bolt://localhost:7688      # instancia separada, ver §4

output:
  cypher_dir: knowledge_graph_otel     # NO pisa knowledge_graph/
```

Los `client_patterns` se calibran en OTEL-005 contra la deteccion automatica de
la fase 1, no se adivinan.

## 4. Infraestructura: segunda instancia de Memgraph

`CLAUDE.md` prohibe `docker run` ad-hoc porque varias instancias colisionan en
`:7687`. El stack nuevo vive en su propio compose con nombres, puertos y volumen
distintos, y **convive** con el de la v1:

| | v1 (congelado) | OTel (nuevo) |
|---|---|---|
| Contenedor DB | `memgraph` | `memgraph-otel` |
| Contenedor Lab | `memgraph-lab` | `memgraph-lab-otel` |
| Bolt | 7687 | **7688** |
| Monitoring | 7444 | **7445** |
| Lab UI | 3000 | **3001** |
| Volumen | `memgraph_data` | `memgraph_otel_data` |

Ubicacion: `infrastructure/memgraph-otel/docker-compose.yml`.

**Salvaguarda obligatoria antes de la primera corrida con `--execute`:** backup del
volumen de la v1. La fase 1 empieza con `MATCH (n) DETACH DELETE n`; un error de
un digito en el puerto del perfil destruye el grafo congelado. El backup es la red,
CA2 es la verificacion.

## 5. Extension prevista del cargador: `DB_CONNECTION_STRING`

Hoy `special_env_vars` asume un valor `host` o `host:puerto` (`REDIS_ADDR`,
`DB_HOST`). El sistema nuevo declara la conexion PostgreSQL como cadena de
conexion — y, **verificado sobre los manifests renderizados, en dos formatos
distintos bajo el mismo nombre de variable**:

| Deployment | Lenguaje | Valor de `DB_CONNECTION_STRING` |
|---|---|---|
| `accounting` | .NET | `Host=astronomy-db;Username=astronomy_user;Password=...;Database=astronomy_db` |
| `product-catalog` | Go | `postgres://astronomy_user:...@astronomy-db/astronomy_db?sslmode=disable` |

Ambos apuntan al mismo host `astronomy-db` — confirmacion empirica del datastore
compartido de RF6 — pero uno usa el formato de palabras clave ADO.NET y el otro
una URI. Un `parse: uri` no cubre el caso.

**Diseno:** campo opcional `parse: dsn` en la entrada de `special_env_vars`. El
cargador extrae el host de una cadena de conexion resolviendo las dos formas
estandar: si contiene `://`, toma el host del netloc; si no, busca la clave
`Host=` entre los pares separados por `;`. Descarta credenciales en ambos casos.
Ausente el campo, el comportamiento es el actual (compatibilidad hacia atras,
RNF3).

Que un mismo sistema declare la misma dependencia en dos formatos segun el
lenguaje del servicio es exactamente el tipo de heterogeneidad que un sistema
polyglot real presenta y que Online Boutique no exhibia. Es hallazgo citable en
CA6, no solo un obstaculo de implementacion.

**Por que esto no rompe el reclamo de 003.** Lo que 003 prohibe es *conocimiento
del sistema bajo estudio en los `.py`* (su CA2: cero identificadores de servicios,
hosts, env vars o tablas en el codigo). `parse: uri` no nombra nada del OTel Demo:
es una forma de expresar una convencion de manifests, declarada en el perfil e
invocable por cualquier sistema. El reclamo defendible pasa de "cero cambios de
codigo" a **"cero conocimiento del sistema en el codigo; las convenciones nuevas
se expresan en el perfil"** — mas debil de titular, mucho mas honesto, y es
precisamente el tipo de hallazgo para el que sirve una prueba de portabilidad.

Toda extension adicional que aparezca se registra igual (RF7) y entra en el
balance de CA6.

## 6. Regla del datastore compartido (RF6)

**Criterio final, validado contra `src/postgresql/init.sql` en OTEL-009.** La
regla que se propuso al escribir el plan ("propietario = quien define el
esquema") resulto no discriminar: aqui **ningun servicio** define el esquema, lo
hace la infraestructura. El DDL ofrece una senal mejor y ademas introspectable:
**propiedad = autoridad de escritura**.

| Esquema | Servicio | Grant a `astronomy_user` | Arista |
|---|---|---|---|
| `accounting` | Accounting | `SELECT, INSERT, UPDATE` | `OWNS_DB` |
| `catalog` | ProductCatalogService | `SELECT` | `USES_DB` |

Se expresa sin tocar codigo: `services.Accounting.db: PostgreSQL` genera
`OWNS_DB` en la fase 1, y `services.ProductCatalogService.db: null` deja que la
fase 2 emita solo `USES_DB` desde `DB_CONNECTION_STRING`.

Criterio original, conservado como referencia:

- **`OWNS_DB`** — el servicio que define o migra el esquema del motor.
- **`USES_DB`** — todo servicio que accede sin definir el esquema.
- Si ningun servicio define el esquema (lo provee la infraestructura, p. ej. un
  script de init del contenedor), **ninguno** obtiene `OWNS_DB` y todos obtienen
  `USES_DB`. La ausencia de propietario es informacion diagnostica valida: un
  motor sin duenio es un punto de fallo sin responsable claro.

La regla se documenta en `porte_otel_demo.md` y se propone como enmienda al
contrato de entrada, que hoy no contempla el caso multi-consumidor.

## 7. Protocolo de verificacion

| CA | Como se verifica |
|---|---|
| CA1 | Las tres fases con `--profile` y `--execute` contra `:7688`; conteo por label y por tipo de arista |
| CA2 | `MATCH (n) RETURN count(n)` y `MATCH ()-[r]->() RETURN count(r)` contra `:7687` -> 73 / 85, **antes y despues** |
| CA3 | Tabla de cross-validacion de la fase 2; toda discrepancia con explicacion escrita |
| CA4 | `--output json` de las tres fases con el perfil de Online Boutique, diff byte a byte contra el golden de la v1 |
| CA5 | `certainty` de los nodos de esquema PG en el grafo nuevo = `live` |
| CA6 | Documento escrito y revisado |

## 8. Riesgos

| Riesgo | Mitigacion |
|---|---|
| La fase 1 borra el grafo congelado | Instancia y puerto separados (§4) + backup del volumen + CA2 antes y despues |
| La curacion de `ground_truth.calls` se desborda (diez lenguajes) | Fase propia (OTEL-006); la calibracion de OTEL-005 acota cuanto cubre la deteccion automatica antes de invertir en lectura manual |
| Extensiones del cargador mas alla de `parse: uri` | RF7 las registra; si superan lo razonable, el resultado honesto es que el contrato necesita enmienda, y eso es un hallazgo publicable |
| El submodulo nuevo cambia bajo los pies | RF1 fija release y versiona los manifests renderizados |
| Herencia con Online Boutique cuestionada por un revisor | El alcance se enuncia como prueba de portabilidad, no como validacion externa (spec §Sistema elegido) |
