# Guia de anotacion de la topologia de runtime de Sock Shop (RE2-SS)

Esta guia explica como producir, a mano y desde el codigo, la anotacion de
referencia de la topologia de Sock Shop (Weaveworks microservices-demo), el
sistema del dataset RCAEval RE2-SS. La anotacion sirve para validar el Knowledge
Graph (spec 007 FR9.1, spec 008 RCE-040). RE2-SS no trae trazas, asi que esta
anotacion es **toda** la referencia: no hay parte de trazas que la complemente.
Para que la medida tenga sentido, la anotacion debe ser **independiente**. Es la
adaptacion a Sock Shop de `ANNOTATION_GUIDE_TT.md`; las diferencias principales
son que Sock Shop es **poly-repo** (un repositorio por servicio), mezcla Node.js,
Go y Java, y tiene un broker de mensajes (RabbitMQ).

Estado: borrador del 2026-12-18, no congelado. La autora puede cambiarlo antes de
empezar a anotar; al congelarlo se agrega su hash a `FROZEN.json` (como la guia de
TT en RCE-009) y cualquier cambio posterior es una desviacion.

## 1. Regla de independencia (leer primero)

Hasta terminar y guardar el archivo de anotacion, **no abrir**:

- ningun otro `ss*.yaml` de esta carpeta (salvo la plantilla);
- el KG (Memgraph en el puerto 7690 / Lab 3003, `experiments/v2/kg/`,
  `experiments/v2/kg_validation/`, en particular `ss_structural.md` y
  `ss_text_sweep.json`);
- el codigo de los extractores (`agent_v2/kg/`), los perfiles
  (`config/v2/profiles/`, en particular `ss_upstream.yaml` y
  `ss_upstream.curated.yaml`) ni documentos que describan el grafo de llamadas
  (`agent_v2/kg/RULES.md`, `specs/008-rcaeval-evaluation/tasks.md` RCE-040);
- los datos de RCAEval (metricas, logs): RE2-SS es todo test.

La unica fuente es el codigo upstream (seccion 3).

## 2. Que se anota

Cuatro listas, en el archivo YAML:

| Lista | Que contiene |
|---|---|
| `calls` | Cada llamada HTTP hecha por el codigo de un servicio desplegado a otro servicio: origen, destino, metodo (endpoint), evidencia. |
| `dependencies` | Dependencias servicio-a-servicio sin endpoint identificable (por ejemplo, una URL cuyo camino se arma entero con datos de la peticion). |
| `datastores` | Aristas servicio -> almacen de datos, con relacion `USES_DB`. El broker de mensajes cuenta como almacen (seccion 8). |
| `excluded` | Lo que se considero y se descarto, con el motivo. |

Se anota el sistema **tal como se despliega**: los manifiestos de
`microservices-demo/deploy/kubernetes/manifests/` (repositorio de despliegue) y la
configuracion que cada servicio lleva en su imagen: `src/main/resources/
application.properties` (Java), las variables `ENV` del Dockerfile de release
(`docker/<servicio>/Dockerfile-release` o equivalente) y los valores por defecto de
las banderas de linea de comandos (Go) cuando el manifiesto no las cambia. Lo
comentado no esta activo. Un marcador Spring `${nombre:valor}` vale `valor` si el
manifiesto no define la variable `nombre`.

Una arista `calls` es **un endpoint**: si A llama a dos endpoints distintos de B,
son dos entradas. Si A llama al mismo endpoint de B desde varios lugares, es una
sola entrada (basta una evidencia; se pueden listar varias con `;`).

## 3. Donde esta el codigo

Sock Shop es poly-repo: nueve repositorios en commits fijos. Se trabaja sobre una
carpeta raiz (`<sockshop-src>`, fuera de este repositorio, de solo lectura) con un
subdirectorio por repositorio, armada asi (Git Bash):

