# Manifests renderizados del OpenTelemetry Demo (spec 005, OTEL-004)

`rendered.yaml` es la entrada de la **fase 2** del pipeline del KG
(`conventions.dep_env_var_suffix` sobre los `Deployment`). Se versiona como
artefacto congelado (spec 005 RF1, constitution §7).

## Por que se renderiza

El release 3.0.0 del demo **elimino del repositorio los manifests de Kubernetes
generados**; el proyecto ahora indica generarlos por cuenta propia desde el Helm
chart. `infrastructure/otel-demo/kubernetes/` no existe.

## Comando exacto que genero este archivo

```bash
docker run --rm alpine/helm template otel-demo opentelemetry-demo \
  --repo https://open-telemetry.github.io/opentelemetry-helm-charts \
  --version 0.41.0 \
  > rendered.yaml
```

Se usa `helm` dentro de un contenedor en lugar de instalarlo en el host: no anade
dependencias a la maquina y deja la version de la herramienta registrada.

## Versiones fijadas

| Componente | Version |
|---|---|
| Submodulo `infrastructure/otel-demo` | tag `3.0.0` (`1755859a`) |
| Helm chart `opentelemetry-demo` | `0.41.0` (`appVersion: 3.0.0`) |
| `helm` (imagen `alpine/helm`) | v4.2.4 |

Renderizado con **valores por defecto del chart**, sin `--set`: cualquier
desviacion seria una decision no documentada que rompe la reproducibilidad. La
seleccion de que `Deployment` es servicio del KG y cual es workload sin nodo se
hace en el perfil (`services` frente a `non_graph_workloads`), no aqui.

## Contenido

- 28 documentos `Deployment`, de los cuales solo una parte son servicios de la
  aplicacion; el resto es observabilidad (grafana, jaeger, prometheus,
  opensearch, otel-collector), infraestructura (kafka, valkey-cart,
  astronomy-db) y utilidades (flagd, load-generator, telemetry-docs,
  opamp-server, frontend-proxy, image-provider).
- Convencion de dependencias confirmada: sufijo `_ADDR` con valor `host:puerto`
  para gRPC (`cart:8080`, `product-catalog:8080`, ...) y con prefijo `http://`
  para los tres servicios HTTP (`http://email:8080`, `http://quote:8080`,
  `http://shipping:8080`).

## Como regenerarlo

Re-ejecutar el comando de arriba desde este directorio. Si cambia la version del
chart, actualizar la tabla de versiones y anotar el cambio en `tasks.md`: los
resultados del KG dejan de ser comparables con los de la corrida anterior.
