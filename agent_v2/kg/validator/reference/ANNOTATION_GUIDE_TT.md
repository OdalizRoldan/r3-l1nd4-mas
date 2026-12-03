# Guia de anotacion de la topologia de runtime de Train Ticket (RE2-TT)

Esta guia explica como producir, a mano y desde el codigo, la anotacion de
referencia de la topologia de Train Ticket v0.1.0, el sistema del dataset
RCAEval RE2-TT. La anotacion sirve para validar el Knowledge Graph (spec 007
FR9.1, spec 008 RCE-030) y para medir el acuerdo entre anotadores (kappa de
Cohen). Para que esa medida tenga sentido, la anotacion debe ser
**independiente**. Es la adaptacion a Train Ticket de `ANNOTATION_GUIDE.md`
(Online Boutique); la diferencia principal es que Train Ticket se comunica por
REST (HTTP/JSON), no por gRPC.

## 1. Regla de independencia (leer primero)

Hasta terminar y guardar el archivo de anotacion, **no abrir**:

- ningun otro `tt*.yaml` de esta carpeta (anotaciones de otros anotadores ni
  `tt_annotator_adjudication.yaml`);
- el KG (Memgraph, los Cypher generados, `experiments/v2/kg/`,
  `experiments/v2/kg_validation/`);
- el codigo de los extractores (`agent_v2/kg/`), los perfiles
  (`config/v2/profiles/`) ni documentos que describan el grafo de llamadas;
- los datos de RCAEval (trazas, logs, metricas): RE2-TT es todo test.

La unica fuente es el codigo upstream (seccion 3).

## 2. Que se anota

Cuatro listas, en el archivo YAML:

| Lista | Que contiene |
|---|---|
| `calls` | Cada llamada REST hecha por el codigo de un servicio desplegado a otro servicio: origen, destino, metodo (endpoint), evidencia. |
| `dependencies` | Dependencias servicio-a-servicio sin metodo identificable (por ejemplo, rutas de un proxy). |
| `datastores` | Aristas servicio -> almacen de datos, con relacion `USES_DB` u `OWNS_DB`. |
| `excluded` | Lo que se considero y se descarto, con el motivo. |

Se anota el sistema **tal como se despliega**: los manifiestos de
`deployment/kubernetes-manifests/quickstart-k8s/` y la configuracion que cada
servicio lleva en su imagen (`src/main/resources/application.yml`,
`nginx.conf`). Lo comentado en esos archivos no esta activo.

Una arista `calls` es **un endpoint**: si A llama a dos endpoints distintos de
B, son dos entradas. Si A llama al mismo endpoint de B desde varios lugares, es
una sola entrada (basta una evidencia). Si una llamada elige el destino segun
una condicion (por ejemplo `ts-travel-service` o `ts-travel2-service` segun el
tipo de tren), cada rama es una entrada.

## 3. Donde esta el codigo

```
C:\Users\rolda\source\third_party\train-ticket-v0.1.0
```

Commit `56b95d7` (tag v0.1.0). Es de solo lectura: no modificarlo. Cada
servicio es una carpeta `ts-*/` en la raiz; el codigo Java esta en
`ts-*/src/main/java/`, la configuracion en `ts-*/src/main/resources/`.
`ts-common/` es una biblioteca, no un servicio.

## 4. Nombres de nodos

Usar exactamente estos nombres (asi los archivos son comparables). Regla: el
nombre es el del despliegue k8s en PascalCase (`ts-auth-service` ->
`TsAuthService`).