```bash
mkdir sockshop-src && cd sockshop-src
git clone https://github.com/microservices-demo/microservices-demo
git -C microservices-demo checkout 9dff06fae4981921caec6a62393a6ebfce4b3e3f
for r in front-end:0.3.12 catalogue:0.3.5 user:0.4.7 payment:0.4.3 carts:0.4.8 \
         orders:0.4.7 shipping:0.4.8 queue-master:0.3.1; do
  git clone https://github.com/microservices-demo/${r%%:*} ${r%%:*}
  git -C ${r%%:*} checkout ${r##*:}
done
```

Los commits esperados de cada servicio estan en la plantilla
(`service_commits`); comprobarlos con `git -C <carpeta> rev-parse HEAD`.

| Carpeta | Lenguaje | Donde mirar |
|---|---|---|
| `front-end/` | Node.js (Express) | `api/*/index.js`, `api/endpoints.js`, `helpers/`, `config.js`, `server.js` |
| `catalogue/` | Go (go-kit, gorilla/mux) | `*.go` en la raiz, `cmd/cataloguesvc/main.go` |
| `user/` | Go (go-kit, gorilla/mux) | `api/`, `db/`, `users/`, `main.go` |
| `payment/` | Go (go-kit, gorilla/mux) | `*.go` en la raiz, `cmd/paymentsvc/main.go` |
| `carts/`, `orders/`, `shipping/`, `queue-master/` | Java (Spring Boot) | `src/main/java/`, `src/main/resources/` |
| `microservices-demo/` | manifiestos | `deploy/kubernetes/manifests/` |

No cuentan: `vendor/` (bibliotecas Go copiadas), tests (`*_test.go`, `test/`,
`src/test/`), especificaciones de API (`api-spec/`, `apispec/`), `node_modules/` y
el JavaScript de `front-end/public/`, que corre en el navegador del usuario.

## 4. Nombres de nodos

Usar exactamente estos nombres. Regla: el nombre del despliegue k8s en PascalCase
(`queue-master` -> `QueueMaster`, `front-end` -> `FrontEnd`).

| Nombre en la anotacion | Carpeta / carga de trabajo |
|---|---|
| FrontEnd | `front-end/` |
| Catalogue | `catalogue/` |
| User | `user/` |
| Payment | `payment/` |
| Carts | `carts/` |
| Orders | `orders/` |
| Shipping | `shipping/` |
| QueueMaster | `queue-master/` |
| CartsDb | despliegue `carts-db` (mongodb) |
| CatalogueDb | despliegue `catalogue-db` (mysql) |
| OrdersDb | despliegue `orders-db` (mongodb) |
| UserDb | despliegue `user-db` (mongodb) |
| SessionDb | despliegue `session-db` (redis) |
| Rabbitmq | despliegue `rabbitmq` (rabbitmq, broker de mensajes) |

El generador de carga de RCAEval (`loadgenerator`) no es parte del codigo y no se
anota. Si se encuentra un destino que no esta en la tabla, no se inventa un
nombre: va a `excluded` con el motivo.

## 5. Como escribir el metodo (endpoint)

El metodo se escribe como lo declara **el servicio llamado**:

```
"<VERBO> <ruta>"     por ejemplo   "GET /things/{id}"
```

- `<VERBO>`: `GET`, `POST`, `PUT`, `DELETE` o `PATCH`.
- `<ruta>`: empieza con `/`, sin `/` final, una sola `/` entre partes.
- Variables de ruta: con su nombre entre llaves, **sin** la expresion regular que
  algunas declaraciones agregan (`{id:.*}` se escribe `{id}`).

Segun el framework del destino:

- **Spring MVC** (Java): prefijo de clase (`@RequestMapping` sobre la clase) mas la
  ruta del metodo (`@RequestMapping(value=..., method=RequestMethod.X)`,
  `@GetMapping`, ...). Sin ruta propia, la ruta es el prefijo.
