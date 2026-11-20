# Tasks — 005 · Perfil del OpenTelemetry Demo

> Version 2 documentation: `docs/mas-v2.md` records the completed port, historical evidence, limitations and the deferred redesign of the evaluation protocol. No new MAS-vs-RAG evaluation is included in this milestone.

> **Fuente de verdad** de las tareas del feature. Jira la espeja. ID = `OTEL-NNN`.
> Cada tarea lleva su **Done** verificable. Gobernado por `spec.md` / `plan.md`.

**Leyenda:** `[ ]` pendiente · `[~]` en progreso · `[x]` hecho · `[!]` bloqueada.

---

## O-M1 — Red de seguridad e infraestructura → **CA2**

- [x] **OTEL-001** Registrar el estado del KG congelado y respaldar su volumen
  antes de tocar nada: conteo de nodos y aristas contra `:7687`, y copia del
  volumen `memgraph_data`.
  **Done:** conteo `73 / 85` verificado por Cypher (19-08-26). `CREATE SNAPSHOT`
  forzado antes de copiar, y backup en
  `~/memgraph-v1-backup/memgraph_v1_online_boutique_20260819.tar.gz` (1.2 MB)
  con contenido verificado: incluye `snapshots/20260819174631315604_timestamp_12179`,
  el WAL y dos snapshots previos, 227 entradas. Ninguna fase ejecutada. ✓
  *(El volumen ocupa 345.6 MB pero comprime a 1.2 MB: `telemetry`, `settings`,
  `databases` y `auth` son archivos preasignados de RocksDB de 77.6 MB cada uno,
  practicamente vacios. Verificado, no asumido.)*

- [x] **OTEL-002** Levantar la segunda instancia con
  `infrastructure/memgraph-otel/docker-compose.yml` segun `plan.md` §4
  (contenedores, puertos y volumen propios).
  **Done:** verificado desde el host por Bolt, que es la via que usara el perfil:
  `bolt://localhost:7688` -> 0 nodos / 0 aristas; `bolt://localhost:7687` ->
  73 nodos / 85 aristas. Los cuatro contenedores (`memgraph`, `memgraph-lab`,
  `memgraph-otel`, `memgraph-lab-otel`) conviven; mapeo `7688->7687`, `7445->7444`,
  `3001->3000`; volumen `memgraph-otel_memgraph_otel_data`. ✓

## O-M2 — Artefactos congelados → **RF1**

- [x] **OTEL-003** Anadir el submodulo `infrastructure/otel-demo/` fijado a un
  **release** publicado, no a `main`.
  **Done:** `git submodule status` -> `1755859a... (3.0.0)`; `git describe --tags`
  dentro del submodulo -> `3.0.0`. Version anotada en `plan.md` §2. Verificado que
  `pb/demo.proto` (7.4 KB) y `src/` (32 entradas) estan presentes, y que
  `kubernetes/` **no** existe: 3.0.0 elimino los manifests generados del repo. ✓

- [x] **OTEL-004** Renderizar los manifests con `helm template` y versionar la
  salida en el repo (el upstream ya no publica manifests planos).
  **Done:** `infrastructure/otel-demo-manifests/rendered.yaml` (834 KB, 28
  `Deployment`) mas `README.md` con el comando exacto, las versiones fijadas y el
  procedimiento de regeneracion. Renderizado con `alpine/helm` v4.2.4 en
  contenedor —sin instalar nada en el host— desde el chart `0.41.0`, con valores
  por defecto y sin `--set`. Clausula Y confirmada sobre el artefacto real:
  sufijo `_ADDR` con `host:puerto` para gRPC y prefijo `http://` para los tres
  servicios HTTP. ✓
  *(Hallazgo: `DB_CONNECTION_STRING` aparece en DOS formatos segun el lenguaje
  del servicio — ver `plan.md` §5, obliga a `parse: dsn` en vez de `parse: uri`.)*
  *(Hallazgo: ni `accounting` ni `fraud-detection` tienen `*_ADDR` entrante —
  solo se alcanzan por Kafka. Consecuencia de RNF4 registrada abajo.)*

## O-M3 — Perfil y extensiones del cargador → **RF2, RF3, RNF3, CA4**