| Nombre en la anotacion | Carpeta / carga de trabajo |
|---|---|
| TsAdminBasicInfoService | `ts-admin-basic-info-service/` |
| TsAdminOrderService | `ts-admin-order-service/` |
| TsAdminRouteService | `ts-admin-route-service/` |
| TsAdminTravelService | `ts-admin-travel-service/` |
| TsAdminUserService | `ts-admin-user-service/` |
| TsAssuranceService | `ts-assurance-service/` |
| TsAuthService | `ts-auth-service/` |
| TsAvatarService | `ts-avatar-service/` |
| TsBasicService | `ts-basic-service/` |
| TsCancelService | `ts-cancel-service/` |
| TsConfigService | `ts-config-service/` |
| TsConsignPriceService | `ts-consign-price-service/` |
| TsConsignService | `ts-consign-service/` |
| TsContactsService | `ts-contacts-service/` |
| TsExecuteService | `ts-execute-service/` |
| TsFoodMapService | `ts-food-map-service/` |
| TsFoodService | `ts-food-service/` |
| TsInsidePaymentService | `ts-inside-payment-service/` |
| TsNewsService | `ts-news-service/` |
| TsNotificationService | `ts-notification-service/` |
| TsOrderOtherService | `ts-order-other-service/` |
| TsOrderService | `ts-order-service/` |
| TsPaymentService | `ts-payment-service/` |
| TsPreserveOtherService | `ts-preserve-other-service/` |
| TsPreserveService | `ts-preserve-service/` |
| TsPriceService | `ts-price-service/` |
| TsRebookService | `ts-rebook-service/` |
| TsRoutePlanService | `ts-route-plan-service/` |
| TsRouteService | `ts-route-service/` |
| TsSeatService | `ts-seat-service/` |
| TsSecurityService | `ts-security-service/` |
| TsStationService | `ts-station-service/` |
| TsTicketinfoService | `ts-ticketinfo-service/` |
| TsTicketOfficeService | `ts-ticket-office-service/` |
| TsTrainService | `ts-train-service/` |
| TsTravel2Service | `ts-travel2-service/` |
| TsTravelPlanService | `ts-travel-plan-service/` |
| TsTravelService | `ts-travel-service/` |
| TsUiDashboard | `ts-ui-dashboard/` |
| TsUserService | `ts-user-service/` |
| TsVerificationCodeService | `ts-verification-code-service/` |
| TsVoucherService | `ts-voucher-service/` |
| TsAssuranceMongo | despliegue `ts-assurance-mongo` (mongodb) |
| TsAuthMongo | despliegue `ts-auth-mongo` (mongodb) |
| TsConfigMongo | despliegue `ts-config-mongo` (mongodb) |
| TsConsignMongo | despliegue `ts-consign-mongo` (mongodb) |
| TsConsignPriceMongo | despliegue `ts-consign-price-mongo` (mongodb) |
| TsContactsMongo | despliegue `ts-contacts-mongo` (mongodb) |
| TsFoodMapMongo | despliegue `ts-food-map-mongo` (mongodb) |
| TsFoodMongo | despliegue `ts-food-mongo` (mongodb) |
| TsInsidePaymentMongo | despliegue `ts-inside-payment-mongo` (mongodb) |
| TsOrderMongo | despliegue `ts-order-mongo` (mongodb) |
| TsOrderOtherMongo | despliegue `ts-order-other-mongo` (mongodb) |
| TsPaymentMongo | despliegue `ts-payment-mongo` (mongodb) |
| TsPriceMongo | despliegue `ts-price-mongo` (mongodb) |
| TsRouteMongo | despliegue `ts-route-mongo` (mongodb) |
| TsSecurityMongo | despliegue `ts-security-mongo` (mongodb) |
| TsStationMongo | despliegue `ts-station-mongo` (mongodb) |
| TsTicketOfficeMongo | despliegue `ts-ticket-office-mongo` (mongodb) |
| TsTrainMongo | despliegue `ts-train-mongo` (mongodb) |
| TsTravel2Mongo | despliegue `ts-travel2-mongo` (mongodb) |
| TsTravelMongo | despliegue `ts-travel-mongo` (mongodb) |
| TsUserMongo | despliegue `ts-user-mongo` (mongodb) |
| TsVoucherMysql | despliegue `ts-voucher-mysql` (mysql) |

Si se encuentra un almacen de datos que no esta en la tabla, no se inventa un
nombre: va a `excluded` con el motivo.

## 5. Como escribir el metodo (endpoint)

El metodo se escribe como lo declara **el servicio llamado**, no como lo
escribe el que llama:

```
"<VERBO> <ruta del controlador>"     por ejemplo   "GET /api/v1/orderservice/order/{orderId}"
```

- `<VERBO>`: `GET`, `POST`, `PUT`, `DELETE` o `PATCH`.
- `<ruta>`: el prefijo de clase (`@RequestMapping("...")` sobre la clase del
  controlador) mas la ruta del metodo (`@GetMapping("...")`, `@PostMapping`,
  etc.), con una sola `/` entre partes, empezando con `/` y sin `/` final. Si
  el metodo no tiene ruta propia (`@PostMapping` sin argumentos) la ruta es el
  prefijo. Si el prefijo no empieza con `/` (`"api/v1/..."`), se le agrega.
