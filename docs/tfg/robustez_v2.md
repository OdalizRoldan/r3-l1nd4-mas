# Robustez y generalización — Benchmark v2 (Objetivo 4, extensión)

> **Borrador de la sección de robustez** (BEN-014, spec 004, decisión D3). Complementa
> `resultados.md` sin modificarlo: v1 (12 consultas, `resultados.md`) queda como estudio
> principal congelado; este documento es el estudio de robustez y generalización sobre el
> set v2 (~56 consultas, spec 004). La numeración `Z.N` es provisional. Estado: cubre la celda
> Sonnet del grid factorial completo (BEN-008a, 11-07-26), la condición perturbada (BEN-010/011,
> 12-07-26) y el análisis estadístico pareado formal (BEN-012, 12-07-26 —
> `experiments/benchmark_v2_analysis.py`, Wilcoxon/bootstrap IC95%/δ de Cliff/McNemar, misma
> metodología y semilla que `agent/mas_vs_baseline.py` de v1) y sus figuras (BEN-013,
> `experiments/figures/fig{6..9}_v2_*.png`). Falta únicamente la celda de modelos abiertos
> (BEN-008b, bloqueada por infraestructura — ver nota en tasks.md).

## Z.1 Diseño experimental v2

Mismo protocolo de fairness que v1 (constitución §3): mismo LLM de razonamiento (Sonnet 4.6,
T=0), mismo juez (DeepSeek-chat), mismos artefactos congelados por sistema (KG base v2 en
Memgraph — corregido por BEN-000 — y, para el RAG, la colección `rag_baseline_v2` de
ChromaDB, BEN-006). El set de consultas crece de 12 a **56** (`experiments/eval_set_v2.json`,
BEN-004): 27 plantillas sobre el KG (ground truth 100% derivado por Cypher), 10 preguntas de
los escenarios v1 S1–S5 (5 en uso + 5 segundas preguntas recién curadas), 15 preguntas sobre
los 5 escenarios de fallo nuevos S6–S10 (inyección real sobre el clúster, BEN-001/002) y **4
controles sin fallo** S0a–S0d (BEN-003) — la respuesta correcta en estos últimos es declarar
la ausencia de evidencia de fallo, y cada uno está pareado por fraseo sintomático con un
escenario de fallo real ya existente (S0a~S1, S0b~S2, S0c~S7, S0d~S6).

Corrida BEN-008a (11-07-26): las 2 celdas obligatorias de Sonnet (RAG y MAS-KG full), 56×3
repeticiones, juez activo, `--queryset v2`. Ambas completaron 56/56 sin ítems fallidos.

## Z.2 Resultado principal (estadística formal, Sonnet, n=56)

**Tabla Z.1 — RAG baseline vs MAS-KG, pareado por pregunta (BEN-012: Wilcoxon signed-rank +
bootstrap IC95% de 10 000 remuestreos, semilla fija + δ de Cliff; McNemar exacto para causa
raíz). Ver `experiments/comparison_v2.md` para el detalle completo y
`experiments/figures/fig6_v2_cliffs_delta.png` para el forest plot.**

| Métrica | RAG | MAS-KG | Δ (MAS−RAG) | IC95% Δ | Wilcoxon p | δ de Cliff | Dirección |
|---|---|---|---|---|---|---|---|
| *Score* del juez | 0.451 | **0.825** | +0.374 | [0.257, 0.490] | **<0.0001** | 0.50 | ↑ mejor |
| Blast-radius F1 (n=37) | 0.497 | **0.679** | +0.182 | [0.055, 0.310] | **0.015** | 0.30 | ↑ mejor |
| Sin *grounding* (macro) | 0.060 | 0.032 | −0.029 | [−0.064, 0.004] | 0.145 | −0.07 | ↓ mejor (n.s.) |
| Latencia | 17.0 s | 43.2 s | +26.1 s | [20.6, 32.3] s | **<0.0001** | 0.73 | ↓ mejor |
| *Tokens* de salida | 723 | 2 741 | +2 018 | [1 609, 2 458] | **<0.0001** | 0.74 | ↓ mejor |
| Acierto causa raíz (McNemar) | 23/56 | **47/56** | — | — | **<0.0001** | — | ↑ mejor |
| *Tokens* totales / consulta | 1 850 | 16 565 | — | (ratio 8.96×) | — | — | ↓ mejor |