- [x] **OTEL-005** Escribir la parte automatica de
  `config/system_profile_otel.yaml`: `system`, `conventions` (sufijo `_ADDR`,
  especiales, `skip_env_vars`), registro canonico de servicios,
  `non_graph_workloads` e `infrastructure`, derivados de los manifests
  renderizados.
  **Done:** el YAML carga con el `--selftest` del cargador sin errores de
  validacion; el registro cubre todos los `Deployment` del manifest, cada uno
  como servicio o como workload sin nodo, sin quedar ninguno sin clasificar.
  **Estado:** perfil escrito y clasificacion cerrada — los 28 `Deployment` quedan
  como 13 servicios, 12 workloads sin nodo y 3 hosts de infraestructura
  (`astronomy-db`, `valkey-cart`, `kafka`; este ultimo excluido por RNF4).
  Lenguajes verificados por archivo de build en `src/`. Cuatro servicios
  (`Frontend`, `Accounting`, `FraudDetection`, `Quote`) verificados ausentes de
  `pb/demo.proto`, asi que su nombre canonico es PascalCase del nombre k8s.
  Estuvo bloqueada por `ProfileError: falta la clave 'persistence.json'`
  —verificado ejecutando `load_profile`, no supuesto—; **desbloqueada por
  OTEL-007**. Carga verificada: 13 servicios, 12 workloads sin nodo, 2 hosts de
  infraestructura, `bolt_uri` = 7688, `json_source` = None. ✓
  *(Decision: `agent`, `mcp` y `chatbot` — servicios agenticos nuevos en 3.0.0 —
  van a `non_graph_workloads`: son un subsistema de asistente ajeno al flujo de
  comercio bajo diagnostico y no usan la convencion `_ADDR`.)*
  *(Hallazgo: `FRONTEND_ADDR: frontend:8080` esta declarado DENTRO del propio
  `frontend`; sin `skip_env_vars` habria generado un auto-lazo `Frontend ->
  Frontend`.)*

- [x] **OTEL-006** Calibrar `conventions.client_patterns` para los lenguajes
  nuevos: correr la fase 1 con `--output json` y **sin** `--execute`, comparar los
  clientes detectados contra los servicios que declara el proto, e iterar las
  regex.
  **Done:** cobertura **13 de 15** dependencias declaradas en los manifests (87 %),
  frente a 1 de 15 con los patrones provisionales. Solo cuatro servicios hacen
  llamadas salientes, asi que bastaron patrones para tres lenguajes:
  `pb\.New(\w+ServiceClient)\(` (Go, `checkout/main.go`),
  `new (\w+ServiceClient)\(` (TypeScript, `frontend/gateways/rpc/`) y
  `demo_pb2_grpc\.(\w+ServiceStub)\(` (Python, `recommendation_server.py`).
  Las dos que faltan son HTTP sin cliente que detectar: `Frontend -> Shipping` y
  `Shipping -> Quote`. Tabla completa en `docs/kg/porte_otel_demo.md` §9.
  **CA4 re-verificado** tras tocar la fase 1: las tres salidas siguen
  byte-identicas a la linea base; `--selftest` ALL GREEN. ✓
  *(Hallazgo H8: `LANG_GLOBS` estaba fijado en codigo y saltaba los lenguajes
  desconocidos EN SILENCIO. Extendido con `conventions.client_globs` + aviso por
  stderr. Es el modo de fallo mas peligroso encontrado: los otros abortan, este
  devolvia un grafo incompleto sin senal.)*
  *(Hallazgo H9: `checkout` instancia un cliente gRPC de Email que no usa — la
  llamada real es HTTP. La deteccion automatica acierta la arista y falla el
  protocolo.)*

- [x] **OTEL-007** Extender el cargador con las **tres** generalizaciones que el
  porte destapo, y verificar que no rompen nada. Pasa a ejecutarse ANTES de la
  verificacion de OTEL-005, que depende de ella.
  1. `parse: dsn` en `special_env_vars` (`plan.md` §5): extrae el host de una
     cadena de conexion en sus dos formas estandar (netloc si hay `://`, clave
     `Host=` entre pares `;` si no), descartando credenciales.
  2. **Bloques de persistencia opcionales.** Hoy `_build` exige
     `persistence.{postgres,redis,json}` y ademas valida que `json_source`
     exista en disco. El esquema codifica la triada exacta de Online Boutique:
     un sistema con otra mezcla de motores no es expresable. Deben derivarse de
     los engines declarados en `infrastructure` / `services.*.db`.
  3. `services.*.port` debe admitir servicios que no exponen puerto. Hoy es
     `int(_req(...))`; `Accounting` y `FraudDetection` no declaran
     `containerPort`. Mitigado de momento con `port: 0` en el perfil; evaluar si
     conviene permitir `null` explicito.
  **Done:** las tres implementadas. `load_profile('config/system_profile_otel.yaml')`
  carga sin error; `dsn_host()` resuelve los DOS formatos reales del manifest a
  `astronomy-db`; `--selftest` ALL GREEN; y **CA4 verificado**: las tres fases con
  el perfil de Online Boutique producen `--output json` **byte-identico** a la
  linea base capturada antes de tocar codigo (el golden de 003 vivia en un
  scratchpad de otra sesion, asi que se regenero primero). Coste real: +105 / −38
  lineas en `system_profile.py`, `phase2_manifest_parser.py` y
  `phase3_db_schema_extractor.py`. Registro RF7 completo en
  `docs/kg/porte_otel_demo.md`. ✓
  *(Hueco residual: `generate_cypher` quedo con guarda para "sin JSON" pero no
  para "sin Redis" — documentado en el §6 de ese informe, no oculto.)*

