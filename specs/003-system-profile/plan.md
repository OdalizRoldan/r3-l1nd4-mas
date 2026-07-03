# Plan — 003 · System Profile (COMO)

> Implementa `spec.md`. Gobernado por `specs/constitution.md`.

## 1. Inventario del conocimiento especifico del sistema (que migra al perfil)

| # | Hoy (script : simbolo) | Clave del perfil |
|---|---|---|
| 1 | phase1 : `REPO_ROOT/PROTO_FILE/SRC_DIR` (rutas) | `system.repo_path`, `system.proto_file`, `system.src_dir` |
| 2 | phase1 : `GO_CLIENT_RE`, `PY_STUB_RE` (prefijos `pb.`, `demo_pb2_grpc.`) | `conventions.client_patterns` (regex por lenguaje) |
| 3 | phase1 : `SERVICE_SRC_MAP` (dir de src → canonico) | `services.<Name>.src_dir` |
| 4 | phase1 : `KNOWN_CALLS` (caller, callee, metodos) | `ground_truth.calls` |
| 5 | phase1 : `SERVICE_META` (lenguaje, puerto, db) | `services.<Name>.{language,port,db}` |
| 6 | phase1 : servicios extra fuera del proto (Frontend) | derivado: `services` con `in_proto: false` |
| 7 | phase2 : `MANIFESTS_DIR` | `system.manifests_dir` |
| 8 | phase2 : `HOST_TO_CANONICAL` | `services.<Name>.k8s_host` + `infrastructure.<host>.engine` |
| 9 | phase2 : `DEPLOYMENT_TO_CANONICAL` (incl. LoadGenerator) | `services.<Name>.deployment` (+ `non_graph_workloads`) |
| 10 | phase2 : sufijo `_SERVICE_ADDR`, `SPECIAL_ENV_VARS`, `SKIP_ENV_VARS` | `conventions.{dep_env_var_suffix,special_env_vars,skip_env_vars}` |
| 11 | phase2 : `PHASE1_KNOWN_CALLS` (duplicado) | ELIMINADO — se deriva de `ground_truth.calls` |
| 12 | phase3 : rutas (`products.json`, `RedisCartStore.cs`, `main.go`) | `persistence.json.source_file` (las otras dos son constantes muertas: se documentan como `evidence` informativo) |
| 13 | phase3 : `INFERRED_PG_TABLES` (DDL curado, 3 tablas) | `persistence.postgres.inferred_tables` |
| 14 | phase3 : `INFERRED_REDIS_KEY_PATTERN` (hipstershop.Cart) | `persistence.redis.key_pattern` |
| 15 | phase3 : defaults de conexion PG (`checkout_transactions`, user, password) | `persistence.postgres.connection` (la CLI los sigue pudiendo overridear) |
| 16 | phase1/2/3 : `bolt://localhost:7687` (x3) | `memgraph.bolt_uri` |
| 17 | phase1/2/3 : rutas de salida `knowledge_graph/*.cypher` | `output.cypher_dir` |

Nota (hallazgo de la lectura): `REDIS_STORE_CS` y `CHECKOUT_MAIN_GO` en fase 3 se
definen pero **no se usan** (el DDL y el key pattern son constantes curadas; los
comentarios los citan como evidencia). En el perfil se conservan como
`persistence.*.evidence` (informativo, no parseado) para no perder la trazabilidad.

## 2. Esquema del perfil (`config/system_profile.yaml`)

```yaml
profile_version: 1
system:
  name: online-boutique
  repo_path: infrastructure/k8s-cluster      # relativo a la raiz del repo
  proto_file: protos/demo.proto              # relativo a repo_path
  src_dir: src
  manifests_dir: kubernetes-manifests

conventions:
  client_patterns:                           # deteccion de clientes gRPC en fuente
    go:     'pb\.New(\w+ServiceClient)\('
    python: 'demo_pb2_grpc\.(\w+ServiceStub)\('
  client_suffixes: [Client, Stub]            # normalizacion a nombre canonico
  dep_env_var_suffix: _SERVICE_ADDR
  special_env_vars:
    REDIS_ADDR: {default_host: redis-cart, dep_type: redis}
    DB_HOST:    {default_host: postgres-checkout, dep_type: postgres}
  skip_env_vars: [SHOPPING_ASSISTANT_SERVICE_ADDR]

services:                                    # registro canonico (unica fuente)
  Frontend:              {src_dir: frontend, k8s_host: frontend, deployment: frontend,
                          language: Go, port: 8080, db: null, in_proto: false}
  CartService:           {src_dir: cartservice, k8s_host: cartservice,
                          deployment: cartservice, language: "C#", port: 7070, db: Redis}
  # ... los 10 servicios
non_graph_workloads: [loadgenerator]         # deployments sin nodo en el KG

infrastructure:                              # hosts que no son servicios
  redis-cart:        {engine: Redis}
  postgres-checkout: {engine: PostgreSQL}

ground_truth:
  calls:                                     # curado leyendo el codigo (unica copia)
    - {caller: Frontend, callee: CurrencyService,
       methods: [GetSupportedCurrencies, Convert]}
    # ... las 14 entradas de KNOWN_CALLS

persistence:
  postgres:
    database: checkout_transactions
    connection: {host: localhost, port: 5432, user: admin_db, password: secretpassword}
    evidence: src/checkoutservice/main.go
    inferred_tables:                         # DDL curado (certainty=inferred)
      - name: orders
        columns:
          - {name: order_id, data_type: UUID, nullable: false, is_primary_key: true,
             note: "uuid.NewUUID() from PlaceOrder"}
          # ... columnas completas de las 3 tablas
  redis:
    evidence: src/cartservice/src/cartstore/RedisCartStore.cs
    key_pattern:
      pattern: "<user_id>"
      key_type: string
      value_encoding: protobuf
      value_proto_type: hipstershop.Cart
      value_fields: [...]                    # estructura actual identica
  json:
    source_file: src/productcatalogservice/products.json

memgraph: {bolt_uri: "bolt://localhost:7687"}
output:   {cypher_dir: knowledge_graph}

rename_map: {}                               # canonico -> alias (perfiles perturbados)
```