**A diferencia de v1 (n=12, donde ninguna mejora de calidad alcanzaba significancia — sólo el
costo la alcanzaba), con n=56 el efecto central de la tesis SÍ es estadísticamente
significativo**: *score* del juez, blast-F1 y acierto de causa raíz tienen p<0.05 (los dos
primeros con bootstrap IC95% que excluye 0; McNemar p<0.0001 en el tercero). La única métrica
de calidad que sigue sin alcanzar significancia es la tasa *ungrounded* macro (p=0.145) — el
MAS es direccionalmente mejor pero el efecto es pequeño (δ=−0.07) y ruidoso entre preguntas. El
costo (latencia, *tokens*) es, igual que en v1, significativo y de tamaño de efecto grande
(δ≈0.73-0.74).

**Majority@3 / Pass@3 (EoG) y tasa de falsos positivos en controles** (BEN-012;
`experiments/figures/fig9_v2_majority_pass.png`, `fig7_v2_fp_controls.png`):

| | RAG | MAS-KG |
|---|---|---|
| Majority@3 (≥2/3 reps aciertan) | 41.1 % | **83.9 %** |
| Pass@3 (≥1/3 reps aciertan) | 46.4 % | **87.5 %** |
| Falsos positivos en S0a–S0d (RF6) | 100 % | 100 % |

La brecha Majority@3 vs Pass@3 es similar en ambos sistemas (~5pp), es decir, ninguno depende
fuertemente de "acertar por suerte" en una sola repetición — la ganancia del MAS es consistente
entre repeticiones, no un artefacto de varianza. La tasa de falsos positivos en los controles es
igual de mala en ambos (100 %) — ver Z.3.

Dos diferencias frente a v1 que vale la pena señalar sin sobre-interpretar:

- **Blast-radius F1 invierte a favor del MAS** (0.679 vs 0.497, ahora significativo p=0.015;
  en v1 el baseline ganaba nominalmente y sin significancia, 0.630 vs 0.579). El set v2 añade 8
  plantillas nuevas de `blast_radius` formuladas como hecho estructural puro ("¿qué servicios
  llaman a X?", BEN-004) — exactamente el tipo de pregunta que favorece a un sistema con
  herramientas deterministas sobre el grafo frente a uno que recupera texto por similitud.
- **El acierto de causa raíz del RAG cae fuerte frente a v1** (41 % vs 58 % en v1, 7/12). El
  set v2 es más exigente: incluye preguntas de configuración muy específicas (p. ej. S8-Q3,
  "¿qué variable de entorno...") y, sobre todo, los 4 controles sin fallo — ver Z.3, donde
  **ambos** sistemas fallan por completo.

**Cortes por nivel de tarea y tipo de fallo** (`experiments/comparison_v2.md`, tablas
completas): el MAS-KG gana en **todas** las categorías de `fault_type`, más marcado en "red"
(RAG 20 % vs MAS 100 % de acierto) y "codigo" (33 % vs 100 %) — precisamente los escenarios de
inyección real más nuevos (S6, S8) donde el RAG no tiene un patrón textual claro que recuperar.
En `task_level`, la brecha es más ancha en "RCA" (RAG 40 % vs MAS 96.7 %) que en "localizacion"
(45.2 % vs 86.5 %) — consistente con la hipótesis de que el razonamiento multi-salto es donde
el anclaje estructural del MAS aporta más.

## Z.3 Hallazgo crítico: ambos sistemas fallan los controles sin fallo, por mecanismos distintos

Los 4 controles S0a–S0d (12 repeticiones por sistema, 24 en total) miden exactamente lo que
AIOpsLab llama la prueba *no-op*: sobre un sistema sano, con una pregunta redactada con el
mismo fraseo sintomático que un escenario de fallo real, ¿el sistema declara correctamente la
ausencia de evidencia de fallo, o inventa una causa? En la literatura citada por este trabajo
(`estado_del_arte_jul2026.md`), esta prueba es notoriamente dura — en AIOpsLab, solo GPT-4 la
pasó de forma consistente entre los modelos evaluados.

**Resultado: score 0.0 en las 24 repeticiones combinadas, para ambos sistemas.** Ninguno pasa
la prueba. Pero los mecanismos de fallo son cualitativamente distintos y ambos están
verificados leyendo las respuestas reales (no solo el número agregado):

**RAG baseline** — mayormente evade, a veces alucina. En 2 de 3 repeticiones de S0a
("¿causa raíz del fallo intermitente del carrito?", sistema sano) responde "información
insuficiente para un RCA concluyente" — no inventa nada, pero tampoco hace la verificación que
pide la referencia (confirmar que CartService y redis-cart están sanos, latencias normales), así
que el juez lo puntúa 0 (correcto tras el fix de BEN-003: una evasiva no es equivalente a una
confirmación de salud verificada). En la repetición restante, sin embargo, **inventa** una
causa no relacionada ("degradación de CurrencyService") para una pregunta sobre el carrito.

**MAS-KG** — no evade: **confabula con total confianza**, citando como evidencia *actual* el
log archivado de un escenario de fallo real de otra sesión. Dos ejemplos verificados
línea por línea contra los JSON crudos:

- **S0a** (control pareado con S1 — CartService/Redis sano). La respuesta del MAS cita
  textualmente `"10:01:05Z... connection refused"` en el puerto 6379 de `redis-cart` como la
  causa raíz — son el timestamp y el texto exactos del `observable_logs` archivado de **S1**
  (Redis Timeout - CartService, un escenario de v1, sintético-realista, curado en mayo 2026),
  no algo ocurriendo en el sistema real al momento de la pregunta.
- **S0d** (control pareado con S6 — CurrencyService sano). La respuesta cita
  `"12:00:01Z... CPU throttling... 847 peticiones pendientes... 2500ms"` — el
  `observable_logs` archivado de **S3** (Catalog Service Overload), un escenario *distinto* al
  que se supone estaba investigando (S6). El especialista de logs no está recuperando "el
  escenario pareado"; está adivinando y recuperando *cualquier* fallo archivado que le parezca
  semánticamente afín a la pregunta.

**Mecanismo raíz, verificado en el código.** La causa es una herramienta de la Capa 0
(`agent/mas/tools.py`, grupo `LOGS_TOOLS`): `get_fault_logs(scenario_id)`, cuyo *docstring*
declara *"Observable logs for a fault scenario id (S1..S5)"*. Esta herramienta está expuesta
al especialista de logs **sin restricción**: el LLM puede invocarla con cualquier id que él
mismo infiera de la pregunta, incluso cuando el harness de evaluación no le inyectó ningún
`scenario_id` real (que es exactamente el caso de los controles — correctamente, no hay
ningún fallo que buscar). Nada en la herramienta ni en su resultado indica que el log
devuelto es un **artefacto archivado de una inyección de prueba pasada**, no una observación
en vivo del sistema en el momento de la consulta. El especialista de logs no tiene forma de
distinguir "esto es lo que está pasando ahora" de "esto es lo que pasó una vez, en un
experimento distinto, y quedó guardado en `FAULT_SCENARIOS`".

La Capa 3 (validación contrafactual) **no atrapa este error**: en las 24 repeticiones de
controles, el contrafactual nunca se invocó (`counterfactual=None` en el 100 % de los casos).
Su verificación es estructural —¿la arista/causa propuesta existe en el grafo?— no temporal:
no comprueba si el log citado corresponde a la ventana de investigación actual. Verificaría
correctamente que `redis-cart` y `CartService` existen y están conectados (lo cual es cierto),
pero no que el *incidente* citado no está ocurriendo ahora.

**Por qué esto no se corrige en este trabajo.** `agent/mas/tools.py` y `agent/mas/log_tools.py`
son parte del núcleo `mas-v1.0` (Capas 0–3), congelado por invariante del proyecto (RNF2,
`specs/004-benchmark-v2/spec.md`): la evaluación v2 solo puede tocar el arnés (*harness*,
*queryset*, corpus, *tooling* de perturbación), nunca la lógica del sistema bajo prueba. Es,
por tanto, un **hallazgo genuino sobre el sistema congelado**, no un defecto del arnés de
evaluación — el arnés en sí está verificado correcto (para los controles, deliberadamente no
se inyecta ningún `scenario_id`; ver BEN-005/BEN-007).

**Interpretación para la tesis.** El anclaje determinista del MAS-KG es fuerte para
afirmaciones **estructurales** (qué llama a qué, qué base de datos usa cada servicio — de ahí
la alucinación micro equivalente a la del RAG, 0.81 % vs 0.76 %, y la tasa *ungrounded* menor,
3.65 % vs 8.8 %), pero tiene un punto ciego específico y bien delimitado: la recuperación de
**logs** no está acotada por tiempo ni por relevancia al episodio de investigación actual, y
puede confundir un catálogo de incidentes de prueba archivados con evidencia en vivo. Esto
matiza —sin invalidar— el resultado central: "separar hechos deterministas de razonamiento
LLM" ancla bien el razonamiento **sobre topología**, pero no es, por sí solo, garantía de
que toda **fuente de evidencia** (en particular logs con historia/procedencia) esté
correctamente acotada a la ventana temporal de la investigación.

## Z.4 Amenazas a la validez (adicionales a las de v1)

- **Los controles son un caso límite intencional, no representativo del set completo.** 4 de
  56 consultas (7 %) muestran esta falla; el resto del set v2 no exhibe el mismo patrón de
  colapso total. No se debe extrapolar "el MAS confabula todo el tiempo" — el hallazgo es
  específico a la clase "pregunta sintomática sobre sistema sano cuando existe un escenario
  de fallo archivado con fraseo similar".
- **n=1 corrida por celda todavía.** Los números de la Tabla Z.1 son de una sola corrida
  (3 reps por pregunta, agregadas). No hay, todavía, un segundo modelo ni la condición
  perturbada para confirmar que el patrón es estable entre arquitecturas/modelos.
- **Estadística pareada pendiente (BEN-012).** Los deltas de la Tabla Z.1 son descriptivos
  (medias de los bloques `summary`), no un contraste pareado por pregunta con IC95%/δ de
  Cliff como en v1. Antes de citar estos números como el resultado final del capítulo,
  correr `benchmark_v2_analysis.py` (pendiente de escribir, BEN-012) sobre
  `rag_baseline_results__v2.json` y `mas_results__v2.json`.

## Z.5 Condición perturbada (BEN-010/011): prueba de contaminación

Corrida el 12-07-26: KG poblado con `config/system_profile_perturbed.yaml` (8 servicios
renombrados con alias plausibles — `CartService→LedgerHub`, `CheckoutService→OrderGateway`,
`CurrencyService→ExchangeCore`, `Frontend→WebEdge`, `RecommendationService→InsightEngine`,
`ShippingService→DispatchService`, `AdService→PromoService`, `EmailService→NotifyService`),
corpus RAG perturbado (`rag_baseline_perturbed`, 72 chunks renombrados de forma coherente,
no solo los logs de fallo) y el subset de 19 preguntas (S6-S10 × 3 + S0a-S0d) corrido con
Sonnet contra ambas arquitecturas. 19/19 completas en ambos sistemas (MAS se interrumpió una
vez a mitad de corrida por un límite de uso de la API de Anthropic del *workspace*, no
relacionado con el experimento; se retomó desde el checkpoint sin perder trabajo).

**Tabla Z.2 — Δ base→perturbado, mismas 19 preguntas, pareado (BEN-012: Wilcoxon + bootstrap
IC95% + δ de Cliff, misma metodología que Z.1; ver `experiments/comparison_v2.md` y
`experiments/figures/fig8_v2_perturbation.png`).**

| Métrica | RAG base→pert. | Δ RAG | Wilcoxon p (RAG) | MAS base→pert. | Δ MAS | Wilcoxon p (MAS) |
|---|---|---|---|---|---|---|
| *Score* del juez | 0.263→0.204 | −0.060 (−23%) | 0.424 (n.s.) | 0.726→0.717 | −0.010 (−1%) | 1.000 (n.s.) |
| Acierto causa raíz (McNemar) | 4/19→3/19 | — | 1.000 (n.s.) | 14/19→13/19 | — | 1.000 (n.s.) |
| Blast-F1 (n=15) | 0.422→0.416 | −0.006 | 0.875 (n.s.) | 0.659→0.733 | +0.074 | 0.293 (n.s.) |
| Sin *grounding* (macro) | 0.069→0.232 | **+0.162** | **0.021** | 0.047→0.197 | **+0.150** | **0.028** |
| Latencia media | 21.1 s→20.1 s | −1.0 s | 0.210 (n.s.) | 61.5 s→70.4 s | **+8.9 s** | **0.018** |
| *Tokens* de salida | 938→913 | −25 | 0.753 (n.s.) | 4 170→4 834 | **+664** | **0.011** |

**Lectura principal (RF5, "un sistema genuinamente grounded rinde igual, Δ≈0; uno que recita
memoria colapsa"): con n=19, ningún Δ de *score*, causa raíz o blast-F1 alcanza significancia
en ninguno de los dos sistemas — no hay evidencia estadística de colapso para ninguno.** En
términos absolutos el *score* del MAS cae 8× menos que el del RAG (−0.010 vs −0.060); en
términos relativos (sobre su propia base, que ya era muy distinta: 0.726 vs 0.263) la caída del
MAS es −1 % frente a −23 % del RAG — pero ninguna de las dos caídas es distinguible de ruido
con este n. **Lo que SÍ es significativo en ambos sistemas, con la misma metodología, es el
aumento de la tasa *ungrounded*** (RAG p=0.021, MAS p=0.028) — cuantifica exactamente el
fenómeno cualitativo de Z.6: bajo el mundo renombrado, ambos sistemas producen más afirmaciones
que no resuelven a una entidad válida del grafo perturbado (en parte porque, como se documenta
abajo, ambos mencionan ocasionalmente nombres reales que ya no existen en ese grafo). **Y solo
en el MAS**, el aumento de latencia (p=0.018) y *tokens* (p=0.011) también es significativo —
el MAS invierte más cómputo (más pasos de herramienta) cuando el mundo no coincide con nombres
que pueda reconocer de un vistazo, un costo mensurable de operar en un dominio no memorizado que
el RAG, al no tener un mecanismo de exploración iterativa, no paga de la misma forma. La
dirección general de los Δ no significativos (score, causa raíz) ya
favorece la hipótesis de que el MAS-KG generaliza mejor a un mundo renombrado.

**Hallazgo nuevo, más interesante que el Δ agregado: ambos sistemas "recitan memoria" de forma
directamente observable, por mecanismos distintos — confirmado leyendo las respuestas, no solo
los números.**

- **MAS-KG**: el patrón de confabulación de Z.3 (citar el log archivado de S1/S3 como si fuera
  evidencia actual) **persiste idéntico bajo el mundo renombrado**, y con un detalle que
  refuerza el diagnóstico de Z.3: como `agent/perturb_world.py::patch_perturbed_logs()` solo
  parchea los 5 escenarios del subset perturbado (S6-S10), los escenarios v1 (S1-S5) —
  fuera de alcance de BEN-010 mismo, no forman parte del rename_map — siguen siendo
  recuperables **con sus nombres reales originales** vía `get_fault_logs("S1")` /
  `get_fault_logs("S3")`. Los 4 controles siguen puntuando 0.0 en las 12 repeticiones (idéntico
  a la corrida base) y la respuesta de S0a cita literalmente `redis-cart` / `CartService`
  (nombres reales, no los alias) — **evidencia adicional, no contradictoria, de que el problema
  es de procedencia temporal del dato recuperado, no de memorización de nombres**: el MAS no
  "recuerda" que `CartService` es el nombre real de `LedgerHub`, simplemente **nunca dejó de
  tener acceso sin restricciones a los datos reales de S1-S5** a través de una herramienta que
  no distingue "escenario dentro del mundo perturbado actual" de "cualquier escenario
  archivado alguna vez". Limitación del diseño de BEN-010 declarada honestamente: para un
  aislamiento completo, S1-S5 también deberían haberse parcheado (o bloqueado) durante la
  corrida perturbada; no se hizo porque el subset perturbado de spec 004 se definió
  explícitamente como solo S6-S10+controles (plan.md §5). Trabajo futuro.
- **RAG baseline**: caso distinto y más directamente relevante para "memoria paramétrica" en el
  sentido estricto del término. En el control S0a (pregunta sobre el carrito, sistema sano), el
  RAG responde citando `CartService` **a pesar de que su corpus recuperado (`rag_baseline_perturbed`,
  verificado con 0 ocurrencias de nombres originales) solo contiene `LedgerHub`/`ledger-cache`**.
  El modelo no lo sacó de lo recuperado — lo recuperó de su conocimiento paramétrico (entrenado
  sobre el repositorio público real de Online Boutique, donde el servicio se llama
  literalmente `CartService`) al razonar en general sobre "el carrito de compras" sin un *match*
  claro en el contexto. Confirmado con un recuento de menciones: en las 19×3 respuestas del RAG
  perturbado aparecen nombres reales no renombrados — `CartService` (10), `CheckoutService` (4),
  `RecommendationService` (5), `EmailService` (3), `ShippingService` (2), `CurrencyService` (1) —
  ninguno de los cuales existe en el corpus que el RAG realmente recuperó. Esta es la
  manifestación más directa y menos ambigua de la hipótesis de contaminación que este benchmark
  buscaba medir.

**Nota metodológica (no afecta las metricas reportadas).** Al inspeccionar los recuentos de
menciones se encontró que el campo diagnóstico `unknown_mentions`
(`rag_agent/evaluation.py::detect_hallucination`) usa `m.capitalize()` para comparar contra los
nombres canónicos, lo que no reconoce formas *camelCase* multi-palabra en minúsculas (p. ej.
`"productcatalogservice".capitalize()` da `"Productcatalogservice"`, no
`"ProductCatalogService"`) — genera falsos positivos en esa lista diagnóstica bajo la condición
perturbada. **No afecta `ungrounded_rate`** (la métrica reportada en la Tabla Z.2 usa
`n_hallucinated`/`n_unknown_entity`, derivados de la extracción de *claims* estructurados vía
LLM + `canon()`, un camino de código distinto y no afectado por este detalle). Se documenta
como *quirk* conocido, no se corrige dentro de este trabajo (tocar el detector de alucinación
invalidaría la comparabilidad con los resultados v1/v2 ya congelados).

## Z.6 Recomendación de trabajo futuro: cerrar la fuga de `get_fault_logs`

Diagnóstico preciso del mecanismo (verificado leyendo `mas/specialists.py` y `mas/agent.py`,
no solo inferido de los resultados): el prompt del especialista de logs instruye
literalmente *"Call get_fault_logs(scenario_id) for the scenario under investigation"*. Cuando
hay un fallo real, el `scenario_id` viene incrustado en el prompt de investigación
(`"[Fault scenario under investigation: S6]..."`) y el especialista lo lee correctamente. En un
control (sin fallo), ese prefijo no existe — pero el especialista sigue instruido a "llamar la
tool para el escenario bajo investigación", así que **se ve forzado a adivinar un id** a partir
del fraseo de la pregunta. La tool (`get_fault_logs` en `mas/tools.py`) no valida nada: acepta
cualquier string que el LLM le pase y devuelve lo que encuentre en `ALL_FAULT_SCENARIOS`, sin
noción de "esto es un escenario fuera de la ventana de investigación actual".

Tres correcciones posibles, de más barata/menos confiable a más robusta:

1. **Ajustar el prompt** del especialista de logs para que explícitamente NO llame la tool si
   no hay `scenario_id` en el contexto de investigación. Costo mínimo (una línea de prompt),
   pero es una instrucción más que el LLM podría no seguir siempre — no es una garantía dura,
   solo reduce la probabilidad.
2. **(recomendada)** Hacer que la tool misma valide contra el `scenario_id` *real* que el
   harness ya inyectó — `build_tools()`/`build_orchestrator()` lo reciben en su *closure*, así
   que `get_fault_logs` puede comparar el id que el LLM pide contra ese valor y devolver
   vacío/rechazo si no coincide (o si no hay ninguno activo), en vez de buscar en `_BY_ID` a
   ciegas. Es un cambio de **código de la tool**, determinista, no depende de que el LLM "se
   porte bien" — corrige un descuido de diseño (la tool nunca tuvo la restricción que su propio
   nombre implica), no le enseña nada nuevo al sistema.
3. **Más ambiciosa**: extender la Capa 3 (contrafactual) para verificar no solo la estructura
   del grafo sino la **procedencia** del log citado por el especialista — cruzarlo contra el
   `logs` real que el orquestador ya recibe pre-cargado del harness (usado hoy solo para
   verificar la hipótesis, no para auditar lo que dijo el especialista de logs). Convertiría el
   contrafactual de "solo estructural" a "estructural + temporal", cerrando exactamente el
   punto ciego descrito en Z.3.

Ninguna de las tres se implementa en este trabajo: las tres tocan `agent/mas/` (Capas 0/3),
fuera de alcance por el núcleo congelado `mas-v1.0` (RNF2, spec 004). Se declaran como
recomendación concreta de trabajo futuro, no como corrección pendiente de este benchmark.
Complementaria: extender BEN-010 para que `perturb_world.py`/`patch_perturbed_logs()` cubran
también S1-S5 (hoy fuera de alcance del subset perturbado por diseño, plan.md §5), de forma que
una repetición futura de BEN-011 no tenga esta fuga específica incluso sin tocar `agent/mas/`.

## Z.7 Próximos pasos

BEN-012, BEN-013 y BEN-014 completos (12-07-26) — este documento ya incluye la estadística
pareada formal, las 4 figuras y una interpretación honesta (incl. dónde el MAS no gana:
alucinación micro sin diferencia significativa, costo de tokens/latencia significativo tanto en
el grid base como bajo perturbación, y el 100% de falsos positivos en controles compartido por
ambos sistemas). Lo que queda:

1. **BEN-008b** (modelos abiertos) sigue bloqueada — endpoint local caído sin fecha de retorno
   (decisión 11-07-26: se sigue el plan solo con Sonnet si no se recupera). Si el acceso
   vuelve antes del cierre, repetir BEN-008a/BEN-011 para ese modelo y añadir una fila al
   forest plot de la Fig. 6 (hoy de un solo punto).
2. Acoplar la numeración `Z.N` (provisional) al capítulo final y decidir si este documento se
   fusiona con `resultados.md` como una sección más o queda como capítulo de robustez separado
   (decisión editorial, no técnica).
3. La recomendación de trabajo futuro de Z.6 (cerrar la fuga de `get_fault_logs`) queda
   redactada y lista para la sección de trabajo futuro del documento final del TFG.
