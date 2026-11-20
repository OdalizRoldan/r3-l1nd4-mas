# Spec — 005 · Perfil del OpenTelemetry Demo: segundo sistema bajo estudio

> **QUE** y **POR QUE** — sin el COMO (`plan.md`). Gobernado por
> `specs/constitution.md`. No toca el MAS (`001`), el baseline ni la evaluacion
> (`002`, `004`). El KG congelado de Online Boutique queda intacto.
> Estado: propuesto (19-08-26).

## Proposito (POR QUE)

El reclamo central de la spec 003 —*portar el pipeline a otro sistema que cumpla
el contrato de entrada = escribir un perfil, cero cambios de codigo*— esta
**argumentado pero no demostrado**. Nunca se ejecuto contra un segundo sistema:
el contrato (`docs/kg/system_profile_contract.md`) describe las clausulas X, Y, Z
y el procedimiento de porteo, pero la unica instancia existente es el perfil del
propio sistema del que se extrajo el codigo. Es, por construccion, una prueba
circular.

Es tambien la afirmacion mas atacable de la defensa y del articulo de conferencia:
un revisor solo tiene que preguntar "sobre cuantos sistemas lo probaron" para
que el aporte metodologico quede sin respaldo empirico.

Este feature convierte el reclamo en un hecho verificado — o lo corrige con
honestidad si el porte obliga a tocar codigo, midiendo exactamente cuanto.

Secundariamente, el sistema elegido cierra dos limitaciones declaradas de la v1:
el esquema de PostgreSQL pasa de `inferred` a `live` (el motor tiene DDL real
aplicado, a diferencia de la base de checkout de Online Boutique), y aparece un
**datastore compartido por dos servicios**, topologia que Online Boutique no
tiene y que ejercita la distincion `OWNS_DB` / `USES_DB` hoy infrautilizada.

## Sistema elegido

`open-telemetry/opentelemetry-demo` (CNCF). Cumple las tres clausulas del
contrato de entrada:

- **X** — contrato gRPC en `pb/demo.proto` con diez servicios y sus metodos RPC.
- **Y** — dependencias declaradas en env vars de los manifests con sufijo
  convencional `_ADDR` (`CART_ADDR: cart:8080`, `PRODUCT_CATALOG_ADDR`, ...),
  mas casos especiales (`VALKEY_ADDR`, `DB_CONNECTION_STRING`).
- **Z** — persistencia identificable por servicio: PostgreSQL (`astronomy-db`),
  Valkey (protocolo Redis, `valkey-cart:6379`) y Kafka.

Candidatos descartados y su clausula incumplida quedan registrados en `plan.md`
§1; el resumen es que ningun otro sistema publico evaluado cumple X e Y a la vez
(Train Ticket y Sock Shop son REST; DeathStarBench usa Thrift o descubrimiento
via Consul).

Herencia declarada: el OpenTelemetry Demo desciende de Online Boutique. La
divergencia es estructural —tres servicios nuevos, flujos asincronos, persistencia
reorganizada, protocolos mixtos, diez lenguajes frente a cinco— pero comparte
diez nombres de servicio. Por eso este feature se posiciona como **prueba de
portabilidad del metodo**, no como validacion externa independiente; el reclamo
se enuncia con ese alcance en `docs/kg/porte_otel_demo.md` (CA6).

## Capacidad (QUE)

Un `config/system_profile_otel.yaml` que describe el OpenTelemetry Demo, consumido
por las tres fases existentes sin modificar su logica de parsing, poblando una
**instancia Memgraph separada** que deja intacto el grafo congelado de la v1.

## Requisitos funcionales

- **RF1** — Artefactos congelados: submodulo `infrastructure/otel-demo/` fijado a
  un **release** (no `main`), y manifests renderizados con `helm template`
  versionados en el repo. Reproducibilidad exigida por constitution §7.
- **RF2** — `config/system_profile_otel.yaml` completo segun el esquema de 003:
  rutas, `client_patterns` para los lenguajes nuevos, registro canonico de
  servicios, `non_graph_workloads`, `infrastructure`, `ground_truth.calls` curado
  y `persistence`.
- **RF3** — Convenciones del sistema declaradas en el perfil: sufijo `_ADDR`,
  `special_env_vars` para `VALKEY_ADDR` y la conexion PostgreSQL, y `skip_env_vars`
  para el ruido de observabilidad y feature flags (`FLAGD_*`, `OTEL_*`,
  `PROMETHEUS_ADDR`, `AGENT_*`, `MCP_*`, `FRONTEND_PROXY_ADDR`).
- **RF4** — Las aristas `CALLS` registran el `protocol` real. Email, Shipping y
  Quote estan declarados en el proto pero se invocan por HTTP; el grafo refleja
  esa heterogeneidad en lugar de ocultarla.