## O-M4 — Curacion del ground truth → **RF2, RF4**

- [x] **OTEL-008** Curar `ground_truth.calls` leyendo los callers, partiendo de lo
  que OTEL-006 ya detecto automaticamente. Cada llamada con su `protocol` real:
  gRPC salvo Email, Shipping y Quote, que son HTTP.
  **Done:** **15 llamadas curadas** — 11 gRPC y 4 HTTP — que generan 21 aristas
  `CALLS`. Coinciden exactamente con las 15 dependencias que declaran los
  manifests via `*_ADDR`, lo que la fase 2 cross-validara en OTEL-011. Cada
  llamada lleva su `evidence` con fichero y linea. Perfil: 238 lineas.
  **CA4 re-verificado** tras tocar la fase 1: las tres salidas siguen
  byte-identicas y el Cypher de la v1 conserva sus 20 aristas `protocol: "gRPC"`. ✓
  *(Hallazgo H10: el protocolo estaba fijado como literal `"gRPC"` en el Cypher de
  la fase 1. Con 4 de 15 llamadas HTTP, el grafo habria mentido en el 27 % de sus
  aristas sin forma de corregirlo desde el perfil. Anadido `protocol` opcional por
  llamada, con default `gRPC` retrocompatible.)*
  *(H9 resulto mas amplio: checkout instancia DOS clientes gRPC muertos — Email y
  Shipping — y llama a ambos por HTTP.)*

## O-M5 — Persistencia → **RF6, CA5**

