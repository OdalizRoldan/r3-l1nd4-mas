# Auditoria humana del KG de Train Ticket (RE2-TT)

Protocolo de spec 008 CE12 (RCE-009). La referencia de TT fue asistida por un LLM
(anotadores A1 y A2); esta auditoria la controla con una persona. Se hace despues de
la anotacion propia (`ANNOTATION_GUIDE_TT.md`, archivo `tt_human.yaml`) o en lugar de
ella si no hay tiempo, pero siempre **antes** de abrir el KG o los reportes.

## 1. Regla de independencia

Mientras se audita, valen las mismas prohibiciones que en la guia (seccion 1): no abrir
el KG, `experiments/v2/kg_validation/` (alli esta la clave de esta auditoria), las otras
anotaciones ni los datos de RCAEval. La unica fuente es el codigo de Train Ticket v0.1.0
(`C:\Users\rolda\source\third_party\train-ticket-v0.1.0`).

## 2. Que contiene la planilla

`tt_audit_sheet.csv` (esta carpeta) tiene una fila por item, en orden aleatorio. Cada
item es un par origen -> destino con nombres de Kubernetes:

- `tipo = servicio`: la pregunta es si existe en el despliegue una llamada **alcanzable**
  de origen a destino (cualquier endpoint, o el proxy de `ts-ui-dashboard`).
- `tipo = almacen`: la pregunta es si origen lee o escribe ese almacen en el despliegue.
- `tipo = proxy`: origen es siempre `ts-ui-dashboard` (nginx); la pregunta es si su
  configuracion (`ts-ui-dashboard/nginx.conf`) reenvia peticiones a destino
  (guia, secciones 7 y 12.6).

La planilla mezcla pares que el KG tiene y pares que no tiene, en proporcion no
declarada. Nada en la fila indica cual es cual ni por que se eligio.

## 3. Como responder

1. Copiar `tt_audit_sheet.csv` como `tt_audit_sheet_filled.csv` en esta carpeta.
2. Para cada fila, buscar en el codigo con los mismos criterios de la guia (secciones
   6 a 9 y 12): host del destino en la URL, endpoint existente, codigo alcanzable desde
   un controlador, configuracion no comentada.
3. Completar:
   - `respuesta`: `si`, `no` o `duda`.
   - `evidencia`: `archivo:linea` de la llamada o la configuracion (obligatoria si la
     respuesta es `si`; si es `no`, la busqueda hecha, por ejemplo `grep ts-x en ts-y/`).
   - `nota`: libre, en especial para `duda`.
4. Guardar y hacer commit del archivo lleno **antes** de abrir la clave o el KG.

Tiempo estimado: unos 2 a 3 minutos por item.

## 4. Segunda persona

`tt_audit_second.csv` es una submuestra de la planilla para otra persona (la tutora o
un companero), con las mismas instrucciones y la misma regla de independencia. Su copia
llena se guarda como `tt_audit_second_filled.csv`. Mide el acuerdo humano-humano (kappa
de Cohen). La autora declara su conocimiento previo del sistema
(`GUIA_REVISION_HUMANA.md`, seccion 1.4).

## 5. Que se calcula despues

`uv run python -m agent_v2.kg.audit.audit_sheet score` cruza las respuestas con la clave:

- precision de los pares del KG que las trazas no observaron (con IC exacto al 95 %);
- proporcion de negativos confirmados como ausentes (con IC exacto al 95 %);
- kappa entre las dos personas en la submuestra.

Las `duda` se reportan aparte y no entran en las proporciones. Las discrepancias las
adjudica una persona; un LLM puede buscar evidencia pero no decide.

## 6. Guia congelada

Esta instruccion, `ANNOTATION_GUIDE_TT.md`, `GUIA_REVISION_HUMANA.md` y la plantilla
quedaron congeladas el 2026-12-10 (`FROZEN.json`, con sha256). Un cambio posterior es una
desviacion registrada en `FROZEN.json` con fecha y motivo, y una prueba de CI lo detecta.
