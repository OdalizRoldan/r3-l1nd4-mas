Contexto: esta es una segunda revision de cierre de la etapa E0, ahora con acceso completo.
Tu primera revision (incluida en el paquete como experiments/v2/reviews/e0_review.md) dijo que
no pudo juzgar varias cosas porque no recibio specs/007/tasks.md, el codigo, las guias de
anotacion, el informe de la revision 1 ni el texto del TFG. Ahora el paquete incluye:

- La constitucion enmendada para v2, las definiciones de los subagentes de IA que hacen el
  trabajo (.claude/agents/), y las specs 007 (diseno del sistema v2) y 008 (evaluacion) con sus
  tasks.md al dia.
- Todo el codigo Python de agent_v2/ (carga de datos, lineas base, KG, validador, anotador A3,
  metricas, prueba de fuga por perturbacion, este mismo script de revision).
- Las guias de anotacion (OB y TT), la guia de revision humana, las adjudicaciones A1/A2, los
  perfiles de extraccion y las reglas del KG.
- La revision 1 original del TFG y del paper (PDF convertidos a texto), el informe que la
  analiza, la auditoria de cifras del bloque A, el alcance, las desviaciones del perfil y la
  bitacora de arranque de v2.
- La matriz del estado del arte, el borrador completo del TFG v2 (v2/tfg), la copia limpia que
  redacta la autora a mano (v2/tfg_limpio, aun casi vacia) y el borrador del paper v2.

Datos que no existen todavia y que no debes buscar: los prompts de los agentes v2, el archivo
config/v2/budgets.yaml y el diseno de fragmentacion del corpus RAG. El sistema v2 (capa 0 de
evidencia, orquestador, agentes, capa 3) aun no tiene codigo; la proxima tarea es RCE-004, la
cache de evidencia L0. Si su ausencia te impide juzgar algo, dilo y propone que deberia fijarse
antes de escribirlos.

Se pide:

1. Que cambia respecto de tu primera revision con la informacion nueva: que recomendaciones
   mantienes, cuales retiras o matizas, y que problemas nuevos aparecen. Se breve con lo que ya
   dijiste; no lo repitas entero.
2. Respuesta a la revision 1: para cada objecion del tribunal del TFG y de los revisores de
   KGSWC, si el diseno v2 la responde en sus propios terminos, la responde a medias o no la
   responde, y que falta.
3. Diseno del sistema v2 (spec 007 y su plan): si la arquitectura, los brazos A1 a A10 y la
   capa L0 permiten aislar el aporte del KG; riesgos de implementacion; que fijar en RCE-004
   (ventanas, z robusto, plantillas drain3, identificadores de evidencia, cache) para no
   sesgar la comparacion entre fuentes de conocimiento.
4. Calidad del codigo y de la procedencia: errores o riesgos que puedan invalidar resultados
   (fugas de etiqueta, rutas que llegan al LLM, semillas, metricas mal calculadas, particion
   dev/test, el criterio del validador del KG). Cita archivo y funcion.
5. Validacion del KG con anotadores de IA: lee las guias y las adjudicaciones y di cuanto del
   criterio del extractor heredan A1, A2 y A3, y que protocolo humano minimo hace falta para
   que la validacion sea defendible ante el tribunal.
6. El texto del TFG y del paper: estructura, afirmaciones que el material no sostiene,
   coherencia entre capitulos, cifras y preregistro, y que capitulos conviene escribir primero.
7. Un plan priorizado para las proximas dos semanas y una lista de recortes, actualizados con
   todo lo anterior.