- [x] **OTEL-009** Resolver la persistencia: aplicar la regla de datastore
  compartido de `plan.md` §6 a `astronomy-db` verificandola contra el codigo
  (quien define el esquema), y configurar la introspeccion viva de PostgreSQL y
  Valkey.
  **Done (CA5):** `postgresql.certainty = live`, **4 tablas** introspeccionadas
  con columnas, PK —incluida la compuesta de `accounting.orderitem`— y FK hacia
  `accounting."order"`. PostgreSQL 18.4 levantado como contenedor suelto en el
  puerto 5433 con `src/postgresql/init.sql` montado, para no arrastrar el stack
  completo del demo.
  **Regla RF6 resuelta:** la propuesta del plan ("propietario = quien define el
  esquema") no discriminaba, porque aqui el esquema lo define la infraestructura.
  Criterio final, leido del DDL y ademas introspectable: **propiedad = autoridad
  de escritura**. `Accounting` tiene `SELECT, INSERT, UPDATE` -> `OWNS_DB`;
  `ProductCatalogService` tiene solo `SELECT` -> `USES_DB`. Se expresa sin tocar
  codigo (`db: PostgreSQL` frente a `db: null`).
  **CA4 re-verificado** con el driver ya instalado, que era el riesgo real: las
  tres salidas siguen byte-identicas y el KG de la v1 sigue en 73 nodos. ✓
  *(H11: la introspeccion fijaba `table_schema = 'public'` en codigo; el demo
  particiona en `accounting` y `catalog`, asi que devolvia cero tablas y caia en
  silencio a `inferred`. Anadido `persistence.postgres.schemas`.)*
  *(H12: `psycopg2` nunca fue dependencia del proyecto — el camino de
  introspeccion viva jamas se habia ejecutado. Enmienda de RNF5.)*
  *(Valkey queda `inferred`: sin trafico no hay claves que escanear. El patron se
  curo desde `ValkeyCartStore.cs` y resulto distinto al de Online Boutique — aqui
  el carrito es un HASH con campo `cart`, no una clave string.)*

## O-M6 — Ejecucion y verificacion → **CA1, CA2, CA3, CA6**

- [x] **OTEL-010** Ejecutar las tres fases con
  `--profile config/system_profile_otel.yaml --execute` contra `:7688`, en orden.
  **Done (CA1):** grafo poblado en `:7688` — **67 nodos y 76 aristas**. Preflight
  ejecutado antes de la primera escritura: ambos perfiles impresos con su
  `bolt_uri` y `cypher_dir` para confirmar que el destino era 7688.
  Aristas: HAS_COLUMN 25, CALLS 21 (16 gRPC + 5 http), EXPOSES 20, HAS_TABLE 4,
  USES_DB 2, OWNS_DB 2, HAS_SCHEMA 1, HAS_FIELD 1.
  **RF6 verificado en el grafo:** `ProductCatalogService -USES_DB->` apunta al
  MISMO nodo `Database` que `Accounting -OWNS_DB->`; el datastore compartido queda
  bien modelado estructuralmente.
  **H6 confirmado empiricamente:** `FraudDetection` es el unico nodo aislado del
  grafo, exactamente como se predijo al dejar Kafka fuera.
  **CA2 y CA4 re-verificados** tras tocar las tres fases: v1 en 73/85 y las tres
  salidas byte-identicas. ✓
  *(Tres bugs reales destapados en esta corrida, ninguno visible con Online
  Boutique: H13 `parse_host_port` reventaba con `http://email:8080`; H14 los
  nombres cualificados por esquema producian identificadores Cypher ilegales;
  H15 el troceado por `;` ignoraba las comillas y partia sentencias con `;` en
  un literal — bug latente en las TRES fases desde el principio.)*
  *(Dos hallazgos NO corregidos, documentados como deuda: H16 `FeatureFlagService`
  entra al grafo pese a que `flagd` es `non_graph_workload`; H17 los nodos
  `Database` se nombran `<Servicio>_db`, enganoso con un motor compartido —
  corregirlo renombraria nodos del grafo v1 congelado y rompe CA4.)*

- [x] **OTEL-011** Revisar la cross-validacion de la fase 2 (curado frente a
  manifests).
  **Done (CA3):** **15 de 15 pares confirmados y cero discrepancias** tras
  corregir H18. Resumen final: 18 dependencias (15 gRPC, 3 DB).
  La primera corrida reporto una discrepancia —`CartService -> Redis`, presente
  en manifests y ausente del codigo— que **resulto ser un bug del pipeline, no un
  error de curacion**: H18. Corregido y re-verificado; el grafo pasa de 76 a 77
  aristas al recuperar el `USES_DB` que faltaba.
  CA4 y CA2 re-verificados: tres salidas byte-identicas, v1 en 73/85. ✓
  *(La cross-validacion justifico su existencia: su unico hallazgo fue un bug
  real de la fase 2, no una discrepancia de curacion.)*

- [x] **OTEL-012** Verificacion integral y documento del porte.
  **Done — los seis criterios verificados de una pasada:**
  | CA | Resultado |
  |---|---|
  | CA1 | grafo OTel: 67 nodos, 77 aristas, 20 `RpcMethod` |
  | CA2 | v1 intacta: 73 / 85 |
  | CA3 | 15/15 pares confirmados, 0 discrepancias |
  | CA4 | tres salidas byte-identicas a la linea base |
  | CA5 | `SchemaTable.certainty` = `live` (unico valor presente) |
  | CA6 | `docs/kg/porte_otel_demo.md`, 437 lineas, 18 hallazgos |

  `CLAUDE.md` actualizado con la tabla de los dos sistemas y sus instancias
  separadas de Memgraph. `docs/kg/system_profile_contract.md` enmendado (§7):
  matiz a la clausula Y (manifests que hay que renderizar), caso
  multi-consumidor de la clausula Z con la regla de autoridad de escritura, las
  seis claves nuevas del perfil, la precedencia de reglas y la dependencia
  `psycopg2`. ✓

---

*Nota de fairness: este feature no toca el MAS, el baseline ni la evaluacion
(RNF2). El KG congelado de Online Boutique no se regenera ni se modifica
(constitution §3.6, RNF1): el grafo nuevo vive en una instancia separada y CA2 lo
verifica antes y despues. Kafka queda fuera del grafo (RNF4). El corpus RAG, los
escenarios de fallo y el benchmark del sistema nuevo son alcance de la spec 006.*

---

## Cierre del feature (20-08-26)

**Los seis criterios de aceptacion en verde.** El pipeline construye el grafo de
un segundo sistema real sin que ningun identificador del OpenTelemetry Demo entre
en el codigo.

El reclamo de 003 —*cero cambios de codigo*— **no sobrevivio al examen**: hicieron
falta **diez generalizaciones** (H1, H2, H3, H8, H10, H11, H13, H14, H15, H18) en
cuatro archivos del pipeline. Cuatro de ellas eran **bugs latentes** que Online
Boutique no podia destapar por no ejercitar el caso. El enunciado que lo
sustituye esta en `docs/kg/porte_otel_demo.md` §3 y §11.

Dos hallazgos quedan sin corregir a proposito (H16, H17): arreglarlos cambiaria
el grafo v1 congelado y rompe CA4. Declarados, no escondidos.

Siguiente: **spec 006-otel-evaluacion** — corpus RAG, escenarios de fallo via los
13 feature flags del demo, y comparacion pareada bajo las mismas reglas de
fairness de la constitucion §3.