- **RF5** — Segunda instancia de Memgraph con contenedores, puertos y volumen
  propios; `memgraph.bolt_uri` del perfil apunta ahi. El stack de la v1 no se
  detiene ni se modifica.
- **RF6** — Regla declarada y documentada para el datastore compartido: define el
  criterio `OWNS_DB` frente a `USES_DB` cuando dos o mas servicios acceden al
  mismo motor, y lo aplica a `astronomy-db` (`accounting` y `product-catalog`).
- **RF7** — Registro explicito de **toda extension** que el porte obligue a hacer
  al cargador o a los parsers, con la justificacion de por que es una *convencion
  generica* y no conocimiento del sistema bajo estudio. Este registro es el
  insumo del balance honesto de CA6.

## Requisitos no funcionales / invariantes

- **RNF1** — **El KG congelado no se toca** (constitution §3.6): el grafo de
  Online Boutique en `bolt://localhost:7687` conserva sus 73 nodos y 85 aristas
  antes y despues de este feature.
- **RNF2** — Cero cambios en `mas/`, `rag_*` y `experiments/`. El feature toca
  `agent/kg_pipeline/`, `config/` e `infrastructure/`.
- **RNF3** — Sin regresion de 003: el perfil de Online Boutique sigue produciendo
  salida identica a la de la v1 despues de cualquier extension del cargador.
- **RNF4** — **Kafka queda fuera del grafo.** La mensajeria asincrona es una
  modalidad que la taxonomia actual no modela y admitirla seria un cambio de
  taxonomia, prohibido por el alcance. Se declara como limitacion y como
  extension natural para la Etapa 2.
- **RNF5** — `helm` es una herramienta de linea de comandos usada una vez para
  generar artefactos versionados, no una dependencia de ejecucion.
  **Enmendado 20-08-26 (OTEL-009):** la version original decia "sin dependencias
  nuevas de Python". Incompatible con CA5: la introspeccion viva de PostgreSQL
  requiere `psycopg2`, que **nunca fue dependencia del proyecto** — el `import`
  de la fase 3 estaba dentro de un `try`, asi que el camino vivo jamas se
  ejecuto (hallazgo H12). Se anade `psycopg2-binary`. Verificado que no rompe
  CA4: los puertos 5432 y 6379 del host no escuchan, asi que el perfil de Online
  Boutique sigue cayendo en `inferred` y su salida no cambia.

## Criterios de aceptacion

- **CA1** — Las tres fases corren con `--profile config/system_profile_otel.yaml`
  y producen un KG con los servicios del sistema, sus metodos RPC y sus motores
  de persistencia, ejecutado contra la instancia separada.
- **CA2** — `bolt://localhost:7687` devuelve **73 nodos y 85 aristas** despues de
  poblar el grafo nuevo. Verificado con Cypher, no por inspeccion visual.
- **CA3** — La cross-validacion de la fase 2 (curado frente a manifests) corre en
  verde, o cada discrepancia queda explicada por escrito en `porte_otel_demo.md`.
- **CA4** — No regresion: el perfil de Online Boutique produce `--output json`
  byte-identico al golden de la v1 en las tres fases.
- **CA5** — PostgreSQL introspectado **en vivo**: los nodos de esquema del grafo
  nuevo llevan `certainty: live`. Cierra la limitacion declarada de la v1.
- **CA6** — `docs/kg/porte_otel_demo.md` escrito, con: tabla comparativa de ambos
  KG (nodos, aristas, tipos, lenguajes, motores), lineas de perfil escritas,
  lineas de codigo tocadas con su justificacion (RF7), y el enunciado preciso y
  defendible del reclamo de portabilidad.

## Fuera de alcance (→ specs futuras)

Corpus RAG del sistema nuevo, escenarios de fallo via feature flags, benchmark y
comparacion pareada (→ **006-otel-evaluacion**). Kafka como nodo del grafo.
Cambios de taxonomia. Perfil perturbado del sistema nuevo. Etapa 2.

## Dependencias

- Submodulo nuevo `infrastructure/otel-demo/` (fuente de artefactos).
- `helm` disponible en local para generar los manifests renderizados una vez.
- Docker con capacidad para una segunda instancia de Memgraph.
- Ninguna sobre el MAS, el baseline o la evaluacion.

## Relacion con otras specs

- **Demuestra** el reclamo de portabilidad enunciado por 003 (RF6 de aquella
  spec: el contrato de entrada X, Y, Z).
- **Habilita** 006-otel-evaluacion, que necesita el KG del segundo sistema como
  artefacto congelado.
- **No modifica** nada gobernado por 001, 002 ni 004. El congelamiento
  `v1.0-online-boutique` sigue siendo reproducible tal cual.
