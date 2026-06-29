# Diseño del Sistema Multi-Agente con contexto topológico (MAS-KG)

> **Borrador de la sección de Diseño de la solución** (capítulo de Metodología del TFG).
> Redactado en paralelo a la implementación (Etapa 1). Las figuras ASCII son provisionales
> y se reemplazarán por diagramas vectoriales en la versión final. Evidencia empírica
> tomada de corridas reales sobre Online Boutique con Memgraph + Claude Sonnet 4.6 (T=0).

## X.1 Visión general y fundamento de diseño

La línea base de Generación Aumentada por Recuperación (RAG) sufre de **ceguera a
dependencias** y **alucinación estructural**: al fragmentar el sistema en *chunks* y
recuperarlos por similitud semántica, pierde la topología y termina afirmando relaciones
inexistentes entre servicios (Cherny-Shahar & Yehudai, 2026; Usai et al., 2026). La
caracterización empírica de estos modos de fallo sobre el banco de pruebas constituye el
Objetivo 2 de este trabajo.

El sistema propuesto parte de una hipótesis de diseño concreta: **separar los *hechos* del
*razonamiento*.** Los hechos estructurales del sistema —qué servicio llama a cuál, qué base
de datos posee cada uno, qué se propaga cuando algo falla— se obtienen mediante
**operaciones deterministas** sobre un Grafo de Conocimiento (KG) de la topología de
servicios; el razonamiento —entender la consulta, planificar la investigación, fusionar la
evidencia y redactar el diagnóstico— lo aporta un Modelo de Lenguaje (LLM). El LLM no puede
inventar topología, porque toda afirmación estructural debe provenir de una herramienta
determinista; queda así *anclado*, y es ahí donde se elimina la alucinación estructural.

Sobre esa base, la arquitectura adopta una organización **multi-agente de Mezcla de
Expertos (MoE)**. La elección de especializar a los agentes **por modalidad de señal** se
fundamenta en TrioXpert (Sun et al., 2025), un marco de gestión de incidentes en
microservicios que coordina tres expertos —métricas, *logs* y topología— y reporta una
mejora del 163.1 % en la localización de la causa raíz frente a métodos tradicionales. El
presente trabajo adapta ese eje al banco de pruebas disponible: dado que el entorno no
expone métricas de series temporales, el tercer experto se reorienta hacia el **estado de
persistencia** (las tres tecnologías heterogéneas Redis/PostgreSQL/JSON del *cluster*),
preservando los expertos de *logs* y topología.

## X.2 Arquitectura en capas

El sistema se organiza en cuatro capas. Las capas 0 y 3 son **deterministas (sin LLM)**;
las capas 1 y 2 son **agénticas (con LLM)**.

![Métricas de calidad, MAS-KG vs RAG baseline](../architecture/new-architecture.png)

```
                          ┌──────────────────────────────┐     Respuesta final
   Consulta ────────────▶ │  System Agent (orquestador)   │ ──▶ (RCA + aristas ──▶ Usuario
   del usuario            └───────────────┬──────────────┘      citadas)
                                          │ enruta + agrega Findings
                                          │ ── antes de responder ──▶ Validación contrafactual
                          ┌───────────────┼───────────────┐         (Capa 3, determinista)
                          ▼               ▼               ▼
                    Persistencia        Logs          Topología   ← Capa 2: MoE por modalidad
                      (experto)        (experto)       (experto)     (inspirado en TrioXpert)
                          │               │               │
                          │               ▼               │
                          │       Logs observables        │
                          │       (escenarios S1-S5)       │
                          └──────┐                  ┌──────┘
                                 ▼                  ▼
                  Capa 0 — herramientas deterministas (Cypher fijo, sin LLM)
                                        │
                                        ▼
                                   System KG  ◀── Repositorio Online Boutique (Fases 1-3)

   Todos los agentes (orquestador + 3 expertos) usan el MISMO LLM:
        Anthropic · claude-sonnet-4-6 · T=0   (invariante de equidad)
```

| Capa | Componente | Determinista | Función |
|---|---|---|---|
| 0 | Herramientas de navegación | Sí | Consultas Cypher fijas sobre el KG + acceso a logs |
| 1 | KG-navigator (agente único) | No (LLM) | Razonamiento ReAct sobre las herramientas; constituye la *ablation* sin MoE |
| 2 | Expertos por modalidad + orquestador + memoria | No (LLM) | Especialización, enrutamiento, agregación |
| 3 | Validación contrafactual | Sí | Verificación de la hipótesis sobre el grafo |

## X.3 Capa de herramientas deterministas (Capa 0)

Cada herramienta es una **consulta Cypher fija y parametrizada**, sin intervención del LLM.
Dado un mismo argumento devuelve siempre el mismo hecho del grafo; no hay similitud
semántica ni aleatoriedad. Cada llamada retorna, junto al dato, **la consulta Cypher que lo
produjo**, de modo que el diagnóstico final pueda **citar las aristas** que lo sustentan
—la trazabilidad verificable que el RAG no ofrece—. Las herramientas implementadas son:

