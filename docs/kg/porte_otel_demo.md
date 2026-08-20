# Porte del pipeline del KG a un segundo sistema: OpenTelemetry Demo

> Registro de hallazgos del feature **005** (spec `specs/005-otel-demo-profile/`).
> Documento vivo: se completa a medida que avanzan las tareas `OTEL-NNN`.
> Cumple **RF7** (registro de extensiones) y es el entregable de **CA6**.
> Ultima actualizacion: 20-08-26. Feature 005 cerrado (OTEL-012).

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
**120 lineas insertadas y 41 borradas** en los cuatro archivos del pipeline
(`system_profile.py` y las tres fases). Ninguna de esas lineas nombra al
OpenTelemetry Demo: todas generalizan supuestos que estaban implicitos en el
esquema del perfil o en el codigo de las fases.

El enunciado defendible es:

> Los parsers no contienen identificadores del sistema bajo estudio. El **esquema
> del perfil y las convenciones de escaneo**, en cambio, estaban sobreajustados al
> primer sistema perfilado: portarlo a un segundo exigio cuatro generalizaciones,
> todas de convencion y ninguna de contenido. Tras ellas, el conocimiento
> especifico del segundo sistema son 177 lineas declarativas.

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

### H8 — El conjunto de lenguajes escaneables estaba fijado en codigo, y fallaba en silencio

La fase 1 traia una tabla `LANG_GLOBS` que mapea lenguaje a glob de archivo, con
cinco entradas: `go`, `python`, `csharp`, `java`, `node`. Un lenguaje ausente de
la tabla se saltaba con `if not glob: continue` — **sin aviso**. El perfil podia
declarar una regex perfecta para TypeScript y la fase 1 la ignoraba en silencio,
produciendo un grafo incompleto sin ninguna senal de que faltaba algo.

Es el modo de fallo mas peligroso de los encontrados: los otros tres abortan con
error, este devuelve un resultado plausible pero incompleto.

**Extension:** `conventions.client_globs` opcional en el perfil, que extiende la
tabla (el perfil manda; la tabla queda como respaldo), mas un aviso explicito por
`stderr` cuando un lenguaje de `client_patterns` no tiene glob asociado.


### H10 — El protocolo de las aristas estaba fijado en codigo

La fase 1 emitia toda arista `CALLS` con `protocol: "gRPC"` literal:

```python
f'CREATE (a)-[:CALLS {{method: "{method}", protocol: "gRPC"}}]->(b);'
```

Cierto para Online Boutique, donde todas las llamadas entre servicios son gRPC.
Falso aqui: 4 de las 15 llamadas son HTTP. El grafo habria afirmado un protocolo
incorrecto en el 27 % de sus aristas, y sin ninguna forma de expresar lo
contrario desde el perfil.

**Extension:** campo `protocol` opcional en cada entrada de `ground_truth.calls`,
con valor por defecto `gRPC` para retrocompatibilidad. Verificado: el Cypher del
perfil de Online Boutique sigue emitiendo sus 20 aristas con `protocol: "gRPC"`.

### H11 — La introspeccion de PostgreSQL asumia el esquema `public`

La fase 3 consultaba `information_schema` con `WHERE table_schema = 'public'`
fijado en el codigo. El OpenTelemetry Demo particiona por servicio en esquemas
propios (`accounting` y `catalog`), asi que la consulta devolvia **cero tablas** y
la fase caia al modo `inferred` — que en este perfil esta vacio a proposito.

Mismo modo de fallo silencioso que H8: no da error, devuelve un grafo sin
esquema. **Extension:** `persistence.postgres.schemas`, con default `["public"]`.
Cuando se introspecciona mas de un esquema el nombre de tabla se cualifica
(`accounting.order`) para evitar colisiones entre espacios de nombres.

### H12 — El camino de introspeccion viva nunca se habia ejecutado

`psycopg2` y `redis` **nunca fueron dependencias del proyecto**: los `import`
viven dentro de un `try/except` en la fase 3, y la ausencia del driver se trata
como "no se pudo conectar" y cae al DDL curado. Es decir, la capacidad de
extraccion viva existia en el codigo pero era inalcanzable en la practica.

Esto matiza una limitacion declarada de la v1. El capitulo de KG explica que el
esquema de PostgreSQL es `inferred` porque la base no tiene DDL aplicado; cierto,
pero hay una segunda causa que no estaba documentada: **aunque lo hubiera tenido,
el driver no estaba instalado y el camino vivo no podia ejecutarse**.

