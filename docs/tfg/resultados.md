# Resultados — Evaluación comparativa MAS-KG vs RAG (Objetivo 4)

> **Borrador del capítulo de Resultados del TFG** (EVAL-030). Toda la evidencia procede de
> corridas congeladas sobre Online Boutique (Memgraph + Claude Sonnet 4.6, T=0; juez
> DeepSeek-chat). Las tablas y figuras se regeneran de forma offline desde los JSON crudos
> (`experiments/*results*.json`) con `agent/mas_vs_baseline.py` y
> `experiments/mas_vs_baseline_figures.py` — **sin re-llamar a la API** (RNF2). La
> numeración `Y.N` es provisional y se acoplará al capítulo final.

## Y.1 Diseño experimental

Se comparan dos sistemas sobre el **mismo banco de pruebas** y bajo **fairness estricto**
(constitución §3): el mismo LLM de razonamiento (Sonnet 4.6, temperatura 0), los mismos
artefactos congelados (snapshot del KG en Memgraph y corpus ChromaDB del baseline), las
mismas **12 consultas**, el mismo juez automático (DeepSeek-chat) y la misma agregación de
*tokens*. El sistema propuesto (**MAS-KG**, `mas-v1.0`) y la línea base (**RAG**) están
ambos congelados; la evaluación no toca su lógica.

Las 12 consultas se reparten en dos familias:

- **Q1–Q7 — *benchmarks* estructurales:** preguntas atómicas sobre la topología —radio de
  impacto (`blast_radius`), cadena de llamadas (`call_chain`), trazabilidad cruzada entre
  bases de datos (`cross_db_traceability`), dominio de fallo (`failure_domain`), profundidad
  de dependencias (`dependency_depth`), criticidad por *fan-in* (`criticality_fanin`) y
  servicios sin estado (`stateless_services`).
- **S1–S5 — escenarios de fallo (RCA):** diagnóstico de causa raíz sobre incidentes
  inyectados — S1 *timeout* de Redis (CartService), S2 *CrashLoop* de PostgreSQL
  (CheckoutService), S3 sobrecarga del catálogo, **S4 PaymentService no disponible** (el caso
  insignia de *entity-blindness*) y S5 AdService caído (nodo hoja).

Cada consulta se ejecuta en **3 repeticiones** para medir la inestabilidad residual a T=0.
Las métricas continuas (alucinación estructural, blast-radius F1, *score* del juez y
latencia) se contrastan con **Wilcoxon signed-rank pareado**, **IC95 % por *bootstrap***
(10 000 remuestreos, semilla fija) sobre la diferencia media y **δ de Cliff** como tamaño de
efecto; el acierto de causa raíz (binario, por mayoría de repeticiones) se contrasta con
**McNemar exacto**. El consumo de *tokens* se reporta de forma descriptiva.

## Y.2 Resultado principal: MAS-KG vs RAG

La Tabla Y.1 es la tabla maestra emparejada por consulta.

**Tabla Y.1 — MAS-KG (full) vs RAG baseline (n=12; blast-F1 sobre el subconjunto aplicable n=7).**

| Métrica | RAG baseline | MAS-KG | Δ (MAS−base) | IC95 % Δ | Wilcoxon p | δ de Cliff | Dirección |
|---|---|---|---|---|---|---|---|
| Alucinación estructural (macro) | 0.075 | **0.0069** | −0.0681 | [−0.186, 0.008] | 0.375 | −0.17 | ↓ mejor |
| *Score* del juez | 0.611 | **0.786** | +0.175 | [−0.047, 0.422] | 0.250 | +0.29 | ↑ mejor |
| Blast-radius F1 | **0.630** | 0.579 | −0.050 | [−0.190, 0.094] | 0.625 | −0.06 | ↑ mejor |
| Latencia (ms) | **16 124** | 42 881 | +26 758 | [17 761, 36 603] | **0.0005** | +0.88 | ↓ mejor |
| Acierto causa raíz | 7/12 | **10/12** | — | — | 0.25 (McNemar) | — | ↑ mejor |
| *Tokens* totales / consulta | **1 583** | 15 732 | — | (ratio 9.94×) | — | — | ↓ mejor |

