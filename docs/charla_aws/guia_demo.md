# Guia de la demo — "Agentes que no alucinan tu infraestructura"

AWS Student Community Day Cochabamba, 10-10-2026. Spec: `specs/006-aws-talk/`.

Todas las cifras de esta guia salen de los JSON del repo. No usar las cifras del
paper enviado a KGSWC (no coinciden con los resultados congelados).

---

## 0. Antes de la charla (30 min antes)

Todo se corre desde la raiz del repo (`r3-l1nd4-mas/`).

**Terminal 1 — Memgraph (grafo v1, puerto 7687):**

```
cd infrastructure/memgraph
docker compose up -d
cd ../..
```

Verificar que el grafo esta intacto (debe decir 73 y 85):

```
uv run python -c "import sys; sys.path.insert(0,'agent'); from mas.kg_tools import KGTools; k=KGTools(); print(k.kg.run('MATCH (n) RETURN count(n) AS n')[0], k.kg.run('MATCH ()-[r]->() RETURN count(r) AS e')[0]); k.close()"
```

**Terminal 2 — UI de la demo (dejarla corriendo):**

```
uv run streamlit run agent/demo_ui.py
```

Abrir http://localhost:8501 en el navegador y elegir **Modo para escenarios: Grabado**.

**Terminal 3 — la que se proyecta.** Fuente grande (zoom de la terminal a 150-175%).
Ensayo rapido para calentar la conexion (opcional, ~50 s):

```
uv run python agent/talk_layer3_demo.py
```

**Checklist:**

- [ ] `.env` con `ANTHROPIC_API_KEY` (la demo en vivo usa Sonnet 4.6 por la API de Anthropic).
- [ ] `config/llm.yaml` con `provider: anthropic`.
- [ ] Memgraph responde 73 / 85.
- [ ] UI abierta en modo **Grabado**.
- [ ] Video de respaldo abierto en otra ventana, pausado en el segundo 0.
- [ ] HDMI probado; notificaciones del sistema silenciadas.

---

## 1. El gancho (slide de apertura, 3 min)

Va **al principio**, antes del marco teorico. Abre una pregunta que la demo cierra al final.

### Contenido de la slide

> **Titulo:** Le preguntamos a un agente de IA por que fallaba nuestra tienda
>
> **La pregunta que le hicimos:**
> "El endpoint /cart/checkout falla, pero /cart funciona. ¿Cual es la ruta completa
> desde Frontend hasta el servicio que realmente fallo?"
>
> **Lo que respondio (textual):**
> "El fallo esta en **redis-cart** (pod caido en el puerto 6379). El hecho de que
> /cart **tambien falle** (HTTP 500) descarta que el problema este en PaymentService."
>
> **Lo que realmente paso:** /cart funcionaba. El servicio caido era **PaymentService**.
>
> *Fuente: agente RAG sobre Claude Sonnet 4.6, escenario S4 del piloto, 2 de 3 intentos.*

### Guion

1. Leer la pregunta en voz alta. Remarcar: "les dijimos que **/cart funciona**".
2. Mostrar la respuesta. Pausa. "El agente nos contesto que /cart **tambien** falla.
   No solo se equivoco de servicio: contradijo el dato que le dimos."
3. "Y lo dijo con total seguridad, con diagramas, tablas y una ruta de fallo muy
   convincente. Si fueras el ingeniero de guardia a las 3 de la manana, ¿le creerias?"
4. Explicar por que paso, en una frase: el agente busco fragmentos de documentacion
   **parecidos** a la pregunta. La pregunta decia "cart", asi que trajo todo lo que
   hablaba de "cart", incluidos los logs de **otro incidente** (un timeout de Redis).
   Ninguno de los 5 fragmentos tenia los logs de PaymentService.
5. Cerrar con la idea central de la charla:
   **"Parecido no es lo mismo que conectado."** Un buscador por similitud no sabe que
   servicio llama a cual. A eso le llamamos *dependency blindness*.
6. Transicion: "Hoy les voy a mostrar como construimos un agente que no puede
   inventar esa conexion, y al final vamos a volver a esta misma pregunta."

**Para responder con honestidad si preguntan:** en el benchmark v2 el RAG acerto esta
pregunta 2 de 3 veces. El fallo del gancho viene del piloto (12 consultas). El dato
de los fragmentos recuperados esta en `experiments/rag_baseline_results.json`
(S4, repeticion 2: `k8s_cartservice`, `db_redis_cart`, `fault_log_s1`,
`topology_checkout_flow`, `db_postgres_checkout`).

---

## 2. Demo en vivo (unos 7 min)

Va despues de la arquitectura y la configuracion del experimento.

### Paso 1 — La misma pregunta, ahora con el MAS-KG (en vivo, unos 50 s)

```
uv run python agent/mas_demo_cli.py --scenario S4 --question "El endpoint /cart/checkout falla pero /cart funciona. ¿Cuál es la ruta completa desde Frontend hasta el servicio fallido real?"
```

**Que decir mientras corre (tarda unos 50 s, llenar ese tiempo):**

- "Es exactamente la pregunta del inicio. El modelo es el mismo: Claude Sonnet 4.6.
  Lo unico que cambia es la arquitectura."
- "El orquestador no consulta el grafo directamente. Le pregunta a especialistas:
  uno lee los logs del incidente, otro recorre la topologia."

**Que destacar cuando termina (de arriba hacia abajo en la salida):**

1. **`[LOGS]`**: el especialista de logs encuentra el origen, `paymentservice`.
2. **`[TOPOLOGY]` con las lineas `tool=... cypher=MATCH ...`**: "Cada afirmacion
   estructural viene de una consulta Cypher que podemos auditar. El modelo no
   recuerda la topologia: la consulta." Senalar `trace_path` y `blast_radius`.