Se anadio `psycopg2-binary` (enmienda de RNF5, ver `spec.md`). Verificado que no
altera CA4: los puertos 5432 y 6379 del host no escuchan, asi que el perfil de
Online Boutique sigue produciendo la misma salida `inferred`.

Con el driver instalado y el esquema configurable, **CA5 queda satisfecho**: 4
tablas introspeccionadas en vivo con sus columnas, claves primarias —incluida una
compuesta en `accounting.orderitem`— y foraneas hacia `accounting."order"`.

### H13 — El parser de `host:puerto` reventaba con valores en forma de URL

`parse_host_port` hacia `int(value.split(":")[1])`. Sobre
`EMAIL_ADDR: http://email:8080` eso intenta `int("//email")` y aborta la fase 2
entera con `ValueError`. Online Boutique no tenia ninguna dependencia HTTP, asi
que todos sus valores eran `host:puerto` limpios.

**Extension:** descartar el esquema y la ruta antes de partir, y exigir digitos
para el puerto.

### H14 — Los nombres de tabla se usaban como identificadores Cypher

El generador construia variables como `t_{table.name}`. Con los nombres
cualificados por esquema que introdujo H11 (`accounting.order`) el resultado era
`t_accounting.order`, y el punto es ilegal en un identificador Cypher: Memgraph
rechazaba la sentencia.

**Extension:** helper `_cypher_ident()` que sustituye por `_` todo caracter no
alfanumerico al construir nombres de variable.

### H15 — El troceado de sentencias Cypher ignoraba las comillas

`execute_on_memgraph` partia el script con `cypher.split(";")`. Cualquier `;`
dentro de un literal de cadena —por ejemplo una nota curada del perfil— parte la
sentencia en dos fragmentos invalidos. Las notas de Online Boutique no tenian
ninguno, asi que el bug llevaba latente desde el principio.

**Extension:** `split_cypher_statements()`, que respeta literales entrecomillados
y escapes. Aplicado a las **tres** fases, que tenian el mismo `split(";")`
duplicado.

### H18 — La regla generica se comia a la especifica cuando el sufijo es corto

La fase 2 evaluaba primero el sufijo convencional y solo despues, en un `elif`,
las env vars especiales. En Online Boutique el sufijo era `_SERVICE_ADDR` y las
especiales (`REDIS_ADDR`, `DB_HOST`) no terminaban en el, asi que el orden no
importaba. Aqui el sufijo es `_ADDR` y **`VALKEY_ADDR` termina en el**: la rama
generica lo capturaba, ignoraba su `dep_type: redis` declarado y lo clasificaba
como llamada gRPC.

Efecto en el grafo: `CartService` se quedaba **sin su arista `USES_DB`** hacia
Valkey, y la cross-validacion reportaba `CartService -> Redis` como dependencia
presente en los manifests pero ausente del codigo.

**Extension:** invertir el orden — la regla especifica se evalua primero, que es
la mas restrictiva. Verificado que no afecta a Online Boutique, donde no hay
colision posible.

Lo encontro **la propia cross-validacion de la fase 2**, no una inspeccion
manual: la unica discrepancia que reporto resulto ser un bug real del pipeline,
no un error de curacion. Es el argumento mas concreto a favor de ese diseno.

## 5. Hallazgos que no obligaron a cambiar codigo

### H9 — Instanciar un cliente no prueba que se use ese protocolo

`checkout/main.go` declara e instancia un cliente gRPC de Email
(`pb.NewEmailServiceClient`, linea 238) pero la llamada real es **HTTP**:

```go
req, err := http.NewRequestWithContext(ctx, "POST",
    cs.emailSvcAddr+"/send_order_confirmation", ...)   // linea 592
```

No es un caso aislado: `checkout` instancia **dos** clientes gRPC que nunca usa
—`EmailService` (linea 238) y `ShippingService` (linea 218)— y llama a ambos
servicios por HTTP (`POST /send_order_confirmation`, `POST /get-quote`,
`POST /ship-order`). Los clientes quedan como codigo muerto.

La deteccion por regex sobre la instanciacion de clientes acierta la **arista**
(checkout si llama a ambos) pero se equivoca en el **protocolo**: los reporta
como gRPC cuando son HTTP.