- Las variables de ruta se copian con su nombre del controlador, entre llaves
  (`{orderId}`), aunque el que llama concatene otra variable.

Para encontrar el endpoint: tomar la URL de la llamada (por ejemplo
`"http://ts-order-service:12031/api/v1/orderservice/order/" + orderId`), ir al
controlador del servicio destino (`ts-order-service/src/main/java/**/controller/`)
y buscar el metodo con el mismo verbo cuya ruta coincide segmento a segmento
(una parte variable de la URL corresponde a una `{variable}` del controlador).
Si ningun endpoint del destino coincide (verbo o ruta distintos), la llamada
no se anota como `calls`: va a `excluded` con el motivo.

## 6. Como encontrar llamadas REST, por lenguaje

Procedimiento general, para cada servicio:

1. Buscar las invocaciones del cliente HTTP.
2. Determinar la URL: puede ser un literal, una concatenacion, una variable
   local asignada en ramas (`if/else`) o una constante de la clase. Seguir la
   variable hasta su asignacion.
3. El host de la URL (`http://ts-xxx-service:puerto/...`) es el nombre del
   Service de k8s del destino. Si el host no es un servicio desplegado, va a
   `excluded`.
4. Confirmar que el codigo es **alcanzable**: el metodo que contiene la llamada
   se usa desde un controlador (directa o indirectamente).

Pistas de busqueda:

| Lenguaje | Cliente | Verbo |
|---|---|---|
| Java (Spring) | `restTemplate.exchange(url, HttpMethod.X, ...)` | el argumento `HttpMethod.X` |
| Java (Spring) | `restTemplate.getForObject(url, ...)` / `postForObject(...)` | GET / POST |
| Python | `urllib.request.Request(url=...)` + `urlopen` (sin `data`) | GET |
| Python | `requests.get/post(...)` | segun la funcion |
| JavaScript / Go | clientes HTTP (`http.Get`, `fetch`, `request(...)`) | segun la funcion |

Comandos utiles (Git Bash, desde la raiz del codigo):

```bash
grep -rn "restTemplate\." --include=*.java ts-*/src/main
grep -rn "http://ts-" --include=*.java --include=*.py --include=*.js --include=*.go ts-*/ | grep -v /test/
grep -rn "@RequestMapping\|@GetMapping\|@PostMapping\|@PutMapping\|@DeleteMapping" --include=*.java ts-<destino>/src/main
```

No cuentan: los tests (`src/test/`), la carpeta `old-docs/`, `node_modules/` y
el JavaScript de `ts-ui-dashboard/static/`, que corre en el navegador del
usuario (ver seccion 7).

## 7. Dependencias sin metodo (`dependencies`)

`ts-ui-dashboard` es un nginx: sirve la interfaz estatica y reenvia
peticiones (`location ... { proxy_pass http://ts-xxx:puerto; }`) a otros
servicios. Cada servicio destino distinto de un `proxy_pass` es **una**
entrada `dependencies` desde `TsUiDashboard` con `kind: HTTP-proxy`, aunque
haya varias `location` hacia el mismo destino. No se derivan `calls` de las
rutas del proxy. Archivo: `ts-ui-dashboard/nginx.conf`.

## 8. Almacenes de datos: USES_DB vs OWNS_DB

- `USES_DB`: el servicio lee o escribe el almacen en el despliegue. Evidencia:
  la configuracion que lo apunta al almacen (`spring.data.mongodb.host` en
  `application.yml`, una cadena de conexion o un `host` en el codigo) y, si es
  posible, el codigo que lo usa (un repositorio de Spring Data, un driver).
  Una configuracion comentada no cuenta.
- `OWNS_DB`: el servicio es **la unica carga de trabajo** configurada para usar
  ese almacen. Para comprobarlo, buscar el nombre del almacen en toda la
  configuracion y el codigo. Un dueno lleva **dos** entradas: una `USES_DB` y
  una `OWNS_DB`.
- Si dos servicios usan el mismo almacen, ninguno es dueno: ambos llevan solo
  `USES_DB`.

## 9. Que se excluye (y se lista en `excluded`)

