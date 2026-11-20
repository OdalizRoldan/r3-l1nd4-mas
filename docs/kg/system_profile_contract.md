# System Profile: contrato de entrada y procedimiento de porteo (spec 003)

Los extractores del KG (`agent/kg_pipeline/phase{1,2,3}_*.py`) son parsers
genericos. Todo el conocimiento especifico del sistema bajo estudio vive en un
perfil declarativo: `config/system_profile.yaml` (196 lineas para Online
Boutique). Portar el pipeline a otro sistema que cumpla el contrato de entrada
= escribir otro perfil, cero cambios de codigo.

## 1. Contrato de entrada: que debe cumplir un sistema para ser perfilable

- **X — Interfaces en protobuf/gRPC.** Un archivo IDL proto3 que define los
  servicios y sus metodos RPC (`system.proto_file`). La instanciacion de
  clientes gRPC en el codigo fuente debe ser detectable con una regex por
  lenguaje (`conventions.client_patterns`); el pipeline trae globs para Go,
  Python, C#, Java y Node.
- **Y — Manifests k8s declarativos con dependencias descubribles.** Documentos
  `Deployment` cuyos env vars revelan las dependencias entre servicios: un
  sufijo convencional (`conventions.dep_env_var_suffix`, p. ej. `_SERVICE_ADDR`
  con valor `host:puerto`) mas casos especiales declarados
  (`conventions.special_env_vars`, p. ej. `REDIS_ADDR`, `DB_HOST`).
- **Z — Persistencia identificable por servicio.** Cada servicio con estado
  declara su engine (`services.<Name>.db`); el esquema se obtiene por
  introspeccion viva (PostgreSQL via information_schema, Redis via SCAN) o, si
  no es alcanzable, desde el DDL/key-pattern curado del perfil, con flag de
  certeza (`live | inferred | static`).

Un sistema que no cumpla alguna clausula requiere extension del parser, no solo
perfil — p. ej. service discovery via Consul/ConfigMaps (viola Y) o interfaces
Thrift/REST (viola X). Eso es trabajo de Etapa 2 y se declara como limitacion.

## 2. Que contiene el perfil (esquema)

| Seccion | Contenido | Consumidor |
|---|---|---|
| `system` | Rutas del repo bajo estudio (proto, src, manifests) | fases 1-3 |
| `conventions` | Regex de clientes, sufijo/especiales/skip de env vars | fases 1-2 |
| `services` | Registro canonico: src_dir, k8s_host, deployment, language, port, db. El orden define el orden de emision de nodos | fases 1-2 |
| `non_graph_workloads` | Deployments sin nodo en el KG (p. ej. loadgenerator) | fase 2 |
| `infrastructure` | Hosts de persistencia -> engine | fase 2 |
| `ground_truth.calls` | Llamadas curadas (caller, callee, metodos) — unica copia; la fase 1 las emite y la fase 2 las cross-valida | fases 1-2 |
| `persistence` | DDL inferido de PG, key pattern de Redis, ruta del JSON; campos `evidence` citan el fuente del que se curo | fase 3 |
| `memgraph`, `output` | Bolt URI y directorio de salida Cypher | fases 1-3 |
| `rename_map` | Canonico -> alias, aplicado al cargar (perfiles perturbados) | cargador |

Validacion: `agent/kg_pipeline/system_profile.py` (cargador) es fail-fast — la
clave faltante o la referencia cruzada rota abortan senalando la clave. Selftest:
`uv run python agent/kg_pipeline/system_profile.py --selftest`.

## 3. Honestidad metodologica: que es automatico y que es curado

La instanciacion de un perfil es **semi-automatica**: el parsing de proto,
manifests y JSON es automatico; `ground_truth.calls` (que metodo invoca quien) y
el DDL inferido de PostgreSQL se curan leyendo el codigo fuente, con el origen
citado en `evidence`. La fase 2 cross-valida lo curado contra lo declarado en
los manifests y reporta discrepancias. Esta distincion se declara en la tesis:
el aporte es el metodo (taxonomia general + perfil declarativo + verificacion
cruzada), no un extractor universal.

## 4. Procedimiento de porteo a otro sistema