- **Spring Data REST** (Java): una interfaz de repositorio con
  `@RepositoryRestResource` se publica sola, sin controlador. Ruta base = el
  atributo `path` de la anotacion o, si no lo tiene, el tipo de dominio con la
  inicial en minuscula y una `s` final (`Item` -> `/items`). Endpoints: `GET` y
  `POST` sobre la base, `GET`, `PUT`, `PATCH` y `DELETE` sobre `<base>/{id}`, y
  `GET <base>/search/<x>` por cada metodo de consulta (`x` = el `path` de su
  `@RestResource`, o el nombre del metodo). `exported = false` no publica nada.
- **gorilla/mux** (Go): `r.Methods("V").Path("/p")` es `"V /p"`;
  `r.Methods("V").PathPrefix("/p")` acepta cualquier ruta que empiece con `/p` y se
  escribe `"V /p/**"` (`PathPrefix("/")` es `"V /**"`).

Para encontrar el endpoint: tomar la URL de la llamada, ir a las rutas del
servicio destino y buscar la que tiene el mismo verbo y coincide segmento a
segmento (una parte variable de la URL corresponde a una `{variable}`; una ruta
`/**` acepta el resto). Si coinciden varias, se elige la que tiene mas segmentos
literales en comun; a igualdad, la ruta exacta antes que la `/**`. Si ninguna
coincide, la llamada no es `calls`: va a `excluded` como "endpoint inexistente".

## 6. Como encontrar llamadas HTTP, por lenguaje

Procedimiento general, para cada servicio:

1. Buscar las invocaciones del cliente HTTP.
2. Determinar la URL: literal, concatenacion, variable (seguirla hasta su
   asignacion, tambien en otro archivo del mismo servicio a traves de `require`),
   constante o metodo auxiliar que la construye.
3. El host de la URL es el nombre del Service de k8s del destino. Si el host no es
   un despliegue de la tabla, va a `excluded`.
4. Confirmar que el codigo es **alcanzable**: el metodo que contiene la llamada se
   usa desde una ruta HTTP servida, un consumidor de cola o el arranque.

**URL que llega en datos (hipermedia).** Si la URL no esta en el codigo del que
llama sino que llega en el cuerpo de la peticion o en la respuesta de otro
servicio, seguir de donde sale: si el codigo o la configuracion desplegada de
otro servicio la construye con un host fijo, la llamada se anota como `calls`
desde el servicio que **hace** la peticion HTTP, con la evidencia de la invocacion
y, separada por `;`, la del lugar donde se arma la URL. Si el origen no se puede
determinar, va a `excluded` con el motivo.

Pistas de busqueda:

| Lenguaje | Cliente | Verbo |
|---|---|---|
| Node.js | `request(url, cb)` / `request(options, cb)` con `options = {uri, method}` | `method`, o GET si no esta |
| Node.js | `request.get(...)` / `request.post(...)`, funciones auxiliares que los envuelven | segun la funcion |
| Java (Spring) | `RestTemplate.exchange/getForObject/postForObject(...)` y clases propias que lo envuelven | segun el metodo |
| Go | `http.Get`, `http.NewRequest`, clientes go-kit | segun la funcion |

Comandos utiles (Git Bash, desde `<sockshop-src>`):

```bash
grep -rn "http://" --include=*.js --include=*.java --include=*.go --include=*.properties \
     front-end/api front-end/helpers front-end/*.js */src/main */*.go */*/*.go | grep -v vendor/
grep -rn "Methods(\|PathPrefix(\|Path(" --include=*.go catalogue user payment | grep -v vendor/
grep -rn "@RequestMapping\|@GetMapping\|@PostMapping\|@RepositoryRestResource\|@RestResource" \
     --include=*.java carts orders shipping queue-master
```

No cuentan las sondas de Kubernetes (`livenessProbe`, `readinessProbe`) ni el
scraping de metricas (`/metrics`, `/health` llamados por la plataforma): no son
llamadas entre servicios.