- Configuracion comentada (hosts de base de datos, colas de mensajes).
- Llamadas a hosts que no son servicios desplegados (servicios externos,
  servidores de correo).
- Llamadas cuyo endpoint no existe en el destino (verbo o ruta sin
  correspondencia).
- Codigo inalcanzable o de prueba.
- Almacenes de datos que no estan en la tabla de la seccion 4.

Cada exclusion lleva un motivo concreto, idealmente con su evidencia.

## 10. Evidencia

Toda entrada lleva `evidence` con la forma `ruta/al/archivo:linea`, relativa a
la raiz del codigo upstream. Para una llamada, la linea donde se invoca el
cliente (`restTemplate.exchange(`). Se pueden dar varias evidencias en el
mismo texto, separadas por `;`.

## 11. Como guardar el archivo

1. Copiar `tt_human_TEMPLATE.yaml` a `tt_human.yaml` en esta misma carpeta
   (`agent_v2/kg/validator/reference/`). Un anotador que no sea la autora usa
   otro sufijo (por ejemplo `tt_a2.yaml`) y su propia etiqueta en `annotator`.
2. Completar `annotated_on` y las cuatro listas, una entrada por linea, con el
   formato de los ejemplos de la plantilla. No tocar `system` ni
   `source_commit`.
3. Comprobar que el YAML es valido:
   `uv run python -c "import yaml; yaml.safe_load(open('agent_v2/kg/validator/reference/tt_human.yaml', encoding='utf-8'))"`.
4. Hacer commit del archivo **antes** de abrir cualquier otra anotacion o el
   KG. El validador lo detecta solo (no hace falta cambiar codigo) y agrega la
   anotacion al calculo de kappa y de P/R/F1 en el reporte.

Escala: Train Ticket tiene muchas mas llamadas que Online Boutique; conviene
anotar servicio por servicio (por carpeta) y anotar al final los almacenes y
el proxy.

## 12. Casos dudosos (aclaraciones del 2026-12-03)

Estas reglas cierran los puntos donde la primera version de la guia no era
explicita. No agregan criterios nuevos: precisan como se aplican los de las
secciones 5 a 10.

1. **Invocacion comentada.** Si un metodo contiene una llamada REST pero todas
   las lineas que lo invocan estan comentadas, el metodo es inalcanzable
   (seccion 6, paso 4): la llamada va a `excluded` con el motivo "inalcanzable"
   y la evidencia de la linea comentada. Lo mismo si el metodo no se invoca
   desde ningun lugar.
2. **Verbo o ruta sin endpoint.** Si la peticion llega al host del destino pero
   ningun endpoint coincide en verbo y ruta, no es `calls` ni `dependencies`:
   va a `excluded` como "endpoint inexistente", aunque en ejecucion el destino
   responda (por ejemplo con 405).
3. **Ruta que encaja en varios endpoints.** Se comparan segmento a segmento:
   un segmento literal de la URL debe coincidir con un segmento literal del
   controlador, y un segmento que la URL arma con una variable se empareja con
   una `{variable}` del controlador, nunca con un literal. Si aun asi quedan
   dos candidatos, se elige el que tiene mas segmentos literales en comun y se
   anota la duda en `excluded` con el endpoint descartado.
4. **URL asignada en ramas o en una constante.** La evidencia obligatoria es
   la linea del cliente (`restTemplate.exchange(`, `urlopen(`). Se puede
   agregar despues, separada por `;`, la linea donde se arma la URL; no cambia
   la comparacion.
5. **Mismo endpoint desde varios metodos del llamador.** Una sola entrada, con
   las evidencias separadas por `;` (seccion 2).
6. **Rutas del proxy que no existen en el destino.** La seccion 7 cuenta
   destinos, no rutas: cada destino distinto de un `proxy_pass` es una entrada
   `dependencies`, exista o no la ruta en sus controladores.
7. **Alcance de la busqueda para `OWNS_DB`.** Se busca el nombre del almacen en
   `ts-*/` (codigo y `src/main/resources/`) y en
   `deployment/kubernetes-manifests/quickstart-k8s/`. Otros manifiestos
   (`docker-compose.yml`, helm, etc.) no definen el despliegue anotado y no se
   consideran.
8. **Almacen desplegado que ningun servicio nombra.** No es arista: va a
   `excluded` con el motivo "desplegado sin uso" (seccion 9).