| Herramienta | Modalidad | Pregunta que responde |
|---|---|---|
| `find_callers` / `find_callees` | Topología | dependientes / dependencias directas |
| `trace_path` | Topología | ruta de llamadas más corta entre dos servicios |
| `blast_radius` | Topología | servicios afectados en cascada si uno cae |
| `get_rpc_methods` | Topología | método gRPC invocado (mecanismo del fallo) |
| `list_services` | Topología | vocabulario autoritativo de servicios |
| `get_databases` / `schema_of` | Persistencia | BD que posee/usa un servicio, motor y esquema |
| `get_fault_logs` | Logs | logs observables de un escenario de fallo |

El contraste con la línea base es preciso: el RAG **recupera por similitud** (difusa,
propensa a alucinar); estas herramientas **recuperan por conectividad lógica** (exacta y
verificable).

## X.4 Expertos por modalidad (MoE)

Cada experto es un sub-agente con bucle de razonamiento ReAct, restringido a las
herramientas de **una sola modalidad**, de modo que su razonamiento permanece anclado a ese
tipo de señal:

- **Experto de Topología.** Navega el grafo de llamadas (rutas, dependientes,
  *blast radius*, métodos RPC). Corresponde al KG-navigator de la Capa 1 acotado a las
  herramientas topológicas.
- **Experto de Logs.** Consume los *logs* observables del escenario y reconstruye la
  **cadena causal**: qué servicio falló primero, cómo se propagó el error (códigos gRPC,
  marcas de tiempo) y qué *endpoints* permanecieron sanos.
- **Experto de Persistencia.** Reporta la capa de datos (qué BD posee/usa cada servicio, su
  motor, su esquema), anotando siempre el indicador de `certainty` (live/inferred/static).

Ninguno puede afirmar un servicio o una arista que sus herramientas no hayan devuelto.

## X.5 Orquestador (System Agent) y agregación

El orquestador se implementa con el patrón **especialistas-como-herramientas**: es un agente
ReAct cuyas "herramientas" consultan a los tres expertos. No consulta el grafo
directamente; **enruta** la investigación según el tipo de consulta —para un diagnóstico de
fallo consulta al menos al experto de Logs (síntomas) y al de Topología (confirmación de la
ruta y del *blast radius*), y al de Persistencia cuando hay datos involucrados—, **agrega**
los hallazgos y **redacta** el RCA final usando *únicamente* lo reportado por los expertos.
El diagnóstico declara: (a) el servicio causa-raíz y su mecanismo, (b) el *blast radius*, y
(c) la ruta de llamadas que conecta el síntoma con el origen, citando los servicios.

## X.6 Memoria de trabajo (working memory)

Cada consulta a un experto deja un **`Finding`** —una afirmación estructurada
`{agente, claim, aristas_citadas, confianza}`— en un almacén compartido que persiste entre
los pasos de un mismo diagnóstico. Es **memoria de trabajo, no un canal de recuperación**:
contiene exclusivamente lo derivado del System KG en esa corrida, sin almacén vectorial ni
conocimiento externo; es efímera por consulta y se vuelca a JSONL solo con fines de
reproducibilidad (permite mostrar *qué experto aportó qué*). Esta distinción es deliberada
y preserva la equidad de la comparación: el sistema propuesto no recibe un canal de
información del que la línea base carezca.

## X.7 Validación contrafactual (Capa 3)

Antes de emitir el diagnóstico, el orquestador somete la hipótesis a una **verificación
determinista** inspirada en LIDL (Tan et al., 2026). Dada una causa-raíz candidata,
`simulate_failure(servicio)` elimina ese nodo del grafo en memoria y recomputa la
alcanzabilidad para **predecir** qué servicios se romperían; ese conjunto se **contrasta**
con los síntomas observados en los *logs*. Si la predicción contradice lo observado, la
hipótesis se **rechaza** y el orquestador revisa. Este mecanismo reduce los falsos
positivos y es medible de forma aislada mediante la *ablation* `--no-counterfactual`.

## X.8 División de trabajo: LLM ↔ operaciones deterministas

El núcleo del aporte reside en el reparto de responsabilidades. Las piezas deterministas
(Capas 0 y 3) producen los **hechos verificados**; el LLM realiza el **razonamiento** que no
es un cálculo fijo: interpreta la consulta en lenguaje natural, **planifica** qué
herramientas invocar y con qué argumentos, **fusiona** la evidencia de las tres modalidades
en una historia causal coherente, **formula** la hipótesis de causa raíz y **redacta** el
diagnóstico. Se descarga así en las herramientas la tarea en la que los LLM fallan
—recordar estructura con precisión— y se reserva para el LLM aquella en la que destacan
—lenguaje, planificación y síntesis—. No se opta por una solución totalmente determinista
porque ello exigiría anticipar y codificar cada tipo de pregunta posible; el LLM aporta la
**generalidad** de traducir consultas abiertas en secuencias de operaciones exactas.