## 3. Cargador (`agent/kg_pipeline/profile.py`)

- Dataclasses tipadas (`SystemProfile`, `ServiceEntry`, `GroundTruthCall`, ...) +
  `load_profile(path) -> SystemProfile`.
- **Validacion fail-fast** (mensaje con la clave ofensora): claves obligatorias;
  `ground_truth.calls[*].{caller,callee}` ∈ `services`; `services.*.db` ∈ engines
  de `infrastructure` (o null); regex de `client_patterns` compilables;
  `rename_map` solo mapea canonicos existentes y sin colisiones.
- **`rename_map` se aplica al cargar**: el resto del pipeline solo ve nombres ya
  renombrados (registro, ground truth, y `canonical()`); un unico punto de
  aplicacion evita renombres parciales.
- Helpers que sustituyen los dicts actuales: `canonical_from_proto(name)`,
  `canonical_from_host(host)`, `canonical_from_deployment(name)`,
  `canonical_from_src(path)` — mismas semanticas que hoy.
- Selftest embebido (`python -m kg_pipeline.profile --selftest`): carga el perfil
  default + 2 perfiles malformados sinteticos (clave faltante, referencia rota) +
  smoke del rename_map. Sin dependencias de red/Memgraph.

## 4. Protocolo de verificacion de equivalencia (golden)

Complicaciones detectadas leyendo el codigo, y su tratamiento:

1. **Fase 1 / Cypher no determinista HOY:** el orden de los nodos sale de iterar
   un `set` (`proto_names`), cuyo orden varia entre procesos (hash aleatorizado).
   → La comparacion de Cypher es por **conjunto de statements normalizados**
   (split por `;`, strip de comentarios y blancos, orden ignorado), no byte a
   byte. Bonus del refactor: iterar en orden del perfil vuelve la salida
   determinista (mejora, no regresion).
2. **Fase 3 / estado vivo:** `live_total_keys` y `live_key_types` de Redis
   cambian entre corridas (el loadgenerator escribe carritos continuamente), y la
   certeza PG depende de si el cluster esta arriba. → Golden y post-refactor se
   corren en la misma sesion y la comparacion **enmascara** esos campos (en JSON:
   `redis.live_stats`; en Cypher: props `live_total_keys`/`live_key_types`).
3. **JSON:** determinista en las 3 fases (orden de archivo/glob sorted/curado) →
   diff byte a byte (con la mascara de fase 3).

Procedimiento: capturar `--output json` y el `.cypher` generado de cada fase ANTES
del primer cambio (scratchpad `golden/`); tras el refactor, correr identico y
comparar con un script de diff (`golden_diff.py`, scratchpad) que aplica las
normalizaciones 1-3. Verde = CA1. Los goldens NO se versionan (artefactos
temporales de verificacion; el procedimiento queda documentado aqui).

## 5. Orden de refactor

1. **PROF-001** golden capture (antes de tocar nada).
2. **PROF-002** perfil YAML completo (transcripcion 1:1 del inventario §1).
3. **PROF-003** cargador + selftest.
4. **PROF-004** fase 1 sobre el perfil (rutas, regex, src map, KNOWN_CALLS,
   SERVICE_META, bolt, salida; iteracion de servicios en orden del perfil).
5. **PROF-005** fase 2 (rutas, mapas host/deployment, env vars especiales;
   cross-check derivado de `ground_truth.calls` — borra `PHASE1_KNOWN_CALLS`).
6. **PROF-006** fase 3 (DDL, key pattern, conexion PG, ruta products.json).
7. **PROF-007** verificacion golden (CA1) + grep de identificadores (CA2).
8. **PROF-008** smoke de rename_map (CA4).
9. **PROF-009** contrato + doc (CA5); actualizar CLAUDE.md (flag `--profile`).

Esfuerzo estimado total: ~1 jornada. Sin llamadas a API en ningun paso.

## 6. Riesgos y mitigaciones

- **Riesgo:** divergencia sutil de semantica al derivar el cross-check de fase 2
  desde `ground_truth.calls` (hoy la copia duplicada podria no coincidir).
  → Mitigacion: PROF-001 captura el golden ANTES; cualquier diferencia aflora en
  PROF-007 y se resuelve mirando cual de las dos copias era la vigente.
- **Riesgo:** el YAML crece (~200 lineas) y se vuelve el se juzga "config
  monstruo". → Aceptado y deseable: ese tamano ES la medida del conocimiento por
  sistema (dato citable en la defensa: "portar = ~200 lineas declarativas").
- **Riesgo:** tocar `--execute` por accidente. → Ningun task lo usa; el KG
  congelado no se regenera (RNF1).