![Métricas de calidad, MAS-KG vs RAG baseline](../../experiments/figures/fig1_headline_quality.png)

**Figura Y.1 —** Las cuatro métricas de calidad. El MAS-KG mejora en tres (alucinación,
*score*, acierto de causa raíz) y cede ligeramente en blast-radius F1.

La lectura honesta es la siguiente. El MAS-KG mueve **todas las métricas de calidad en la
dirección esperada salvo una** (blast-F1), con efectos de tamaño pequeño-a-medio en
alucinación (δ=−0.17) y *score* (δ=+0.29), y **+3 escenarios de causa raíz sin ninguna
regresión** (7→10, los 3 discordantes a favor del MAS). Sin embargo, **con n=12 ninguna de
esas mejoras de calidad alcanza significancia estadística** (Wilcoxon p ≥ 0.25; McNemar
p=0.25). Lo **único significativo** es el **costo**: el MAS es 2.7× más lento (p=0.0005,
δ=0.88) y consume ~9.9× más *tokens*. Es decir: la evidencia es **direccionalmente
consistente y operativamente relevante, pero no concluyente en significancia** al tamaño de
muestra actual — un matiz que se reporta explícitamente (RNF3) y que el aumento de n en
trabajo futuro debería resolver.

## Y.3 Alucinación estructural (métrica estrella)

La caracterización y reducción de la **alucinación estructural** —afirmar relaciones entre
servicios que no existen en la topología— es el diferenciador central del trabajo. A nivel
**micro** (proporción de afirmaciones estructurales infundadas sobre el total emitido), el
baseline alucina en **4.57 %** de sus aserciones frente a **0.57 %** del MAS-KG: una
reducción de ~8×. A nivel **macro** (promedio por consulta), 0.075 → 0.0069.

![Alucinación estructural por consulta](../../experiments/figures/fig3_hallucination_per_question.png)

**Figura Y.2 —** El baseline concentra su alucinación en Q1, Q3 y, sobre todo, **Q7**
(`stateless_services`, tasa 0.67): inventa estado o dependencias en servicios que no las
tienen. El MAS-KG queda en cero en 11 de 12 consultas; su único residuo (S1) es menor. El
anclaje determinista —toda afirmación estructural debe provenir de una herramienta sobre el
KG— explica el resultado: el LLM no puede inventar aristas porque no es él quien las produce.

## Y.4 Acierto de causa raíz y radio de impacto

La Figura Y.3 es la **matriz de aciertos** por consulta (Q1–Q7, S1–S5) y por sistema,
incluidas las tres ablations. Cada celda es la fracción de repeticiones que acertaron la
causa raíz (verde = acierto, rojo = fallo).

![Matriz de acierto de causa raíz](../../experiments/figures/fig4_rootcause_matrix.png)

**Figura Y.3 —** Matriz de acierto de causa raíz (fracción de 3 reps, T=0).

Tres lecturas:

1. **Escenarios de fallo (S1–S5): el MAS-KG los resuelve los cinco**, de forma estable en
   las 3 repeticiones. El caso insignia es **S4** (PaymentService): el baseline culpa a
   `redis-cart` en 2 de 3 repeticiones (*entity-blindness*), mientras que el MAS-KG cita la
   cadena correcta `Frontend→CheckoutService→PaymentService` en las tres. Aquí está la mayor
   parte de la ganancia de +3 en causa raíz.
2. **Una regresión honesta en los *benchmarks*:** el MAS-KG **full falla Q2 (`call_chain`) y
   Q3 (`cross_db_traceability`)** que el baseline acierta parcial/totalmente y que —como se
   verá en §Y.6— las variantes *single-agent* y *no-counterfactual* sí resuelven. Es decir,
   en este set la orquestación MoE introduce ruido en dos consultas atómicas de cadena/traza.
   Se reporta sin maquillar: es coherente con el análisis de ablations.