1. Verificar el contrato (seccion 1) sobre el repo candidato.
2. Copiar `config/system_profile.yaml` y reescribir: rutas (`system`), regex de
   clientes segun el codegen del sistema (`conventions.client_patterns`),
   registro de servicios, hosts de infraestructura.
3. Curar `ground_truth.calls` leyendo el codigo de los callers (o partir de la
   deteccion automatica de la fase 1 y refinar). Curar `persistence` si las DBs
   no son introspectables en vivo.
4. Correr las 3 fases con `--profile <nuevo>.yaml` y revisar la
   cross-validacion de la fase 2 (discrepancias = errores de curacion o
   dependencias muertas).

Esfuerzo de referencia: el perfil de Online Boutique (10 servicios, 3 engines de
persistencia) son 196 lineas declarativas; la curacion del ground truth fue el
grueso del trabajo manual.

## 5. Receta: perfil perturbado (benchmark v2, prueba de contaminacion)

Para medir grounding-vs-memoria (el agente razona sobre el KG o recita topologia
memorizada de su training data?):

1. Copiar el perfil real; anadir `rename_map: {CartService: ServiceA, ...}` con
   los renombres deseados.
2. Apuntar `output.cypher_dir` a un directorio aparte para no pisar
   `knowledge_graph/`.
3. Correr las 3 fases con `--profile` y poblar un Memgraph con `--execute`
   (idealmente otro contenedor o tras snapshot del real — recordar que la fase 1
   ejecuta `MATCH (n) DETACH DELETE n`).
4. La perturbacion de logs y queries de evaluacion NO la cubre el perfil: es
   parte del diseno del benchmark v2 (los logs mencionan nombres de servicios y
   deben renombrarse con el mismo mapa).

Verificado (spec 003, CA4): con `rename_map: {CartService: ServiceA}` el Cypher
generado contiene 11 ocurrencias de `ServiceA` y cero de `CartService`.

## 6. Equivalencia con el KG congelado

El refactor (spec 003) se verifico contra salida golden pre-refactor: JSON
byte-identico en las 3 fases y Cypher equivalente como conjunto de statements
(el orden de nodos de la fase 1 no era determinista antes; ahora sigue el orden
del perfil). El KG en Memgraph no se regenero — sigue siendo el congelado de la
evaluacion (constitution §3.6).

## 7. Enmiendas tras el porte al OpenTelemetry Demo (spec 005)

El primer porte real a un segundo sistema destapo que el contrato y el esquema
estaban sobreajustados al sistema del que se extrajeron. Registro completo en
`docs/kg/porte_otel_demo.md`. Cambios al contrato:

**Clausula Y — matiz.** Los manifests pueden no venir publicados: el
OpenTelemetry Demo 3.0.0 los retiro del repositorio y hay que generarlos con
`helm template`. Renderizar y versionar la salida cumple la clausula y ademas
favorece la reproducibilidad.

**Clausula Z — caso multi-consumidor (nuevo).** El contrato asumia un motor por
servicio. Cuando varios servicios comparten un motor, la regla de propiedad es
**autoridad de escritura**: `OWNS_DB` para quien puede escribir, `USES_DB` para
quien solo lee. Es leible del DDL (los `GRANT`) y ademas introspectable. Se
expresa con `services.<Name>.db` presente o `null`.

**Claves nuevas del perfil**, todas opcionales y retrocompatibles:

| Clave | Para que |
|---|---|
| `conventions.client_globs` | Glob por lenguaje fuera de la tabla de la fase 1 |
| `conventions.special_env_vars.<VAR>.parse: dsn` | Host desde una cadena de conexion, en sus dos formas |
| `ground_truth.calls[].protocol` | Protocolo real de la llamada (default `gRPC`) |
| `persistence.postgres.schemas` | Esquemas a introspeccionar (default `["public"]`) |
| `persistence.{postgres,redis,json}` | Ahora **opcionales**: se declara solo lo que el sistema usa |
| `services.<Name>.port` | Ahora opcional: hay servicios que no escuchan |

**Precedencia de reglas.** Las env vars de `special_env_vars` se evaluan **antes**
que el sufijo convencional. Con un sufijo corto (`_ADDR`) una especial puede
terminar en el, y la regla generica se la comeria.

**Dependencia nueva.** La introspeccion viva de PostgreSQL requiere `psycopg2`,
que no era dependencia del proyecto: el camino vivo nunca se habia ejecutado.
