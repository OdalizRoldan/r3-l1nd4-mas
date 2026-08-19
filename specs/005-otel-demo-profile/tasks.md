# Tasks — 005 · Perfil del OpenTelemetry Demo

> **Fuente de verdad** de las tareas del feature. Jira la espeja. ID = `OTEL-NNN`.
> Cada tarea lleva su **Done** verificable. Gobernado por `spec.md` / `plan.md`.

**Leyenda:** `[ ]` pendiente · `[~]` en progreso · `[x]` hecho · `[!]` bloqueada.

---

## O-M1 — Red de seguridad e infraestructura → **CA2**

- [ ] **OTEL-001** Registrar el estado del KG congelado y respaldar su volumen
  antes de tocar nada: conteo de nodos y aristas contra `:7687`, y copia del
  volumen `memgraph_data`.
  **Done:** conteo `73 / 85` registrado en la bitacora del dia y backup del
  volumen verificable en disco. Ninguna fase ejecutada todavia.

- [ ] **OTEL-002** Levantar la segunda instancia con
  `infrastructure/memgraph-otel/docker-compose.yml` segun `plan.md` §4
  (contenedores, puertos y volumen propios).
  **Done:** `:7688` acepta conexion Bolt y devuelve grafo vacio; `:7687` sigue
  devolviendo `73 / 85`; ambos stacks corriendo a la vez.

## O-M2 — Artefactos congelados → **RF1**

- [ ] **OTEL-003** Anadir el submodulo `infrastructure/otel-demo/` fijado a un
  **release** publicado, no a `main`.
  **Done:** `git submodule status` muestra el SHA del tag elegido; la version
  queda anotada en `plan.md` §2 para citarla en el articulo.

- [ ] **OTEL-004** Renderizar los manifests con `helm template` y versionar la
  salida en el repo (el upstream ya no publica manifests planos).
  **Done:** directorio de manifests versionado, con un `Deployment` por servicio
  y sus env vars `_ADDR` presentes; el comando exacto que lo genero queda
  documentado para poder reproducirlo.

## O-M3 — Perfil y extensiones del cargador → **RF2, RF3, RNF3, CA4**

- [ ] **OTEL-005** Escribir la parte automatica de
  `config/system_profile_otel.yaml`: `system`, `conventions` (sufijo `_ADDR`,
  especiales, `skip_env_vars`), registro canonico de servicios,
  `non_graph_workloads` e `infrastructure`, derivados de los manifests
  renderizados.
  **Done:** el YAML carga con el `--selftest` del cargador sin errores de
  validacion; el registro cubre todos los `Deployment` del manifest, cada uno
  como servicio o como workload sin nodo, sin quedar ninguno sin clasificar.

- [ ] **OTEL-006** Calibrar `conventions.client_patterns` para los lenguajes
  nuevos: correr la fase 1 con `--output json` y **sin** `--execute`, comparar los
  clientes detectados contra los servicios que declara el proto, e iterar las
  regex.
  **Done:** informe de cobertura por lenguaje (detectados / esperados) y las regex
  finales en el perfil. El resultado —cuanto cubre la deteccion automatica— acota
  el esfuerzo de OTEL-008 y es dato citable del porte.

- [ ] **OTEL-007** Implementar el campo opcional `parse: uri` en
  `special_env_vars` (`plan.md` §5) y verificar que no rompe nada.
  **Done:** `DB_CONNECTION_STRING` resuelve al host `astronomy-db` descartando
  credenciales; el `--selftest` del cargador sigue en verde; y **CA4**: las tres
  fases con el perfil de Online Boutique producen `--output json` byte-identico
  al golden de la v1. Anotar la extension en el registro de RF7.

## O-M4 — Curacion del ground truth → **RF2, RF4**

- [ ] **OTEL-008** Curar `ground_truth.calls` leyendo los callers, partiendo de lo
  que OTEL-006 ya detecto automaticamente. Cada llamada con su `protocol` real:
  gRPC salvo Email, Shipping y Quote, que son HTTP.
  **Done:** toda llamada tiene su origen citado en el codigo (fichero y funcion),
  al estilo de los campos `evidence` del perfil de Online Boutique; el numero de
  llamadas curadas y el tiempo invertido quedan anotados como dato de esfuerzo
  para CA6.

## O-M5 — Persistencia → **RF6, CA5**

- [ ] **OTEL-009** Resolver la persistencia: aplicar la regla de datastore
  compartido de `plan.md` §6 a `astronomy-db` verificandola contra el codigo
  (quien define el esquema), y configurar la introspeccion viva de PostgreSQL y
  Valkey.
  **Done:** `accounting` y `product-catalog` con su arista correcta y la decision
  justificada por escrito; **CA5**: la fase 3 devuelve nodos de esquema PG con
  `certainty: live`, no `inferred`.

## O-M6 — Ejecucion y verificacion → **CA1, CA2, CA3, CA6**

- [ ] **OTEL-010** Ejecutar las tres fases con
  `--profile config/system_profile_otel.yaml --execute` contra `:7688`, en orden.
  **Done (CA1):** el grafo nuevo contiene los servicios del registro, sus metodos
  RPC y sus dos motores de persistencia; conteo por label y por tipo de arista
  registrado. Verificar **antes de correr** que `memgraph.bolt_uri` del perfil
  dice `7688`.

- [ ] **OTEL-011** Revisar la cross-validacion de la fase 2 (curado frente a
  manifests).
  **Done (CA3):** tabla en verde, o cada discrepancia explicada por escrito
  distinguiendo error de curacion, dependencia muerta y limitacion del contrato.

- [ ] **OTEL-012** Verificacion integral y documento del porte.
  **Done (CA2):** `:7687` sigue devolviendo `73 / 85`. **(CA6):**
  `docs/kg/porte_otel_demo.md` escrito, con tabla comparativa de ambos KG,
  lineas de perfil escritas, lineas de codigo tocadas con su justificacion
  (RF7), la regla del datastore compartido propuesta como enmienda al contrato
  de entrada, y el enunciado preciso del reclamo de portabilidad. Actualizar
  `CLAUDE.md` (perfil nuevo, segunda instancia de Memgraph) y
  `docs/kg/system_profile_contract.md` (caso multi-consumidor).

---

*Nota de fairness: este feature no toca el MAS, el baseline ni la evaluacion
(RNF2). El KG congelado de Online Boutique no se regenera ni se modifica
(constitution §3.6, RNF1): el grafo nuevo vive en una instancia separada y CA2 lo
verifica antes y despues. Kafka queda fuera del grafo (RNF4). El corpus RAG, los
escenarios de fallo y el benchmark del sistema nuevo son alcance de la spec 006.*
