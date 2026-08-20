# Porte del pipeline del KG a un segundo sistema: OpenTelemetry Demo

> Registro de hallazgos del feature **005** (spec `specs/005-otel-demo-profile/`).
> Documento vivo: se completa a medida que avanzan las tareas `OTEL-NNN`.
> Cumple **RF7** (registro de extensiones) y es el entregable de **CA6**.
> Ultima actualizacion: 20-08-26, tras OTEL-007.

## 1. Que se estaba probando

La spec 003 afirmo que *portar el pipeline a otro sistema que cumpla el contrato
de entrada = escribir un perfil, cero cambios de codigo*. La afirmacion nunca se
ejecuto contra un segundo sistema: la unica instancia del perfil era la del
sistema del que se extrajo el codigo, asi que la prueba era circular.

Este porte la somete a examen real.

## 2. Sistema y artefactos congelados

| Componente | Version |
|---|---|
| `open-telemetry/opentelemetry-demo` | tag `3.0.0` (2026-07-24), SHA `1755859a` |
| Helm chart `opentelemetry-demo` | `0.41.0` (`appVersion: 3.0.0`) |
| `helm` (imagen `alpine/helm`) | v4.2.4 |
| Memgraph destino | instancia separada, `bolt://localhost:7688` |

13 servicios de aplicacion en 9 lenguajes (TypeScript, Go, C#, Python, Rust, PHP,
C++, JavaScript, Ruby, Java, Kotlin), frente a los 10 servicios en 5 lenguajes de
Online Boutique.

## 3. Resultado del examen

**El reclamo de 003 no se sostiene tal como estaba enunciado.** El porte exigio
**105 lineas insertadas y 38 borradas** en tres archivos del pipeline. Ninguna de
esas lineas nombra al OpenTelemetry Demo: todas generalizan supuestos que estaban
implicitos en el esquema del perfil.

El enunciado defendible es:

> Los parsers no contienen identificadores del sistema bajo estudio. El **esquema
> del perfil**, en cambio, estaba sobreajustado al primer sistema perfilado:
> portarlo a un segundo exigio tres generalizaciones, todas de convencion y
> ninguna de contenido. Tras ellas, el conocimiento especifico del segundo sistema
> son 166 lineas declarativas.

Es un titular mas debil que "cero cambios de codigo" y considerablemente mas
honesto. Un reclamo de portabilidad que nunca se ejecuto contra un segundo
sistema no es un reclamo, es una hipotesis.

## 4. Hallazgos que obligaron a cambiar codigo

### H1 — La misma env var, dos formatos segun el lenguaje del servicio

`DB_CONNECTION_STRING` declara la dependencia con PostgreSQL en **dos formatos
distintos** dentro del mismo sistema:

| Deployment | Lenguaje | Valor |
|---|---|---|
| `accounting` | .NET | `Host=astronomy-db;Username=...;Database=astronomy_db` |
| `product-catalog` | Go | `postgres://astronomy_user:...@astronomy-db/astronomy_db?sslmode=disable` |

El cargador asumia que el valor de una env var especial era `host` o
`host:puerto`, y tomaba el host como `value.split(":")[0]` — que sobre una URI
devuelve `postgres` y sobre la forma ADO.NET devuelve la cadena entera.

**Extension:** modo `parse: dsn` en `conventions.special_env_vars`, con la funcion
generica `dsn_host()`, que resuelve las dos formas estandar y descarta
credenciales. Verificado sobre los dos valores reales del manifest: ambos
resuelven a `astronomy-db`.

Es la heterogeneidad esperable de un sistema polyglot real, y Online Boutique no
la exhibia porque sus dos servicios con estado usaban convenciones uniformes.

### H2 — El esquema del perfil codificaba la triada de persistencia del primer sistema

El cargador exigia `persistence.postgres`, `persistence.redis` **y**
`persistence.json`, y ademas validaba que el archivo JSON existiera en disco. El
OpenTelemetry Demo no tiene persistencia JSON: `product-catalog` migro a
PostgreSQL. El perfil fallaba con:

```
ProfileError: falta la clave 'persistence.json' en el perfil
```

Es el hallazgo mas serio de los tres. No es una convencion que faltara expresar:
es que el esquema daba por sentado que **todo** sistema tiene exactamente
PostgreSQL, Redis y un fichero JSON. Eso es conocimiento del primer sistema
incrustado en la estructura, justo lo que 003 creia haber eliminado del codigo.

**Extension:** los tres bloques pasan a ser opcionales, derivados de los motores
que el perfil declare en `infrastructure` / `services.*.db`. Un bloque presente
se sigue exigiendo completo, para que uno a medias falle con mensaje claro. La
fase 3 gana guardas para el caso "sin JSON" en cuatro puntos: la inferencia, la
salida `--output json`, la impresion y `generate_cypher`.