## X.9 Ejemplo trabajado: diagnóstico del escenario S4

El escenario S4 ilustra el funcionamiento extremo a extremo y, a la vez, la superioridad
frente a la línea base. Se inyecta el fallo *paymentservice OOMKilled*; el síntoma es que
`POST /cart/checkout` devuelve HTTP 500 mientras `GET /cart` sigue respondiendo 200 OK. La
línea base RAG, anclada en la entidad más prominente del enunciado (la palabra "cart"),
culpó a `redis-cart` en 2 de 3 repeticiones —contradiciendo la premisa—. El MAS-KG, en
cambio, razonó sobre el grafo. La traza real de la corrida es la siguiente:

| Paso | Componente | Acción | Resultado (real) |
|---|---|---|---|
| 1 | Orquestador | Enruta al experto de Logs con el id del escenario | — |
| 2 | Experto de Logs | `get_fault_logs("S4")` | Origen: `paymentservice` OOMKilled @13:00:01Z; propagación gRPC `UNAVAILABLE`→`INTERNAL`→HTTP 500; `/cart` 200 OK |
| 3 | Experto de Topología | `trace_path`, `get_rpc_methods`, `blast_radius` (11 llamadas) | Ruta `Frontend → CheckoutService → PaymentService` vía `Charge:50051`; *blast radius* = {CheckoutService, Frontend} |
| 4 | Experto de Persistencia | `get_databases`, `schema_of` | `paymentservice` no posee BD (resultado *live*); descarta causa de memoria por capa de datos |
| 5 | Orquestador | Agrega los `Findings` y redacta el RCA | Causa raíz: **PaymentService (OOMKilled)**; mecanismo: `CheckoutService.Charge` recibe *connection refused*; `/cart` ileso por no atravesar checkout |

El diagnóstico es correcto y **cada afirmación estructural está respaldada por una arista
real del grafo**, registrada en la memoria de trabajo (`mas_findings.jsonl`). La validación
contrafactual reforzaría la conclusión: simular la caída de `CartService` predeciría el
fallo de `/cart`, lo que contradice el log observado (`/cart` 200 OK), descartando esa
hipótesis —exactamente el error que cometió la línea base—.

## X.10 Garantías de equidad experimental

El sistema propuesto y la línea base se comparan bajo condiciones idénticas salvo la
**variable independiente** —el sustrato de memoria (grafo estructurado frente a *chunks*
vectoriales)—: ambos usan el **mismo LLM** (Claude Sonnet 4.6, T=0), los **mismos
artefactos fuente** (el KG y los *logs* provienen de los mismos archivos que indexó la línea
base), las **mismas consultas de evaluación** y el **mismo juez** neutral. El consumo de
*tokens* del MAS se reporta **agregado** sobre todas las llamadas del orquestador y de los
expertos, para una comparación honesta. Estas garantías se detallan en el capítulo de
diseño experimental.

## X.11 Figuras (Mermaid — renderizables)

**Figura 1 — Arquitectura del MAS-KG (Etapa 1).**

```mermaid
flowchart TD
    U([Consulta del usuario]) --> SA{{System Agent<br/>orquestador}}
    SA --> R([Respuesta final<br/>RCA + aristas citadas])
    SA -->|enruta y agrega| T[Topology Agent]
    SA -->|enruta y agrega| L[Logs Agent]
    SA -->|enruta y agrega| P[Persistence Agent]
    SA -.->|valida hipotesis| CF[[Contrafactual<br/>determinista]]
    T --> C0[Capa 0<br/>herramientas Cypher deterministas]
    P --> C0
    L --> LG[(Logs observables<br/>S1-S5)]
    C0 --> KG[(System KG)]
    CF --> KG
    CF --> LG
    RP[(Repo Online Boutique)] --> KG
    SA -.-> M([claude-sonnet-4-6 · T=0])
    T -.-> M
    L -.-> M
    P -.-> M
```

**Figura 2 — Flujo de un diagnóstico (escenario S4, datos reales).**

```mermaid
sequenceDiagram
    actor U as Usuario
    participant SA as System Agent
    participant L as Logs Agent
    participant T as Topology Agent
    participant P as Persistence Agent
    participant CF as Contrafactual
    U->>SA: Ruta del fallo? (escenario S4)
    SA->>L: analiza los logs de S4
    L-->>SA: origen = paymentservice OOMKilled
    SA->>T: traza ruta y blast radius
    T-->>SA: Frontend->Checkout->Payment; blast = {Checkout, Frontend}
    SA->>P: paymentservice tiene BD?
    P-->>SA: ninguna (resultado live)
    SA->>CF: verify_root_cause(PaymentService)
    CF-->>SA: CONFIRMED (explica los fallos, sin contradecir sanos)
    SA->>U: RCA: PaymentService (OOMKilled) + ruta citada
```

---

*Borrador generado en la pista paralela de redacción (Etapa 1). Pendiente: exportar las
figuras Mermaid a vectorial, tabla de resultados comparativos (Objetivo 4) y referencias en
formato BibTeX.*
