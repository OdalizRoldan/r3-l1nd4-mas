# Guia practica de la revision humana (anotadora H)

Esta guia es el recorrido de trabajo para producir `ob_human.yaml` (Online
Boutique) y, despues, `tt_human.yaml` (Train Ticket). No reemplaza a las
guias normativas: **las reglas estan en `ANNOTATION_GUIDE.md` (OB) y
`ANNOTATION_GUIDE_TT.md` (TT)**. Aqui se explica como organizar el trabajo
para que la anotacion salga completa, independiente y comparable.

## 0. Archivos

| Que | Ruta (desde la raiz del repo) |
|---|---|
| Plantilla OB | `agent_v2/kg/validator/reference/ob_human_TEMPLATE.yaml` |
| Reglas OB | `agent_v2/kg/validator/reference/ANNOTATION_GUIDE.md` |
| Archivo a producir (OB) | `agent_v2/kg/validator/reference/ob_human.yaml` |
| Codigo OB (solo lectura) | `C:\Users\rolda\source\third_party\microservices-demo-v0.9.0` |
| Plantilla TT | `agent_v2/kg/validator/reference/tt_human_TEMPLATE.yaml` |
| Reglas TT | `agent_v2/kg/validator/reference/ANNOTATION_GUIDE_TT.md` |
| Archivo a producir (TT) | `agent_v2/kg/validator/reference/tt_human.yaml` |
| Codigo TT (solo lectura) | `C:\Users\rolda\source\third_party\train-ticket-v0.1.0` |

Los archivos de TT llegan a `dev-v2` con el PR #22.

## 1. Antes de empezar

1. Leer completa la guia normativa del sistema (OB: unos 15 minutos).
2. Abrir **solo** la carpeta del codigo upstream en una ventana de VS Code
   aparte (Archivo > Abrir carpeta). Asi la busqueda global (Ctrl+Shift+F)
   no puede mostrar resultados del repo de la tesis, del KG ni de las otras
   anotaciones.
3. No abrir Memgraph Lab, `experiments/v2/kg*`, `ob.yaml`, `ob_a2.yaml` ni los
   archivos de adjudicacion hasta hacer commit del propio archivo.
4. Declarar conocimiento previo. La autora conoce la topologia de Online
   Boutique por la v1 de la tesis (KG v1 sobre el fork) y, en Train Ticket,
   conoce las tres discrepancias A1/A2 sobre `TsNotificationService` porque se
   discutieron en el PR #22. Esto no invalida la anotacion, pero se deja
   escrito en un comentario al inicio del YAML (ver seccion 5). El kappa se
   reporta con esa salvedad.

Regla de oro contra el sesgo del conocimiento previo: **cada entrada se
apoya en una linea de codigo que se acaba de abrir**, no en el recuerdo. Si
no se encuentra la linea, la entrada no va.

## 2. Orden de trabajo (servicio por servicio)

Trabajar un servicio a la vez, siempre en el mismo orden de pasos. En OB son
11 servicios mas el almacen; en TT son 41 servicios, conviene hacerlo en
varias sesiones y hacer commit parcial en una rama local (sin push) al final
de cada sesion.

Para cada servicio (carpeta `src/<servicio>/` en OB, `ts-*/` en TT):

| Paso | Que hacer | Resultado |
|---|---|---|
| 1 | Ver el `Dockerfile` (OB) o la configuracion de la imagen (TT): que se ejecuta. | Saber que archivos cuentan. |
| 2 | Buscar donde se crea un cliente hacia otro servicio (tabla de la seccion 5 de la guia OB, seccion 6 de la guia TT). | Lista de destinos candidatos. |
| 3 | Para cada cliente: a que direccion apunta (variable `*_ADDR` y su valor en el manifiesto en OB; host de la URL en TT). | Destino confirmado. |
| 4 | Buscar cada metodo/endpoint invocado sobre ese cliente. | Una entrada `calls` por metodo distinto. |
| 5 | Comprobar que la funcion que llama es alcanzable (se usa desde un handler/controlador o desde el arranque). | Si no lo es, va a `excluded`. |
| 6 | Buscar almacenes de datos (variables de conexion, `application.yml`, repositorios, drivers). | Entradas `datastores`. |
| 7 | Anotar lo descartado con su motivo. | Entradas `excluded`. |
| 8 | Marcar el servicio como terminado en la lista de control (seccion 3). | |