Consecuencia metodologica: la deteccion automatica es un punto de partida, no una
fuente de verdad. Justifica el diseno de `ground_truth.calls` curado con
verificacion cruzada contra los manifests, que es lo que la fase 2 hace.

### H4 — Una env var de dependencia declarada dentro del propio servicio

`FRONTEND_ADDR: frontend:8080` aparece en el Deployment del **propio** `frontend`.
Sin declararla en `skip_env_vars` habria producido una arista `Frontend ->
Frontend`: un auto-lazo espurio en el grafo. Resuelto con perfil, sin codigo.

### H5 — Datastore compartido por dos servicios

`accounting` y `product-catalog` apuntan ambos a `astronomy-db`. Online Boutique
no tiene este caso: cada servicio con estado tiene motor exclusivo. Ejercita la
distincion `OWNS_DB` / `USES_DB` que hasta ahora estaba infrautilizada (3 y 2
aristas respectivamente en el grafo de la v1).

**Regla resuelta en OTEL-009.** La propuesta inicial ("propietario = quien define
el esquema") no discrimina: aqui ningun servicio lo define, lo hace la
infraestructura via `src/postgresql/init.sql`. El DDL ofrece una senal mejor y
ademas introspectable — **propiedad = autoridad de escritura**:

| Esquema | Servicio | Grant | Arista |
|---|---|---|---|
| `accounting` | Accounting | `SELECT, INSERT, UPDATE` | `OWNS_DB` |
| `catalog` | ProductCatalogService | `SELECT` | `USES_DB` |

Se expresa sin tocar codigo, con `db: PostgreSQL` en un servicio y `db: null` en
el otro. El contrato de entrada no contempla el caso multi-consumidor: **se
propone como enmienda**.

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


### H16 — Un servicio del proto excluido del registro acaba igual en el grafo

`flagd` esta declarado como `non_graph_workload`, pero su servicio
`FeatureFlagService` aparece en `pb/demo.proto` y la fase 1 emite un nodo por
cada servicio del proto sin consultar el registro. Resultado: el grafo contiene
`FeatureFlagService` con sus 5 metodos, contradiciendo lo que el perfil declara.

En Online Boutique los servicios del proto eran un subconjunto del registro, asi
que el caso no existia. No se corrigio en este feature: la correccion cambia el
criterio de emision de nodos de la fase 1 y merece su propia decision.

### H17 — Los nodos `Database` se nombran por su propietario

La fase 1 crea el nodo de base de datos como `<Servicio>_db`. Con un datastore
compartido el resultado es enganoso: el motor real se llama `astronomy-db`, pero
el grafo lo llama `Accounting_db`, y `ProductCatalogService` termina con una
arista `USES_DB` hacia un nodo que lleva el nombre de otro servicio.

La **estructura es correcta** —ambos servicios apuntan al mismo nodo, que es lo
que RF6 pretendia demostrar— pero el nombre no lo es. Para un sistema cuyo
proposito es evitar la alucinacion estructural, un nombre de nodo enganoso es un
problema real: un agente que pregunte que base usa ProductCatalog recibe
`Accounting_db`.

**No se corrigio a proposito.** Nombrar el nodo desde `infrastructure` (el host
k8s) seria lo correcto, pero cambiaria los nombres de los nodos `Database` del
grafo v1 congelado (`CartService_db`, `CheckoutService_db`, ...) y rompiria CA4.
Queda como deuda declarada, a resolver junto con H16 si alguna vez se regenera
el grafo de la v1.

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
| Lineas de perfil | 207 | 238 |
| Servicios | 10 | 13 |
| Lenguajes | 5 | 9 |
| Motores de persistencia | 3 (PostgreSQL, Redis, JSON) | 2 en el grafo + Kafka fuera |
| Lineas de codigo del pipeline tocadas | — | +120 / −41 (4 archivos) |

| Llamadas curadas | 14 (todas gRPC) | 15 (11 gRPC + 4 HTTP) |
| Aristas `CALLS` que generan | 20 | 21 |

## 9. Cobertura de la deteccion automatica (OTEL-006)

Solo cuatro de los trece servicios hacen llamadas salientes, asi que bastaron
patrones para tres lenguajes (Go, TypeScript, Python); shipping, el cuarto, llama
por HTTP y no instancia cliente alguno.

| Origen | Declaradas en manifests | Detectadas | Faltan |
|---|---|---|---|
| `checkout` (Go) | 6 | 6 | — |
| `frontend` (TypeScript) | 7 | 6 | Shipping (HTTP) |
| `recommendation` (Python) | 1 | 1 | — |
| `shipping` (Rust) | 1 | 0 | Quote (HTTP) |
| **Total** | **15** | **13 (87 %)** | 2, ambas HTTP |

Con los patrones provisionales iniciales la deteccion era de 1 de 15; tras la
calibracion contra el codigo real, 13 de 15. Las dos que faltan son llamadas HTTP
sin cliente generado que detectar, y una de las trece detectadas
(`checkout -> email`) tiene el protocolo mal por H9.

Lectura para OTEL-008: la curacion manual se reduce a **dos aristas nuevas y una
correccion de protocolo**, mas la asignacion de metodos RPC a las trece. Bastante
menos de lo temido cuando el sistema se describia como "nueve lenguajes".

## 10. Los dos grafos, lado a lado

| | Online Boutique (v1) | OpenTelemetry Demo |
|---|---|---|
| **Nodos** | 73 | 67 |
| **Aristas** | 85 | 77 |
| Servicios | 10 | 14 (13 del registro + `FeatureFlagService`, ver H16) |
| Metodos RPC | 15 | 20 |
| `CALLS` | 20 (todas gRPC) | 21 (**16 gRPC + 5 HTTP**) |
| `EXPOSES` | 15 | 20 |
| `OWNS_DB` / `USES_DB` | 3 / 2 | 2 / 3 |
| `HAS_TABLE` / `HAS_COLUMN` | 3 / 27 | 4 / 25 |
| `HAS_SCHEMA` / `HAS_FIELD` | 1 / 14 | 1 / 1 |
| Certeza del esquema SQL | **`inferred`** (3 tablas) | **`live`** (4 tablas) |
| Motores en el grafo | 3 (PostgreSQL, Redis, JSON) | 2 (PostgreSQL, Valkey) + Kafka fuera |
| Lenguajes | 5 | 9 |

Diferencias que importan mas que los conteos:

- **El esquema SQL es vivo, no inferido.** Cierra una limitacion declarada de la
  v1 (CA5). Incluye una clave primaria compuesta (`accounting.orderitem`) y
  claves foraneas reales hacia `accounting."order"`, que el DDL curado a mano de
  la v1 no podia garantizar.
- **El grafo registra dos protocolos.** 5 de 21 aristas `CALLS` son HTTP. La v1
  no podia expresarlo: el protocolo estaba fijado como literal en el codigo (H10).
- **Aparece un datastore compartido.** `Accounting` y `ProductCatalogService`
  apuntan al mismo nodo `Database`, con propiedad decidida por autoridad de
  escritura (H5). La v1 no tenia ningun motor con mas de un consumidor.
- **Hay un nodo aislado.** `FraudDetection` solo se alcanza por Kafka, que queda
  fuera del grafo por alcance (RNF4/H6). Es una limitacion visible en el propio
  grafo, no una nota al pie.
- **Menos `HAS_FIELD`** (1 frente a 14) porque la v1 modelaba un JSON anidado de
  productos; aqui ese catalogo migro a PostgreSQL y lo unico que queda con campos
  es el hash de Valkey.

## 11. Conclusion

El porte se completo: el pipeline construye un grafo de un segundo sistema real
sin que ningun identificador del OpenTelemetry Demo entre en el codigo. Pero el
reclamo original de 003 —*cero cambios de codigo*— no sobrevivio al primer
examen, y el resultado honesto es mas util que el titular que sustituye.

**Diez generalizaciones** (H1, H2, H3, H8, H10, H11, H13, H14, H15, H18), todas
de convencion y ninguna de contenido, en **cuatro archivos del pipeline**. De
ellas, cuatro eran **bugs latentes** que Online Boutique nunca podia destapar
porque no ejercitaba el caso: dependencias HTTP (H13), nombres de tabla no
triviales (H14), literales con `;` (H15) y colision entre la regla generica y la
especifica (H18). El pipeline no estaba mal escrito: estaba **escrito para un
solo sistema**, que es exactamente lo que una prueba de portabilidad existe para
descubrir.

Dos hallazgos quedan sin corregir a proposito (H16, H17) porque arreglarlos
cambiaria el grafo v1 congelado y romperia la reproducibilidad de la evaluacion
ya publicada. Estan declarados, no escondidos.