## 7. Dependencias sin metodo (`dependencies`)

Una llamada a un servicio de la tabla cuyo camino no se puede determinar (por
ejemplo, el camino se copia entero de la peticion entrante) es una entrada
`dependencies` con `kind: HTTP-sin-endpoint`, **solo si** el mismo par no tiene ya
alguna entrada `calls`. Si el par tiene `calls`, la llamada sin camino no agrega
nada y se menciona en `excluded`.

## 8. Almacenes de datos y broker: USES_DB

- `USES_DB`: el servicio lee o escribe el almacen en el despliegue. Evidencia: la
  configuracion que lo apunta al almacen (`spring.data.mongodb.uri` en
  `application.properties`, una variable del manifiesto, un `ENV` del Dockerfile
  de release, una cadena de conexion o un host literal en el codigo) y, si es
  posible, el codigo que lo usa (repositorio de Spring Data, driver, cliente).
- **Broker de mensajes.** Un servicio que publica en `rabbitmq` o consume de el
  lleva `USES_DB` hacia `Rabbitmq`. La relacion productor -> consumidor a traves de
  la cola **no** se anota como `calls` ni `dependencies`; si se considero, va a
  `excluded` con el motivo "asincrona via broker".
- No se anota quien es dueno del almacen (`OWNS_DB` se elimino el 2026-12-10).
  Si dos servicios usan el mismo almacen, ambos llevan `USES_DB`.
- Un almacen desplegado que ningun servicio usa no es arista: va a `excluded` con
  el motivo "desplegado sin uso".

## 9. Que se excluye (y se lista en `excluded`)

- Configuracion comentada.
- Llamadas a hosts que no son despliegues de la tabla (por ejemplo, un servidor de
  trazas que el despliegue no corre).
- Llamadas cuyo endpoint no existe en el destino (verbo o ruta sin
  correspondencia).
- Codigo inalcanzable, de prueba o del navegador.
- Dependencias de compilacion (clases compartidas entre repositorios, nombres de
  paquetes Java): no son llamadas en runtime.
- Relaciones productor -> consumidor a traves del broker (seccion 8).

Cada exclusion lleva un motivo concreto, idealmente con su evidencia.

## 10. Evidencia

Toda entrada lleva `evidence` con la forma `carpeta/ruta/al/archivo:linea`,
relativa a `<sockshop-src>` (la primera parte es el repositorio:
`front-end/api/cart/index.js:16`). Para una llamada, la linea donde se invoca el
cliente HTTP. Se pueden dar varias evidencias separadas por `;`.

## 11. Como guardar el archivo

1. Copiar `ss_human_TEMPLATE.yaml` a `ss_human.yaml` en esta misma carpeta
   (`agent_v2/kg/validator/reference/`). Un segundo anotador usa otro sufijo (por
   ejemplo `ss_human_b.yaml`) y su propia etiqueta en `annotator`.
2. Completar `annotated_on` y las cuatro listas, una entrada por linea, con el
   formato de los ejemplos de la plantilla. No tocar `system`, `source_commit` ni
   `service_commits`.
3. Comprobar que el YAML es valido:
   `uv run python -c "import yaml; yaml.safe_load(open('agent_v2/kg/validator/reference/ss_human.yaml', encoding='utf-8'))"`.
4. Hacer commit del archivo **antes** de abrir el KG o los reportes. Despues, el
   validador lo usa como referencia sin cambios de codigo:

```bash
uv run python -I agent_v2/kg/cli.py validate --profile config/v2/profiles/ss_upstream.yaml \
    --kg-dir experiments/v2/kg/ss --reference agent_v2/kg/validator/reference/ss_human.yaml \
    --data-root <carpeta que contiene RE2-SS/> --out experiments/v2/kg_validation/ss
```

Escala: Sock Shop es chico (ocho servicios, seis almacenes); conviene anotar
servicio por servicio y dejar los almacenes y el broker para el final.