3. **Blast-radius F1** (Tabla Y.1) queda nominalmente por debajo del baseline (0.579 vs
   0.630, no significativo). El MAS tiende a un radio de impacto **más conservador** (mayor
   precisión, menor *recall*) frente al baseline, que sobre-enumera servicios. La regresión
   en Q2/Q3 contribuye a este número.

## Y.5 El costo del razonamiento topológico

El precio del anclaje determinista y la orquestación es **el único Δ estadísticamente
significativo** del estudio.

![Latencia y tokens](../../experiments/figures/fig2_cost_latency_tokens.png)

**Figura Y.4 —** Latencia media (16.1 s → 42.9 s; 2.7×; p=0.0005, δ=0.88) y *tokens* por
consulta (1 583 → 15 732; 9.9×). El MAS recorre el grafo con múltiples llamadas a
herramienta y coordina expertos, lo que multiplica turnos de LLM y contexto. Para un sistema
de RCA offline/asistida esta latencia es aceptable; para uso en línea es la principal
palanca de optimización (y, como muestra la ablation *single-agent*, hay margen claro).

## Y.6 Análisis de ablations

Se aíslan las tres capas removiendo una a la vez del sistema full: `--single-agent` (sin
MoE, sólo el KG-navigator), `--no-counterfactual` (sin la validación contrafactual de la
Capa 3) y `--no-memory` (sin *working memory* de *Findings*). La Tabla Y.2 reporta cada
ablation frente al full (Δ = ablation − full).

**Tabla Y.2 — Ablations vs MAS-KG full (n=12).**

| Variante | Alucinación (macro / micro) | *Score* juez | Causa raíz | *Tokens* (ratio) | Latencia |
|---|---|---|---|---|---|
| **full** (referencia) | 0.0069 / 0.57 % | 0.786 | 10/12 | 15 732 (1.00×) | 42.9 s |
| **− MoE** (*single-agent*) | 0.000 / 0.00 % | **0.856** | **11/12** | **8 640 (0.55×)** | **22.6 s** |
| **− contrafactual** | **0.035 / 3.77 %** | 0.808 | 11/12 | 15 462 (0.98×) | 47.2 s |
| **− memoria** | 0.0056 / 1.06 % | 0.775 | 10/12 | 16 534 (1.05×) | 43.3 s |

![Ablations](../../experiments/figures/fig5_ablations.png)

**Figura Y.5 —** Contribución aislada de cada capa.

Los tres hallazgos:

- **El contrafactual es el guardarraíl de la alucinación.** Removerlo **multiplica la
  alucinación micro ~6×** (0.57 % → 3.77 %) y la macro ~5× (0.0069 → 0.035), manteniendo lo
  demás casi constante. Esto valida empíricamente la hipótesis de diseño central: la
  validación contrafactual determinista (Capa 3) es lo que sostiene el anclaje. **Es el
  componente que más justifica su existencia.**
- **El MoE no paga su costo en este banco de pruebas.** La variante *single-agent* (sólo el
  navegador del KG) **iguala o supera** al full en calidad (*score* 0.856 vs 0.786, causa
  raíz 11/12 vs 10/12, alucinación 0.00 %) a **la mitad del costo** (0.55× *tokens*, 22.6 s
  vs 42.9 s; reducción de latencia significativa, p=0.0005, δ=−0.71). La orquestación de
  expertos añade *tokens* y latencia —y el ruido que cuesta Q2/Q3 (§Y.4)— sin ganancia neta
  de calidad sobre estas 12 consultas. Una interpretación prudente: el beneficio del MoE
  probablemente requiere escenarios **multimodales** más exigentes (combinación simultánea de
  *logs* + persistencia + topología) que este set, predominantemente topológico, no estresa;
  o bien n=12 es insuficiente para revelarlo. En cualquier caso, **es un resultado que se
  reporta tal cual**, no se esconde.
