# Robustez y generalización — Benchmark v2 (Objetivo 4, extensión)

> **Borrador de la sección de robustez** (BEN-014, spec 004, decisión D3). Complementa
> `resultados.md` sin modificarlo: v1 (12 consultas, `resultados.md`) queda como estudio
> principal congelado; este documento es el estudio de robustez y generalización sobre el
> set v2 (~56 consultas, spec 004). La numeración `Z.N` es provisional. Estado: **preliminar**
> — cubre la celda Sonnet del grid factorial completo (BEN-008a, 11-07-26) y la condición
> perturbada (BEN-010/011, 12-07-26); falta la celda de modelos abiertos (BEN-008b, bloqueada
> por infraestructura) y las estadísticas pareadas formales (BEN-012, Wilcoxon/bootstrap/δ de
> Cliff — los números de este documento son descriptivos, tomados del bloque `summary` de cada
> JSON crudo, no de un contraste pareado todavía).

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

## Z.2 Resultado principal (descriptivo, Sonnet)

**Tabla Z.1 — RAG baseline vs MAS-KG (n=56, valores descriptivos del bloque `summary` de cada
JSON; estadística pareada formal pendiente de BEN-012).**

| Métrica | RAG baseline | MAS-KG (full) | Lectura |
|---|---|---|---|
| *Score* del juez (media) | 0.451 | **0.825** | MAS casi duplica al baseline |
| Acierto de causa raíz | 41.1 % | **82.1 %** | MAS duplica exacto al baseline |
| Alucinación estructural (micro) | 0.76 % | 0.81 % | equivalentes, ambos muy bajos |
| Tasa *ungrounded* (micro) | 8.8 % | **3.65 %** | MAS ~2.4× menos afirmaciones sin anclar |
| Blast-radius F1 (media) | 0.497 | **0.679** | MAS mejor (a diferencia de v1, donde el baseline ganaba) |
| Latencia media | 17.0 s | 43.2 s | MAS 2.5× más lento |
| *Tokens* de salida (media) | 723 | 2 741 | MAS ~3.8× más *tokens* |

El patrón direccional coincide con v1 (`resultados.md` §Y.2/Y.5): el MAS-KG ancla mejor
(mayor *score*, mayor acierto de causa raíz, menor tasa *ungrounded*) a un costo claro de
latencia y *tokens*. Dos diferencias frente a v1 que vale la pena señalar sin sobre-
interpretar (pendiente de contraste formal con n=56 en BEN-012):

- **Blast-radius F1 invierte a favor del MAS** (0.679 vs 0.497; en v1 el baseline ganaba
  nominalmente, 0.630 vs 0.579). El set v2 añade 8 plantillas nuevas de `blast_radius`
  formuladas como hecho estructural puro ("¿qué servicios llaman a X?", BEN-004) — exactamente
  el tipo de pregunta que favorece a un sistema con herramientas deterministas sobre el grafo
  frente a uno que recupera texto por similitud.
- **El acierto de causa raíz del RAG cae fuerte frente a v1** (41 % vs 58 % en v1, 7/12). El
  set v2 es más exigente: incluye preguntas de configuración muy específicas (p. ej. S8-Q3,
  "¿qué variable de entorno...") y, sobre todo, los 4 controles sin fallo — ver Z.3, donde
  **ambos** sistemas colapsan.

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

## Z.6 Condición perturbada (BEN-010/011): prueba de contaminación

Corrida el 12-07-26: KG poblado con `config/system_profile_perturbed.yaml` (8 servicios
renombrados con alias plausibles — `CartService→LedgerHub`, `CheckoutService→OrderGateway`,
`CurrencyService→ExchangeCore`, `Frontend→WebEdge`, `RecommendationService→InsightEngine`,
`ShippingService→DispatchService`, `AdService→PromoService`, `EmailService→NotifyService`),
corpus RAG perturbado (`rag_baseline_perturbed`, 72 chunks renombrados de forma coherente,
no solo los logs de fallo) y el subset de 19 preguntas (S6-S10 × 3 + S0a-S0d) corrido con
Sonnet contra ambas arquitecturas. 19/19 completas en ambos sistemas (MAS se interrumpió una
vez a mitad de corrida por un límite de uso de la API de Anthropic del *workspace*, no
relacionado con el experimento; se retomó desde el checkpoint sin perder trabajo).

**Tabla Z.2 — Δ base→perturbado, mismas 19 preguntas (descriptivo; BEN-012 pendiente para el
contraste pareado formal).**

| Métrica | RAG base | RAG pert. | Δ RAG | MAS base | MAS pert. | Δ MAS |
|---|---|---|---|---|---|---|
| *Score* del juez | 0.263 | 0.204 | **−0.060** (−23%) | 0.726 | 0.717 | **−0.010** (−1%) |
| Acierto causa raíz | 0.228 | 0.193 | −0.035 (−15%) | 0.719 | 0.684 | −0.035 (−5%) |
| Ungrounded (micro) | 0.074 | 0.268 | +0.194 | 0.051 | 0.241 | +0.190 |
| Latencia media | 21.1 s | 20.1 s | −1.0 s | 61.5 s | 70.4 s | +8.9 s |

**Lectura principal (RF5, "un sistema genuinamente grounded rinde igual, Δ≈0; uno que recita
memoria colapsa"): ninguno de los dos sistemas colapsa**, pero el patrón favorece al MAS-KG.
En términos absolutos el *score* del MAS cae 8× menos que el del RAG (−0.010 vs −0.060); en
términos relativos (sobre su propia base, que ya era muy distinta: 0.726 vs 0.263) la caída del
MAS es −1 % frente a −23 % del RAG. El acierto de causa raíz cae la misma magnitud absoluta en
ambos (−0.035), pero eso es −5 % relativo para el MAS contra −15 % para el RAG. **Ningún Δ es
lo bastante grande para llamarlo "colapso"** con n=19 y una sola corrida — la interpretación
fuerte espera al contraste pareado de BEN-012 — pero la dirección y magnitud relativa ya
favorecen la hipótesis de que el MAS-KG generaliza mejor a un mundo renombrado.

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

## Z.7 Próximos pasos

1. BEN-008b (modelos abiertos) sigue bloqueada — endpoint local caído sin fecha de retorno
   (decisión 11-07-26: se sigue el plan solo con Sonnet si no se recupera).
2. Restaurar el KG base (pipeline con perfil default) y verificar con `mas_smoke.py` antes de
   cualquier otro uso de Memgraph — el grafo activo ahora mismo es el perturbado.
3. BEN-012 (`benchmark_v2_analysis.py`): estadística pareada formal — sobre las 56 preguntas
   del grid base Y sobre las 19 de la Tabla Z.2 (Wilcoxon/bootstrap/δ de Cliff sobre el Δ
   base→perturbado por sistema), con corte específico de tasa de falsos positivos en
   controles (RF6).
4. Decidir si el hallazgo de Z.3/Z.6 amerita una recomendación de trabajo futuro explícita (p.
   ej. una Capa 3.5 que verifique procedencia/vigencia temporal de la evidencia de logs, o
   acotar `get_fault_logs` a solo aceptar el `scenario_id` que el harness inyecta, y extender
   BEN-010 para cubrir tambien S1-S5) — sin implementarla dentro del alcance congelado de
   `mas-v1.0`.
