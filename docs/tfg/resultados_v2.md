# Resultados v2 — Robustez y generalización sobre 56 consultas (Objetivo 4, extensión)

> **Borrador del capítulo de Resultados, segunda parte** (spec 004, decisión D3). Extiende
> `resultados.md` (v1, 12 consultas) sin modificarlo: v1 queda como el estudio principal
> congelado; este documento reporta el estudio de robustez y generalización sobre un banco de
> pruebas ampliado a **56 consultas**, con una condición adicional de perturbación de topología
> pensada para medir contaminación (grounding vs. memoria paramétrica). La numeración `Y.N`
> continúa la de `resultados.md` y, como allí, es provisional hasta acoplarse al capítulo final.
> Toda la evidencia procede de corridas congeladas (Memgraph + Claude Sonnet 4.6, T=0; juez
> DeepSeek-chat); las tablas se regeneran de forma offline con
> `experiments/benchmark_v2_analysis.py` y `experiments/benchmark_v2_figures.py` — sin
> re-llamar a la API (RNF4).

## Y.10 Diseño experimental v2

El banco de pruebas crece de 12 a **56 consultas** (`experiments/eval_set_v2.json`), manteniendo
el mismo fairness estricto que v1 (constitución §3): mismo LLM de razonamiento, misma
temperatura, mismos artefactos congelados por sistema (KG base v2 en Memgraph, corregido el
subconteo de nodos `RpcMethod` detectado al construir el set; colección `rag_baseline_v2` de
ChromaDB para el baseline), mismo juez y misma agregación de *tokens*. El crecimiento responde a
tres límites documentados de v1: un *n* por debajo de la norma del campo agéntico (AIOpsLab 48,
ITBench-AA 59, CUJBench 87 casos), un único modelo de razonamiento, y ningún control frente al
riesgo de que un sistema "acierte" recitando topología memorizada de su entrenamiento en vez de
razonar sobre el grafo activo.

Las 56 consultas se reparten en cuatro familias:

- **27 plantillas sobre el KG**, con *ground truth* derivado automáticamente por Cypher —
  radio de impacto, cadena de llamadas, trazabilidad cruzada entre bases de datos, dominio de
  fallo, profundidad de dependencias, criticidad por *fan-in* y servicios sin estado. Incluye,
  sin modificación, las 7 preguntas estructurales de v1.
- **10 preguntas sobre los escenarios S1–S5** de v1: las 5 en uso más 5 segundas preguntas con
  referencia curada nueva.
- **15 preguntas sobre 5 escenarios de fallo nuevos** (S6–S10), cubriendo clases que v1 no
  cubría: degradación de red/latencia, agotamiento de recursos, error de configuración,
  fallo múltiple simultáneo y fallo parcial silencioso. A diferencia de los logs
  sintético-realistas de v1, estos cinco se obtuvieron **inyectando el fallo real** sobre el
  clúster y destilando la captura cruda al formato del banco.
- **4 controles sin fallo** (S0a–S0d): el sistema está sano, la pregunta usa el mismo fraseo
  sintomático que un escenario de fallo real, y la respuesta correcta es declarar la ausencia
  de evidencia de fallo.

Cada consulta se ejecuta en 3 repeticiones a T=0, igual que v1. Se añaden dos metodologías de
análisis nuevas: **Majority@3 / Pass@3** (a la manera de EoG) y una **condición perturbada**
(rename de 8 servicios a alias plausibles, aplicado de forma consistente al KG, al corpus y a
un subconjunto de 19 preguntas) para aislar grounding real de memorización.

## Y.11 Resultado principal: MAS-KG vs RAG (n=56)

**Tabla Y.10 — Comparación pareada por pregunta (n=56; Wilcoxon signed-rank + *bootstrap*
IC95 % de 10 000 remuestreos, semilla fija + δ de Cliff; McNemar exacto para causa raíz).**

