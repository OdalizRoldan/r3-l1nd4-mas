# Guia de anotacion de la topologia de runtime (anotadora H)

Esta guia explica como producir, a mano y desde el codigo, la anotacion de
referencia de la topologia de Online Boutique v0.9.0. La anotacion sirve para
validar el Knowledge Graph (spec 007 FR9.1, spec 008 RCE-005) y para medir el
acuerdo entre anotadores (kappa de Cohen). Para que esa medida tenga sentido,
la anotacion debe ser **independiente**.

## 1. Regla de independencia (leer primero)

Hasta terminar y guardar `ob_human.yaml`, **no abrir**:

- `ob.yaml` (anotador A1), `ob_a2.yaml` (anotador A2) ni
  `ob_annotator_adjudication.yaml` de esta carpeta;
- el KG (Memgraph, los Cypher generados, `experiments/v2/kg/`,
  `experiments/v2/kg_validation/`);
- el codigo de los extractores (`agent_v2/kg/`), los perfiles
  (`config/v2/profiles/`) ni documentos que describan el grafo de llamadas;
- el fork `infrastructure/k8s-cluster/` ni el KG v1.

La unica fuente es el codigo upstream (seccion 3).

## 2. Que se anota

Cuatro listas, en el archivo YAML:

| Lista | Que contiene |
|---|---|
| `calls` | Cada llamada gRPC hecha por el codigo de un servicio desplegado: origen, destino, metodo, evidencia. |
| `dependencies` | Dependencias servicio-a-servicio que no son gRPC (por ejemplo HTTP). |
| `datastores` | Aristas servicio -> almacen de datos, con relacion `USES_DB` u `OWNS_DB`. |
| `excluded` | Lo que se considero y se descarto, con el motivo. |

Se anota el sistema **tal como se despliega por defecto**: los manifiestos de
`kubernetes-manifests/` (equivalentes a `release/kubernetes-manifests.yaml` y a
los valores por defecto del helm chart). Una ruta de codigo que solo se activa
con una configuracion que el despliegue por defecto no fija no se anota como
arista: va a `excluded` con el motivo.

Una arista `calls` es **un metodo**: si A llama a dos metodos distintos de B,
son dos entradas. Si A llama al mismo metodo de B desde varios lugares, es una
sola entrada (basta una evidencia).

## 3. Donde esta el codigo

```
C:\Users\rolda\source\third_party\microservices-demo-v0.9.0
```

Commit `d138db5` (tag v0.9.0). Es de solo lectura: no modificarlo. Carpetas
utiles: `src/<servicio>/` (codigo), `protos/` (definiciones .proto),
`kubernetes-manifests/` (despliegue), `helm-chart/`.

## 4. Nombres de nodos

Usar exactamente estos nombres (asi los archivos son comparables):

| Nombre en la anotacion | Carpeta / carga de trabajo |
|---|---|
| Frontend | `src/frontend` |
| CartService | `src/cartservice` |
| ProductCatalogService | `src/productcatalogservice` |
| CurrencyService | `src/currencyservice` |
| PaymentService | `src/paymentservice` |
| ShippingService | `src/shippingservice` |
| EmailService | `src/emailservice` |
| CheckoutService | `src/checkoutservice` |
| RecommendationService | `src/recommendationservice` |
| AdService | `src/adservice` |
| LoadGenerator | `src/loadgenerator` |
| RedisCart | despliegue `redis-cart` (almacen de datos) |

Los nombres de metodo se escriben como en el `.proto` (PascalCase), aunque el
lenguaje los escriba distinto (en Java, por ejemplo, el stub usa camelCase).

## 5. Como encontrar llamadas gRPC, por lenguaje

Procedimiento general, para cada servicio:

1. Buscar donde se **crea un cliente** (stub) de otro servicio.
2. Ver **a que direccion** se conecta: normalmente una variable de entorno
   `*_SERVICE_ADDR`; confirmar en `kubernetes-manifests/<servicio>.yaml` que
   esa variable apunta al servicio destino.
3. Buscar **que metodos** se invocan sobre ese cliente.
4. Confirmar que el codigo es **alcanzable** en ejecucion (la funcion que llama
   se usa desde un handler o desde el arranque) y que el archivo forma parte del
   binario que se despliega (ver el `Dockerfile`: `ENTRYPOINT`/`CMD`).

Pistas de busqueda por lenguaje:

| Lenguaje | Creacion del cliente | Invocacion |
|---|---|---|
| Go | `pb.New<Nombre>Client(conn)`, `grpc.Dial` / `grpc.DialContext` | `.<Metodo>(ctx, &pb.<Metodo>Request{...})` |
| C# | `new <Nombre>.<Nombre>Client(channel)`, `GrpcChannel.ForAddress` | `client.<Metodo>(...)` o `<Metodo>Async(...)` |
| Node.js | `new proto.<paquete>.<Nombre>(addr, grpc.credentials...)`, `loadPackageDefinition` | `client.<metodo>(request, callback)` |
| Python | `<Nombre>Stub(channel)`, `grpc.insecure_channel(addr)` | `stub.<Metodo>(request)` |
| Java | `<Nombre>Grpc.newBlockingStub(channel)` / `newStub`, `ManagedChannelBuilder` | `stub.<metodo>(request)` |

Comandos utiles (Git Bash, desde la raiz del codigo):

```bash
grep -rn "ServiceClient(" --include=*.go src/
grep -rn "Stub(" --include=*.py src/
grep -rn "newBlockingStub\|newStub" --include=*.java src/
grep -rn "credentials\|loadPackageDefinition" --include=*.js src/
grep -rn "Client(" --include=*.cs src/
grep -rn "_ADDR" src/ kubernetes-manifests/
```

Ojo con los **clientes de prueba**: algunos servicios incluyen un programa
cliente para probarlos a mano. Si el `Dockerfile` no lo ejecuta, no es una
llamada del sistema desplegado: va a `excluded`.

## 6. Dependencias no gRPC

Por ejemplo, un servicio que hace peticiones HTTP a otro. Buscar clientes HTTP
(`requests`, `http.Get`, `fetch`, `HttpClient`, clientes de herramientas de
carga) y la variable de entorno que da el host. `kind` describe el tipo
(`HTTP`, etc.).

## 7. Almacenes de datos: USES_DB vs OWNS_DB

- `USES_DB`: el servicio lee o escribe el almacen en el despliegue por defecto.
  Evidencia: la variable de entorno o configuracion que lo apunta al almacen y,
  si es posible, la linea de codigo que lee/escribe.
- `OWNS_DB`: el servicio es **la unica carga de trabajo** configurada para usar
  ese almacen (la unica cuya configuracion lo declara). Para comprobarlo, buscar
  el nombre del almacen en todos los manifiestos. Un dueno lleva **dos**
  entradas: una `USES_DB` y una `OWNS_DB`.
- Si dos servicios usan el mismo almacen, ninguno es dueno: ambos llevan solo
  `USES_DB`.

## 8. Que se excluye (y se lista en `excluded`)

- Rutas de codigo que dependen de configuracion no activa por defecto
  (almacenes alternativos, componentes opcionales de kustomize, etc.).
- Telemetria (colectores de trazas/metricas, profilers) si esta apagada por
  defecto o no es una dependencia de la aplicacion.
- Servicios externos a la plataforma (APIs de la nube, servidores de
  metadatos).
- Clientes de prueba que no se despliegan.
- Health checks y probes, que los emite Kubernetes y no un servicio.
- Archivos locales empaquetados dentro de la imagen de un servicio, si no
  corresponden a ningun nodo de la tabla de la seccion 4 (anotarlo igualmente en
  `excluded` para dejar constancia).

Cada exclusion lleva un motivo concreto, idealmente con su evidencia.

## 9. Evidencia

Toda entrada lleva `evidence` con la forma `ruta/al/archivo:linea`, relativa a
la raiz del codigo upstream. Para una llamada, la linea donde se invoca el
metodo. Se pueden dar varias evidencias en el mismo texto, separadas por `;`.

## 10. Como guardar el archivo

1. Copiar `ob_human_TEMPLATE.yaml` a `ob_human.yaml` en esta misma carpeta
   (`agent_v2/kg/validator/reference/`).
2. Completar `annotated_on` y las cuatro listas, una entrada por linea, con el
   formato de los ejemplos de la plantilla. No tocar `system`, `annotator` ni
   `source_commit`.
3. Comprobar que el YAML es valido:
   `uv run python -c "import yaml; yaml.safe_load(open('agent_v2/kg/validator/reference/ob_human.yaml', encoding='utf-8'))"`.
4. Hacer commit de `ob_human.yaml` **antes** de abrir `ob.yaml`, `ob_a2.yaml` o
   el KG. El validador lo detecta solo (no hace falta cambiar codigo) y agrega
   la anotacion humana al calculo de kappa y de P/R/F1 en el reporte.