### H3 — No todo servicio expone un puerto

`services.*.port` era obligatorio (`int(_req(...))`). `Accounting` y
`FraudDetection` no declaran `containerPort` en el manifest: son consumidores de
Kafka, no escuchan. El esquema asumia que un servicio es algo que escucha.

**Extension:** `port` pasa a ser opcional con valor por defecto 0.

## 5. Hallazgos que no obligaron a cambiar codigo

### H4 — Una env var de dependencia declarada dentro del propio servicio

`FRONTEND_ADDR: frontend:8080` aparece en el Deployment del **propio** `frontend`.
Sin declararla en `skip_env_vars` habria producido una arista `Frontend ->
Frontend`: un auto-lazo espurio en el grafo. Resuelto con perfil, sin codigo.

### H5 — Datastore compartido por dos servicios

`accounting` y `product-catalog` apuntan ambos a `astronomy-db`. Online Boutique
no tiene este caso: cada servicio con estado tiene motor exclusivo. Ejercita la
distincion `OWNS_DB` / `USES_DB` que hasta ahora estaba infrautilizada (3 y 2
aristas respectivamente en el grafo de la v1).

La regla de decision se define en `plan.md` §6 y se aplica en OTEL-009. El
contrato de entrada (`system_profile_contract.md`) no contempla hoy el caso
multi-consumidor: **se propone como enmienda**.

### H6 — Servicios alcanzables solo por mensajeria asincrona

Verificado: no existe `ACCOUNTING_ADDR` ni `FRAUD_DETECTION_ADDR` en ningun
manifest. Ambos servicios se alcanzan unicamente consumiendo de Kafka.

Con Kafka fuera del grafo (RNF4, decision de alcance de Etapa 1), la consecuencia
concreta es:

- `Accounting` queda sin aristas `CALLS` entrantes, pero sigue conectado por su
  arista de persistencia a `astronomy-db`.
- `FraudDetection` queda **completamente aislado**: sin llamadas entrantes ni
  salientes y sin base de datos. Un nodo con cero aristas.

Para un grafo destinado a RCA un nodo aislado es practicamente inutil: no hay
camino que recorrer hasta el. **Limitacion declarada:** la mensajeria asincrona
es una modalidad topologica que la taxonomia actual no captura, y modelarla es la
extension natural de Etapa 2. Se prefiere declararlo antes que ocultar el
servicio marcandolo como workload sin nodo.

### H7 — El upstream dejo de publicar manifests de Kubernetes

El release 3.0.0 elimino los manifests generados del repositorio. La clausula Y
del contrato asume "manifests k8s declarativos" disponibles como artefacto. Aqui
hay que generarlos con `helm template` y versionar la salida
(`infrastructure/otel-demo-manifests/`), lo cual **favorece** la reproducibilidad
exigida por la constitucion §7: el artefacto queda congelado y fechado.

## 6. Hueco residual conocido

`generate_cypher` de la fase 3 quedo con guarda para el caso "sin JSON" pero
**no** para el caso "sin Redis": un sistema que declare unicamente PostgreSQL
fallaria ahi. No se corrigio porque el OpenTelemetry Demo si tiene Redis (Valkey)
y arreglarlo requeria reindentar unas 58 lineas sin caso de prueba que lo
justifique. Queda registrado como deuda: la generalizacion de H2 esta completa en
el cargador y a medias en la fase 3.

## 7. Verificacion de no regresion (CA4)

Antes de tocar codigo se capturo la salida `--output json` de las tres fases con
el perfil de Online Boutique. Tras las tres extensiones, las tres salidas son
**byte-identicas**. El `--selftest` del cargador sigue en verde (13/13). El KG
congelado de la v1 conserva sus 73 nodos y 85 aristas: ninguna corrida uso
`--execute`.

## 8. Esfuerzo comparado

| Concepto | Online Boutique | OpenTelemetry Demo |
|---|---|---|
| Lineas de perfil | 207 | 166 (sin `ground_truth.calls` aun) |
| Servicios | 10 | 13 |
| Lenguajes | 5 | 9 |
| Motores de persistencia | 3 (PostgreSQL, Redis, JSON) | 2 en el grafo + Kafka fuera |
| Lineas de codigo del pipeline tocadas | — | +105 / −38 |

*(La curacion de `ground_truth.calls`, que en Online Boutique fue el grueso del
trabajo manual, esta pendiente en OTEL-008; su esfuerzo se anadira aqui.)*