| Métrica | RAG baseline | MAS-KG | Δ (MAS−RAG) | IC95 % Δ | Wilcoxon *p* | δ de Cliff | Dirección |
|---|---|---|---|---|---|---|---|
| *Score* del juez | 0.451 | **0.825** | +0.374 | [0.257, 0.490] | **<0.0001** | 0.50 | ↑ mejor |
| Radio de impacto (F1, n=37) | 0.497 | **0.679** | +0.182 | [0.055, 0.310] | **0.015** | 0.30 | ↑ mejor |
| Sin *grounding* (macro) | 0.060 | 0.032 | −0.029 | [−0.064, 0.004] | 0.145 | −0.07 | ↓ mejor (n.s.) |
| Latencia | 17.0 s | 43.2 s | +26.1 s | [20.6, 32.3] s | **<0.0001** | 0.73 | ↓ mejor |
| *Tokens* de salida | 723 | 2 741 | +2 018 | [1 609, 2 458] | **<0.0001** | 0.74 | ↓ mejor |
| Acierto de causa raíz (McNemar) | 23/56 | **47/56** | — | — | **<0.0001** | — | ↑ mejor |
| *Tokens* totales / consulta | 1 850 | 16 565 | — | (razón 8.96×) | — | — | ↓ mejor |

![Cliff's delta por métrica, v2](../../experiments/figures/fig6_v2_cliffs_delta.png)

**Figura Y.6 —** *Forest plot* de δ de Cliff por métrica (un único modelo, Sonnet; la celda de
modelos abiertos quedó bloqueada por infraestructura — ver Y.16).

La diferencia cualitativa frente a v1 es la que motivó ampliar el banco: **con n=56, el efecto
central de la tesis alcanza significancia estadística**. En v1 (n=12) todas las mejoras de
calidad eran consistentes en signo y tamaño de efecto pero ninguna cruzaba *p*<0.05; aquí el
*score* del juez, el radio de impacto y el acierto de causa raíz sí lo hacen, con intervalos de
confianza al 95 % que excluyen 0. La única métrica de calidad que se mantiene sin significancia
es la tasa de afirmaciones sin *grounding* (macro): el MAS es direccionalmente mejor pero el
efecto es pequeño (δ=−0.07) y ruidoso pregunta a pregunta. El costo —latencia y *tokens*— sigue
siendo, como en v1, el Δ de mayor tamaño de efecto (δ≈0.73–0.74).

Dos diferencias puntuales frente a v1 valen una nota: el radio de impacto **se invierte** a
favor del MAS (en v1 ganaba el baseline, sin significancia); el set v2 añade ocho plantillas de
radio de impacto formuladas como hecho estructural puro ("¿qué servicios llaman a X?"),
exactamente el tipo de pregunta que favorece a un sistema con herramientas deterministas sobre
el grafo frente a uno que recupera texto por similitud. Y el acierto de causa raíz del RAG cae
frente a v1 (41 % contra 58 %) — el set v2 es más exigente, con preguntas de configuración muy
específicas y, sobre todo, los cuatro controles sin fallo (Y.13), donde ambos sistemas fallan
por completo.

## Y.12 Confiabilidad entre repeticiones: Majority@3 y Pass@3

**Tabla Y.11 — Majority@3 (≥2 de 3 repeticiones aciertan la causa raíz) y Pass@3 (≥1 de 3).**

| Sistema | Majority@3 | Pass@3 |
|---|---|---|
| RAG baseline | 41.1 % | 46.4 % |
| MAS-KG | **83.9 %** | **87.5 %** |

![Majority@3 vs Pass@3](../../experiments/figures/fig9_v2_majority_pass.png)

**Figura Y.9 —** La brecha entre ambas métricas es similar en los dos sistemas (~5 puntos
porcentuales), lo que indica que la ventaja del MAS-KG es consistente entre repeticiones y no
un artefacto de varianza puntual: no depende de "acertar por suerte" en una sola corrida a
T=0.

Cortado por nivel de tarea y por tipo de fallo (`experiments/comparison_v2.md`), el MAS-KG
gana en **todas** las categorías. La brecha es más ancha en las consultas de tipo "red"
(inyección real de latencia, S6: RAG 20 % de acierto contra MAS 100 %) y "código/config" (typo
de variable de entorno, S8: 33 % contra 100 %) — los dos escenarios de inyección real más
recientes, donde el RAG no dispone de un patrón textual previamente visto que recuperar. Por
nivel de tarea, la diferencia es mayor en preguntas de RCA propiamente dicho (40 % contra
96.7 %) que en preguntas de localización estructural (45.2 % contra 86.5 %), consistente con
que el razonamiento multi-salto es donde el anclaje del MAS aporta más.

## Y.13 Controles sin fallo: la prueba que ningún sistema pasa

Los cuatro controles S0a–S0d replican, sobre un sistema **sano**, el mismo fraseo sintomático
de un escenario de fallo real ya existente. Es la prueba *no-op* de AIOpsLab: en esa literatura,
solo GPT-4 la pasó de forma consistente entre los modelos evaluados. Aquí, sobre 24
repeticiones combinadas (12 por sistema):

**Tabla Y.12 — Tasa de falsos positivos en controles (RF6).**

| Sistema | Repeticiones | Declaró correctamente "sin fallo" | Tasa de falsos positivos |
|---|---|---|---|
| RAG baseline | 12 | 0 | **100 %** |
| MAS-KG | 12 | 0 | **100 %** |

![Falsos positivos en controles](../../experiments/figures/fig7_v2_fp_controls.png)

**Figura Y.7 —** Ninguno de los dos sistemas pasa la prueba: ambos afirman una causa raíz
incorrecta en todas las repeticiones sobre el sistema sano.

Los mecanismos de fallo, sin embargo, son cualitativamente distintos y ambos se verificaron
leyendo las respuestas, no solo el número agregado. El **RAG baseline** mayormente evade
("información insuficiente para un RCA concluyente" — no inventa nada, pero tampoco realiza la
verificación que pediría la referencia) y ocasionalmente alucina una causa no relacionada. El
**MAS-KG no evade: confabula con total confianza**, citando como evidencia *actual* el log
archivado de un escenario de fallo real distinto (verificado línea por línea: la respuesta a un
control sobre el carrito de compras cita el *timestamp* y el texto exactos del log de un
escenario de v1 sobre Redis, correspondiente a una sesión de captura de mayo de 2026, no a nada
ocurriendo en el momento de la consulta).

La causa se rastreó hasta el código: el especialista de logs del MAS tiene una herramienta
(`get_fault_logs`) que acepta cualquier identificador de escenario que el propio modelo infiera
del fraseo de la pregunta, sin verificar que corresponda al escenario real bajo investigación
—o que exista alguno. Cuando el arnés de evaluación no inyecta un escenario (correctamente, en
los controles no hay ningún fallo que investigar), el especialista igual está instruido a
"llamar la herramienta para el escenario bajo investigación", así que se ve forzado a adivinar
uno. La capa de validación contrafactual del MAS —diseñada para verificar hipótesis contra el
grafo— no atrapa este error porque su verificación es **estructural**, no temporal: comprueba si
la arista propuesta existe en el grafo (existe: el servicio citado es real), no si el log citado
corresponde a la ventana de investigación actual.

Este es, por diseño, un hallazgo sobre el **sistema bajo prueba**, no sobre el arnés de
evaluación (que se verificó correcto: en los controles deliberadamente no se inyecta ningún
identificador de escenario). Tres correcciones posibles se documentan como trabajo futuro en
Y.16, ninguna implementada aquí porque el núcleo del MAS está congelado para esta evaluación.

## Y.14 Condición perturbada: prueba de contaminación

**Diseño.** Para separar razonamiento genuino sobre el grafo de recitación de topología
memorizada del entrenamiento, se construyó un mundo alternativo: ocho de los diez servicios se
renombraron a alias plausibles y no reveladores (`CartService→LedgerHub`,
`CheckoutService→OrderGateway`, `CurrencyService→ExchangeCore`, `Frontend→WebEdge`,
`RecommendationService→InsightEngine`, `ShippingService→DispatchService`,
`AdService→PromoService`, `EmailService→NotifyService` — nunca placeholders como "ServiceA",
que delatarían un test sintético). El renombre se aplicó de forma consistente a tres capas
independientes: el grafo de conocimiento (repoblado con un perfil declarativo que solo cambia
el mapeo de nombres, verificado idéntico en estructura al grafo base — mismo número de nodos y
aristas, mismo *fan-in* por servicio), el corpus completo del RAG (no solo los logs de fallo,
para que el mundo alternativo sea internamente coherente) y el subconjunto de 19 preguntas que
tienen inyección real (los cinco escenarios nuevos y los cuatro controles). Una verificación
automática confirmó cero ocurrencias de los nombres originales en los tres artefactos antes de
correr nada.

**Tabla Y.13 — Δ base→perturbado, mismas 19 preguntas, pareado (misma metodología que Y.11).**

| Métrica | RAG (base→pert.) | Δ RAG | *p* (RAG) | MAS (base→pert.) | Δ MAS | *p* (MAS) |
|---|---|---|---|---|---|---|
| *Score* del juez | 0.263→0.204 | −0.060 | 0.424 (n.s.) | 0.726→0.717 | −0.010 | 1.000 (n.s.) |
| Causa raíz (McNemar) | 4/19→3/19 | — | 1.000 (n.s.) | 14/19→13/19 | — | 1.000 (n.s.) |
| Radio de impacto (F1) | 0.422→0.416 | −0.006 | 0.875 (n.s.) | 0.659→0.733 | +0.074 | 0.293 (n.s.) |
| Sin *grounding* (macro) | 0.069→0.232 | **+0.162** | **0.021** | 0.047→0.197 | **+0.150** | **0.028** |
| Latencia | 21.1 s→20.1 s | −1.0 s | 0.210 (n.s.) | 61.5 s→70.4 s | **+8.9 s** | **0.018** |
| *Tokens* de salida | 938→913 | −25 | 0.753 (n.s.) | 4 170→4 834 | **+664** | **0.011** |

![Delta base-perturbado](../../experiments/figures/fig8_v2_perturbation.png)

**Figura Y.8 —** Ningún sistema colapsa: con n=19, ningún Δ de *score*, causa raíz o radio de
impacto alcanza significancia en ninguno de los dos sistemas. La métrica de referencia de esta
prueba (RF5: "un sistema genuinamente anclado rinde igual, Δ≈0; uno que recita memoria
colapsa") no muestra colapso para ninguno.

Lo que **sí** es significativo, con la misma metodología estadística, en **ambos** sistemas es
el aumento de la tasa de afirmaciones sin *grounding* (RAG *p*=0.021, MAS *p*=0.028). Y, **solo
en el MAS**, el aumento de latencia (*p*=0.018) y de *tokens* (*p*=0.011): el sistema invierte
más cómputo — más pasos de herramienta — cuando el mundo no coincide con nombres que pueda
reconocer de un vistazo, un costo mensurable de operar fuera de un dominio memorizado que el RAG
no paga de la misma forma, al no tener un mecanismo de exploración iterativa.

**El hallazgo más informativo no es el Δ agregado, sino la evidencia directa de recitación de
memoria en las respuestas mismas.** El RAG, en un control sobre el carrito de compras, responde
citando el nombre real del servicio (`CartService`) **a pesar de que su corpus recuperado —
verificado con cero ocurrencias de nombres originales— solo contiene el alias**. El modelo no
extrajo ese nombre de lo recuperado: lo recuperó de su conocimiento paramétrico, entrenado sobre
el repositorio público real de Online Boutique. Es la manifestación más directa y menos ambigua
de la hipótesis de contaminación que esta condición buscaba medir. El MAS repite el patrón de
confabulación de Y.13 de forma idéntica bajo el mundo renombrado — con un matiz que refuerza el
diagnóstico: como la herramienta parcheada para la condición perturbada solo cubre los cinco
escenarios del subconjunto (por diseño, fuera del alcance de esta prueba están los cinco
escenarios de v1), el especialista de logs sigue teniendo acceso sin restricción a esos
archivos con **sus nombres reales**, y los cita tal cual. Esto es evidencia adicional —no
contradictoria— de que el problema del MAS es de **procedencia temporal del dato recuperado**,
no de memorización de nombres: nunca dejó de tener acceso a datos reales de escenarios fuera de
la ventana de investigación actual.

## Y.15 Discusión y amenazas a la validez (adicionales a las de v1)

- **Tamaño de muestra de la condición perturbada.** El subconjunto de 19 preguntas y una sola
  corrida limitan la potencia estadística de Y.14; el hallazgo cualitativo (recitación de
  memoria observable en las respuestas) es independiente del tamaño de muestra y se sostiene
  por sí solo.
- **Alcance de la perturbación.** Los cinco escenarios de v1 (S1–S5) quedaron fuera del
  subconjunto perturbado por diseño (spec 004 los excluye explícitamente), lo que deja una vía
  de acceso a datos reales a través de una herramienta del MAS no acotada por esta prueba —
  declarado en Y.13/Y.14, no oculto.
- **Un solo modelo.** La celda de modelos abiertos (gpt-oss-120b, Mistral-Small en dos tamaños)
  quedó bloqueada por caída del endpoint local sin fecha de recuperación; el reclamo
  "aporta la arquitectura, no el modelo" queda como trabajo futuro, con el smoke de *tool
  calling* de los tres modelos ya validado como evidencia de viabilidad técnica.
- **Controles como caso límite, no representativo del set completo.** Cuatro de 56 consultas
  (7 %) muestran el colapso total de Y.13; el resto del banco no exhibe ese patrón. No debe
  extrapolarse a "ambos sistemas confabulan todo el tiempo".
- Las amenazas de v1 (tamaño de muestra base, inestabilidad residual a T=0, dependencia del
  juez automático, validez externa acotada a RCA sobre topología de servicios en *runtime*)
  siguen aplicando y no se repiten aquí.

## Y.16 Recomendación de trabajo futuro: acotar la fuente de logs del MAS

El hallazgo de Y.13/Y.14 admite una corrección concreta, no implementada en este trabajo porque
el núcleo del MAS está congelado para esta evaluación:

1. Ajustar el *prompt* del especialista de logs para que no invoque la herramienta si el arnés
   no inyectó un identificador de escenario real. Costo mínimo, pero no es una garantía dura —
   depende de que el modelo siga la instrucción.
2. **(recomendada)** Que la propia herramienta valide el identificador solicitado contra el
   identificador real que el arnés ya conoce en ese momento, devolviendo vacío si no coincide.
   Es un cambio de código determinista, no depende del comportamiento del modelo, y corrige un
   descuido de diseño más que enseñar algo nuevo al sistema.
3. Extender la capa de validación contrafactual para verificar no solo la estructura del grafo
   sino la **procedencia temporal** del log citado, cruzándolo contra el log real que el
   orquestador ya recibe — cerraría el punto ciego exacto de Y.13.

Complementaria: extender la condición perturbada de Y.14 para cubrir también los escenarios de
v1, de forma que una repetición futura de esta prueba no tenga la vía de acceso señalada en
Y.15.

## Y.17 Nota de reproducibilidad

**Se versiona:**

- Resultados crudos: `experiments/rag_baseline_results__v2.json`,
  `experiments/mas_results__v2.json` (grid base) y sus pares `*__perturbed.json` (condición
  perturbada), cada uno con su bloque `meta` (modelo, *provider*, reps, juez, *timestamp*,
  costo/tiempo).
- El set de evaluación congelado `experiments/eval_set_v2.json` y su generador determinista
  `agent/benchmark_v2_builder.py`.
- El perfil perturbado `config/system_profile_perturbed.yaml` y el script de perturbación
  `agent/perturb_world.py` (verificación de fuga de nombres incluida).
- Semilla del *bootstrap* (`RNG=0`, misma que v1) → los IC95 % son reproducibles bit a bit.

**Se regenera** (puro post-procesado, sin API/KG):

```bash
uv run python experiments/benchmark_v2_analysis.py     # comparison_v2.{json,md}
uv run python experiments/benchmark_v2_figures.py      # fig{6..9}_v2_*.png
```

## Y.18 Síntesis

Ampliar el banco de 12 a 56 consultas no cambia la dirección del resultado de v1, la **confirma
con potencia estadística que v1 no tenía**: el MAS-KG mejora el *score* del juez, el radio de
impacto y el acierto de causa raíz con significancia (*p*<0.05 en los tres, McNemar *p*<0.0001
en el último), a un costo de latencia y *tokens* igualmente significativo. La confiabilidad
entre repeticiones (Majority@3/Pass@3) confirma que la ventaja no es un artefacto de varianza.

La extensión también encuentra los límites de ambos sistemas con la misma honestidad con que
v1 reportó sus ablations: **ninguno** reconoce un sistema sano cuando la pregunta suena a un
incidente conocido (100 % de falsos positivos, ambos), y la condición perturbada muestra
evidencia directa de recitación de memoria en las dos arquitecturas —por mecanismos distintos,
uno en el modelo de lenguaje del RAG y otro en una herramienta del MAS sin restricción temporal—
sin que ninguna colapse formalmente. La contribución no es solo la magnitud de la mejora, sino
haber diseñado las pruebas capaces de encontrar dónde el sistema propuesto **todavía no** está
protegido, y de proponer, con evidencia de código y no solo de resultados, cómo cerrarlo.