3. **`[COUNTERFACTUAL] confirmed`**: "Antes de responder, el sistema valido su
   hipotesis contra el grafo y los logs."
4. **La respuesta final**: causa raiz PaymentService (OOMKilled), ruta
   Frontend -> CheckoutService -> PaymentService, y `/cart` sigue funcionando.
5. En la cabecera: latencia (~50 s) y tool-calls (~18). "Es mas lento que el RAG.
   Eso tiene un costo y lo vamos a ver en los resultados."

**Si falla** (red o API caida): pasar al video de respaldo, sin disculparse de mas.
"Por eso siempre se graba un respaldo."

### Paso 2 — La Capa 3 rechaza la respuesta del RAG (instantaneo, sin LLM)

```
uv run python agent/talk_layer3_demo.py
```

**Que decir:**

- "Ahora tomemos la respuesta del agente del inicio, redis-cart, y pasemosla por la
  Capa 3. Esta capa no usa ningun modelo de lenguaje: es pura logica sobre el grafo."
- **`redis-cart -> REJECTED`**: "Si redis-cart se cayera, el grafo predice que solo
  falla redis-cart. Pero los logs muestran caidos a CheckoutService, Frontend y
  PaymentService. Esa hipotesis no explica lo que vemos: rechazada."
- **`CartService -> REJECTED`**: "Tampoco explica la caida de PaymentService."
- **`PaymentService -> CONFIRMED`**: "La caida de PaymentService explica los tres
  fallos observados y no contradice a ningun servicio sano."

**El mensaje clave (decirlo lento):**
"El modelo propone; el grafo decide. Un modelo siempre puede inventar una historia
que suene bien. Lo que no puede hacer es que esa historia pase esta verificacion
si no es consistente con la estructura real del sistema."

- "Y como no hay modelo, el resultado es siempre el mismo: no depende de la
  temperatura, ni del proveedor, ni de la red."
- Cerrar el circulo: "Esta es la respuesta a la pregunta del inicio."

### Paso 3 — RAG vs MAS-KG en un sistema que el modelo nunca vio (UI grabada)

En el navegador (http://localhost:8501), con **Modo: Grabado**:

1. Clic en **"Usar este escenario"** del escenario **D. Robustez — KG perturbado**.
2. Bajar hasta la tabla de metricas.

**Que decir:**

- "Una pregunta justa seria: ¿y si Claude ya conoce Online Boutique de memoria? Es un
  proyecto publico de Google."
- "Para probarlo renombramos los servicios. CurrencyService ahora se llama
  **ExchangeCore**, un nombre que ningun modelo pudo ver en su entrenamiento."
- Senalar la tabla: **RAG 0/3, MAS-KG 3/3** en acierto de causa raiz.
- "El MAS-KG no depende de lo que el modelo recuerda: depende de lo que el grafo dice."
- Senalar la traza de agentes (el orquestador, los especialistas y la verificacion).

**Honestidad (una frase):** "Es un caso. En la prueba completa de 19 consultas, los
dos sistemas perdieron un acierto al renombrar y ambos produjeron mas respuestas sin
sustento. El renombrado tambien nos costo a nosotros."

### Paso 4 — Transicion a resultados

En la barra lateral, clic en **"Ver resultados del benchmark (n=56)"**.

- "Esto fue un caso. Ahora veamos los 56."
- Pasar a la slide de resultados.

---

## 3. Cifras de respaldo para resultados y preguntas

Benchmark v2: 56 consultas x 3 repeticiones, Sonnet 4.6, juez DeepSeek
(`experiments/comparison_v2.md`).

| Metrica | RAG | MAS-KG | Como decirlo |
|---|---|---|---|
| Acierto de causa raiz | 23/56 | 47/56 | McNemar p < 0.001 |
| Score del juez | 0.45 | 0.83 | p < 0.001 |
| Blast-radius F1 (n=37) | 0.50 | 0.68 | p = 0.015 |
| Tasa sin grounding | 8.8% | 3.65% | 2.4x menor, no significativa (p = 0.145) |
| Alucinacion estructural | 0.83% | 0.84% | sin diferencia en v2 |
| Controles sanos | 0/12 | 0/12 | ninguno dice "no hay fallo" |
| Latencia | 17 s | 43 s | 2.5x mas lento |
| Tokens | 1x | 9x | el costo es real |

Otros datos que pueden salir en preguntas:

- El "8x" de alucinacion es del **piloto** (12 consultas): 4.57% -> 0.57%.
- Ablacion del piloto: sin la Capa 3, la alucinacion sube de 0.7% a 3.5% (n=12,
  no significativo). El agente unico saco 11/12 contra 10/12 del MAS completo.
- Cambio de modelo (observacion, 5 consultas x 1): Sonnet 4.6 4/4, Qwen3.8-27B 3/4,
  gpt-oss-120b 2/4 en causa raiz; **0 aristas alucinadas en los tres**.
- Bedrock: el codigo esta migrado (`agent/rag_agent/llm.py`, `config/llm.yaml`);
  la llamada real quedo bloqueada por las cuotas en 0 de la cuenta.

---

## 4. Plan B

| Si falla... | Hacer |
|---|---|
| La API de Anthropic o la red | Video de respaldo para el paso 1; los pasos 2 y 3 funcionan sin internet |
| Memgraph no responde | `docker compose restart` en `infrastructure/memgraph/`; si no, video |
| La UI no carga | `Ctrl+C` y volver a correr `uv run streamlit run agent/demo_ui.py`; si no, video |
| Se acaba el tiempo | Saltar el paso 3 y decir el dato: "en el grafo perturbado, RAG 0/3 y MAS-KG 3/3" |