Despues de todos los servicios: decidir `OWNS_DB` buscando el nombre de cada
almacen en todo el codigo y los manifiestos (una sola carga de trabajo lo
nombra => dueno), y en TT anotar el proxy de `ts-ui-dashboard`.

## 3. Lista de control

Copiar esta tabla en un archivo de notas propio (no en el repo) y completarla.
Sirve para no olvidar servicios y para medir el tiempo.

| Servicio | Dockerfile/config visto | Clientes encontrados | Llamadas anotadas | Almacenes | Excluidos | Minutos |
|---|---|---|---|---|---|---|
| (uno por fila, en el orden de la tabla de nombres de la guia) | | | | | | |

Al final, revisar que cada fila tiene un valor en todas las columnas (aunque
sea 0).

## 4. Como escribir cada entrada

- Copiar los nombres de nodo **exactamente** de la tabla de la guia (es lo que
  hace comparables los archivos). Un nombre mal escrito cuenta como
  desacuerdo.
- OB: el metodo como en el `.proto` (PascalCase). TT: `"<VERBO> <ruta del
  controlador destino>"`, con las variables de ruta del controlador.
- Evidencia: `ruta/relativa:linea` desde la raiz del codigo upstream, con la
  linea de la invocacion. Si hay varias, separadas por `;`.
- Ante una duda que la guia no resuelve: decidir, anotar la entrada, y
  escribir la duda como comentario YAML (`# duda: ...`) justo encima. Las
  dudas se discuten en la adjudicacion; no se resuelven mirando otras
  anotaciones.

## 5. Cabecera del archivo

Despues de copiar la plantilla, agregar al inicio un bloque de comentarios
como este (adaptarlo):

```yaml
# Anotacion humana H. Inicio: AAAA-MM-DD. Fin: AAAA-MM-DD. Tiempo total: N h.
# Conocimiento previo declarado: <lo que corresponda, ver seccion 1, punto 4>.
# Fuente unica: codigo upstream en <ruta>, commit <hash>.
```

## 6. Verificacion antes del commit

1. YAML valido (comando de la seccion 10/11 de la guia del sistema).
2. Recorrer la lista de control: ningun servicio sin revisar.
3. Buscar nombres fuera de la tabla:
   `grep -o "src: [A-Za-z]*\|dst: [A-Za-z]*\|service: [A-Za-z]*\|datastore: [A-Za-z]*" <archivo> | sort -u`
   y comparar con la tabla de nombres de la guia.
4. Toda entrada de `calls`, `dependencies` y `datastores` tiene `evidence`, y
   toda entrada de `excluded` tiene `reason`.
5. Hacer commit del archivo (solo ese archivo) y avisar. Recien entonces se
   pueden abrir las otras anotaciones y el KG.

## 7. Que pasa despues

1. Se corre el validador (Claude lo hace); el archivo se detecta solo.
2. El reporte (`experiments/v2/kg_validation/<sistema>.md`, seccion 9) agrega
   el kappa H vs A1 y H vs A2 por nivel, y P/R/F1 del KG contra H.
3. Cada desacuerdo se adjudica contra el codigo en
   `<sistema>_annotator_adjudication.yaml`, con evidencia y quien decidio.
   Los archivos de anotacion **no se editan** despues del commit: si H se
   equivoco, se registra en la adjudicacion con `corrects: H`.
4. En OB, con `ob_human.yaml` hecho se desbloquea la Fase C (carga en
   Memgraph 7689).

## 8. Errores frecuentes

- Anotar de memoria una llamada que en la version v0.9.0 ya no existe o
  cambio de metodo (OB v1 se hizo sobre un fork modificado).
- Contar clientes de prueba o codigo de `src/test/` como llamadas.
- Anotar dos veces el mismo metodo porque se llama desde dos lugares.
- Poner `OWNS_DB` sin la entrada `USES_DB` correspondiente (un dueno lleva
  las dos).
- Olvidar `excluded`: lo descartado tambien se compara y documenta el
  criterio.
- En TT: derivar `calls` del JavaScript del navegador o de las rutas del
  proxy nginx (ver guia TT, secciones 6, 7 y 12).