- **La memoria es neutra en evaluación de turno único.** *No-memory* es estadísticamente
  indistinguible del full en todo (causa raíz 10/10, *score* 0.775 vs 0.786). Es lo esperado:
  la *working memory* es un mecanismo **entre turnos** y este protocolo evalúa consultas
  independientes; su valor debería aparecer en investigación conversacional/multi-paso, fuera
  del alcance de Etapa 1.

## Y.7 Discusión y amenazas a la validez

- **Tamaño de muestra.** Con n=12 el estudio tiene poca potencia: las mejoras de calidad son
  consistentes en signo y tamaño de efecto pero no significativas. El contraste de costo, de
  efecto grande (δ≈0.88), sí lo es. Ampliar el banco de consultas es la vía directa para
  convertir la señal direccional en significancia.
- **Inestabilidad residual a T=0.** Aun con temperatura 0 hay variación entre repeticiones
  (p. ej. Q2/Q3 en el full, S4 en el baseline), por lo que toda métrica se promedia sobre 3
  reps y la causa raíz se binariza por mayoría. Es una propiedad del sistema, no un artefacto
  de medición, y se reporta.
- **Juez automático.** El *score* depende de un LLM-juez (DeepSeek) distinto del modelo bajo
  prueba para reducir auto-preferencia; aun así hereda las limitaciones de la evaluación por
  juez. Las métricas estructurales (alucinación, blast-F1, causa raíz) se calculan con
  detectores deterministas contra el *ground truth*, no por el juez.
- **Validez externa.** Online Boutique es un *cluster* monorepo de 11 servicios; las
  conclusiones aplican a RCA sobre topología de servicios en *runtime* (Etapa 1), no a
  razonamiento cross-repo (Etapa 2, futuro).

## Y.8 Nota de reproducibilidad (EVAL-031)

**Se versiona** (datos crudos y entradas deterministas):

- Resultados crudos por sistema: `experiments/rag_baseline_results.json`,
  `experiments/mas_results.json` y los tres `experiments/mas_results_<ablation>.json`
  (cada uno con su bloque `meta`: modelo, *provider*, reps, juez, *timestamp*, *tokens*).
- Snapshot del KG (volumen Memgraph) y corpus ChromaDB del baseline — los artefactos
  congelados sobre los que corrieron ambos sistemas.
- Semilla del *bootstrap* (`RNG=0` en `mas_vs_baseline.py`) → los IC95 % son reproducibles
  bit a bit.
- Los scripts de análisis y figuras (`agent/mas_vs_baseline.py`,
  `experiments/mas_vs_baseline_figures.py`).

**Se regenera** (puro post-procesado, sin API/KG):

- Tablas estadísticas: `experiments/comparison.json` + `comparison_report.md` y
  `comparison_ablations.json` + `comparison_ablations.md`.
- Figuras: `experiments/figures/fig{1..5}_*.png`.

Comando único de regeneración offline:

```bash
uv run python agent/mas_vs_baseline.py               # tabla maestra (MAS vs baseline)
uv run python agent/mas_vs_baseline.py --ablations    # tabla de ablations
uv run python experiments/mas_vs_baseline_figures.py  # las 5 figuras
```

## Y.9 Síntesis

El MAS-KG **reduce la alucinación estructural ~8× y resuelve los 5 escenarios de causa raíz**
(frente a 7/12 del baseline), a un **costo significativo en latencia y *tokens***. El
**análisis de ablations localiza el mérito**: la **validación contrafactual** es lo que mata
la alucinación (removerla la multiplica ~6×), mientras que la **capa MoE no justifica su
costo** en este banco predominantemente topológico y la **memoria es neutra** en evaluación
de turno único. En conjunto, la evidencia respalda la hipótesis —separar *hechos*
deterministas de *razonamiento* LLM ancla el sistema y elimina la alucinación estructural—
y, con igual honestidad, acota dónde el andamiaje multi-agente todavía debe ganarse su costo.

