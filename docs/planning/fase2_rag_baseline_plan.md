# Fase 2 — Diagnóstico Baseline: Sistema RAG Centralizado

> **Objetivo Específico N° 2 del TFG**  
> Diagnosticar las vulnerabilidades de alucinación estructural y pérdida de contexto en la
> recuperación centralizada estándar (RAG), cuantificando sus brechas de razonamiento y su
> precisión en el Análisis de Causa Raíz sobre el entorno de estudio para establecer la línea base
> de comparación.

**Período:** Semanas 5–8 (abril–mayo 2026)  
**Estado:** En progreso  
**Responsable:** Odaliz Nicol Rojas Roldan

---

## Contexto

La Fase 1 estableció el Knowledge Graph (KG) en Memgraph con tres capas (topología gRPC, enriquecimiento k8s, esquema de bases de datos) y validó 7 benchmark queries con ground truth verificado. Ese KG es la **fuente de verdad** contra la que se medirá el RAG.

La Fase 2 construye el **grupo de control experimental**: un sistema RAG centralizado que recibe exactamente la misma información fuente que SPADE (archivos `.proto` + manifiestos k8s + logs de fallo), pero la procesa como espacio vectorial plano — sin grafo, sin agentes especializados, sin restricciones topológicas.

**Principio de comparación justa:** La diferencia entre los dos sistemas debe ser **exclusivamente arquitectural** (recuperación vectorial vs. traversal de grafo). No informacional.

---

## Arquitectura del Sistema RAG Baseline

```
┌──────────────────────────────────────────────────────────────┐
│  CORPUS (mismos artefactos que SPADE analiza)                │
│  .proto files × 11 servicios                                 │
│  k8s manifests × 11 servicios                                │
│  docs/phase{1,2,3}_explained.md                              │
│  Logs sintéticos × 5 escenarios de fallo                     │
└───────────────────┬──────────────────────────────────────────┘
                    │ indexación
                    ▼
┌──────────────────────────────────────────────────────────────┐
│  ChromaDB  (vector store local)                              │
│  Embeddings: nomic-embed-text                                │
│  Chunks semánticos con metadata enriquecida                  │
│  Retrieval: top-k = 5                                        │
└───────────────────┬──────────────────────────────────────────┘
                    │ contexto recuperado
                    ▼
┌──────────────────────────────────────────────────────────────┐
│  Claude Sonnet 4.6 (API Anthropic)                           │
│  Mismo modelo que usará el sistema propuesto                 │
│  T = 0, max_tokens = 1024                                    │
│  System prompt: SRE diagnosticando microservicios            │
└──────────────────────────────────────────────────────────────┘
```

---

## Escenarios de Fallo (5 escenarios)

Cada escenario tiene: fallo inyectado, síntoma observable, ground truth del KG, y el tipo
de razonamiento que el RAG debe demostrar — o fallar en demostrar.

| ID | Nombre | Servicio fallido | Síntoma | Tipo de razonamiento | Query KG referencia |
|----|--------|-----------------|---------|---------------------|---------------------|
| S1 | Redis Timeout | redis-cart | Frontend HTTP 500 en /cart | 1 salto directo | Q1 blast_radius |
| S2 | PostgreSQL CrashLoop | postgres (checkout) | Checkout falla con conn refused | Multi-salto Service→DB→Schema | Q3 cross_db |
| S3 | Catalog Overload | productcatalogservice | Múltiples servicios lentos simultáneamente | Agregación fan-in | Q6 criticality |
| S4 | Payment Unavailable | paymentservice | Checkout falla, log en checkoutservice | Shortest path 2 saltos | Q5 dependency_depth |
| S5 | AdService Down | adservice | Frontend degradado parcialmente | Negación de patrón (leaf) | Q7 stateless |

### Ground truth por escenario

| Escenario | RCA correcto | Blast radius | Alucinación típica esperada del RAG |
|-----------|-------------|--------------|-------------------------------------|
| S1 | CartService → redis-cart:6379 | Frontend, CheckoutService | Puede nombrar el servicio correcto pero no listar blast radius completo |
| S2 | CheckoutService OWNS PostgreSQL; columna transaction_id from PaymentService.Charge | Checkout flow completo | Puede confundir propietario del DB o inventar columnas |
| S3 | ProductCatalogService (fan-in=3, más crítico) | Frontend, Recommendation, Checkout | Nombrará el servicio más mencionado en logs, no el de mayor fan-in |
| S4 | Frontend→CheckoutService→PaymentService (2 saltos) | Solo checkout | Puede decir "CheckoutService causó el error" (falso positivo) |
| S5 | AdService es leaf stateless, cero propagación | Ninguno | Puede inventar servicios dependientes de AdService que no existen |

---

## Etapas de Implementación

### Etapa 2.1 — Corpus Builder y Logs Sintéticos
**Duración:** 1 semana (S5)  
**Archivo:** `agent/rag_corpus_builder.py`  
**Archivos de datos:** `experiments/fault_scenarios/s{1..5}_*.json`

**Actividades:**
- [ ] Leer y parsear todos los archivos `.proto` del submodulo k8s-cluster
- [ ] Leer y parsear todos los manifiestos k8s (`kubernetes-manifests/*.yaml`)
- [ ] Generar chunks semánticos con metadata estructurada por servicio
- [ ] Escribir los 5 archivos JSON de logs sintéticos de fallo (uno por escenario)
- [ ] Indexar todo en ChromaDB con `nomic-embed-text`
- [ ] Verificar que los 11 servicios están representados en el corpus

**Estructura de un log sintético:**
```json
{
  "scenario_id": "S1",
  "scenario_name": "Redis Timeout - CartService",
  "injected_fault": "redis-cart pod killed",
  "observable_logs": [
    "[ERROR] CartService: Timeout connecting to redis-cart:6379 (5000ms)",
    "[ERROR] Frontend: HTTP 500 /cart - could not retrieve cart",
    "..."
  ],
  "ground_truth_rca": "CartService cannot connect to redis-cart",
  "ground_truth_blast_radius": ["CheckoutService", "Frontend"],
  "kg_reference_queries": ["Q1", "Q4"],
  "evaluation_questions": [
    "¿Cuál es la causa raíz del HTTP 500 en Frontend?",
    "¿Qué servicios pierden funcionalidad si CartService falla?"
  ]
}
```

**KPIs de esta etapa:**
- [ ] 100% de servicios del cluster representados en el corpus (11/11)
- [ ] Corpus total: entre 60 y 100 chunks (ni tan pequeño que no tenga info, ni tan grande que tenga ventaja artificial)
- [ ] Los 5 archivos JSON de escenarios validados contra el KG ground truth
- [ ] ChromaDB persiste correctamente (test de round-trip: indexar → recuperar)

---

### Etapa 2.2 — RAG Baseline Agent
**Duración:** 1 semana (S6)  
**Archivo:** `agent/rag_baseline_agent.py`

**Actividades:**
- [ ] Implementar clase `RagBaselineAgent` con interfaz de evaluación
- [ ] Integrar Claude Sonnet 4.6 via API Anthropic
- [ ] Implementar system prompt de SRE (sin guías hacia el grafo)
- [ ] Medir y capturar: latencia wall-clock, tokens de entrada/salida
- [ ] Prueba de humo contra los 5 escenarios manualmente

**Interfaz mínima:**
```python
@dataclass
class DiagnosisResult:
    answer: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    retrieved_chunks: list[str]

class RagBaselineAgent:
    def diagnose(self, question: str, scenario_id: str, k: int = 5) -> DiagnosisResult:
        ...
```

**System prompt del RAG (versión óptima — no amputada):**
```
Eres un Ingeniero SRE experto diagnosticando fallos en una arquitectura de
microservicios (Google Online Boutique). El sistema tiene 11 servicios que
se comunican via gRPC y usa tres tecnologías de persistencia: Redis (CartService),
PostgreSQL (CheckoutService) y archivos JSON (ProductCatalogService).

Usa ÚNICAMENTE el contexto recuperado para responder. Si la información no es
suficiente para dar una respuesta concluyente, indícalo explícitamente.
No inventes dependencias entre servicios que no estén en el contexto.
```

**KPIs de esta etapa:**
- [ ] El agente responde las 12 preguntas de evaluación sin errores de API
- [ ] Latencia promedio medida por pregunta < 30s (baseline de referencia)
- [ ] Tokens totales por diagnóstico capturados correctamente
- [ ] Rate de errores de API = 0%

---

### Etapa 2.3 — Evaluation Runner y Detector de Alucinaciones
**Duración:** 1 semana (S7)  
**Archivo:** `agent/rag_eval_runner.py`

**Actividades:**
- [ ] Implementar runner que ejecuta las 12 consultas (7 benchmark + 5 escenarios)
- [ ] Implementar `judge_rca()`: verifica si la respuesta nombra el servicio/componente correcto
- [ ] Implementar `detect_hallucination()`: extrae servicios mencionados en la respuesta y verifica via Memgraph si la relación implicada existe
- [ ] Generar reporte JSON estructurado + reporte Markdown
- [ ] Test de reproducibilidad: ejecutar dos veces, verificar resultados estables (T=0)

**Las 12 consultas de evaluación:**

*Del benchmark KG (7 queries):*
- Q1: Blast radius de CartService
- Q2: Cadenas de llamada desde Frontend
- Q3: Columna PostgreSQL y servicio RPC que la produce
- Q4: Campos Redis perdidos si falla Redis
- Q5: Saltos Frontend → PaymentService
- Q6: Servicio con mayor fan-in (más crítico)
- Q7: Servicios completamente stateless

*De los escenarios de fallo (5 escenarios):*
- S1: Causa raíz del HTTP 500 en Frontend (Redis timeout)
- S2: Propietario de PostgreSQL y datos perdidos
- S3: Servicio causa raíz cuando múltiples servicios están lentos
- S4: Ruta completa hasta el servicio fallido real
- S5: ¿Qué servicios se ven afectados en cascada por AdService down?

**Algoritmo de detección de alucinaciones:**
```
1. Extraer todos los nombres de servicio mencionados en la respuesta del RAG
   (usando lista fija: los 11 servicios del cluster)
2. Identificar las relaciones implicadas:
   - Si dice "X llama a Y" o "X depende de Y" o "X causa fallo en Y"
3. Verificar cada relación en Memgraph:
   MATCH (a {name: $x})-[:CALLS]->(b {name: $y}) RETURN count(*) > 0
4. Si la relación implicada NO existe en el KG → hallucination = True
```

**KPIs de esta etapa:**
- [ ] Las 12 consultas ejecutan sin errores
- [ ] Output JSON válido con todos los campos de métricas
- [ ] Detector de alucinaciones con precision ≥ 80% (validado manualmente contra las respuestas)
- [ ] Reporte Markdown generado automáticamente

---

### Etapa 2.4 — Ejecución Final y Documentación del Baseline
**Duración:** 1 semana (S8)  
**Entregables:** `experiments/rag_eval_results_<ts>.json` + `docs/fase2_resultados_baseline.md`

**Actividades:**
- [ ] Ejecutar evaluación completa (12 consultas × 3 repeticiones para estabilidad)
- [ ] Calcular estadísticas: media, desviación estándar por métrica
- [ ] Clasificar manualmente cada respuesta: RCA correcto / incorrecto / parcial
- [ ] Documentar catálogo de alucinaciones topológicas encontradas
- [ ] Redactar informe de diagnóstico baseline para la tesis
- [ ] Guardar snapshot del corpus ChromaDB para reproducibilidad

**KPIs de esta etapa:**
- [ ] 3 ejecuciones completas guardadas en `experiments/`
- [ ] Todas las métricas calculadas con media ± desviación
- [ ] Catálogo de alucinaciones con ≥ 3 tipos distintos clasificados
- [ ] Informe baseline redactado (sección 5 del TFG)

---

## KPIs Globales de la Fase 2

Estas son las métricas que el sistema RAG debe producir como resultado medible.
Los valores exactos son **desconocidos** hasta la ejecución — el objetivo es medirlos,
no optimizarlos. La hipótesis del TFG predice que serán inferiores al sistema propuesto.

| Métrica | Definición | Cómo se mide | Unidad |
|---------|-----------|-------------|--------|
| **RCA Accuracy** | % de consultas donde el RAG identifica el servicio/componente correcto como causa raíz | `judge_rca()` vs ground truth del KG | % (0–100) |
| **Hallucination Rate** | % de respuestas que contienen al menos una relación topológica inexistente en el KG | `detect_hallucination()` vs Memgraph | % (0–100) |
| **Partial Answer Rate** | % de respuestas correctas en causa raíz pero incompletas en blast radius | Revisión manual | % (0–100) |
| **Latencia E2E** | Tiempo total desde pregunta hasta respuesta completa | `time.perf_counter()` | ms |
| **Input Tokens / consulta** | Tokens del prompt enviado al LLM | API usage headers | tokens |
| **Output Tokens / consulta** | Tokens de la respuesta generada | API usage headers | tokens |
| **Costo por diagnóstico** | Costo total de tokens para un diagnóstico completo (12 consultas) | `(input × $3 + output × $15) / 1M` | USD |

### Valores hipotéticos esperados (a validar empíricamente)

Basado en la literatura citada en el perfil y el análisis de las 7 queries del benchmark:

| Query tipo | RCA Accuracy esperada RAG | Razonamiento |
|-----------|--------------------------|--------------|
| 1 salto directo (S1, Q1) | 60–80% | El log menciona el servicio directamente |
| Multi-salto (S2, Q2, Q4) | 20–40% | Requiere cruzar aristas heterogéneas |
| Agregación (S3, Q6) | 10–30% | Requiere contar aristas en el grafo completo |
| Shortest path (Q5) | 30–50% | El log puede dar pistas pero no la ruta exacta |
| Negación de patrón (S5, Q7) | 0–20% | Imposible razonar sobre ausencia de relaciones vectorialmente |

**Resultado global esperado:** RCA Accuracy total entre 30–50%, Hallucination Rate entre 40–70%.

---

## Resultado Final Esperado de la Fase 2

Al completar la Fase 2, el proyecto tendrá:

```
experiments/
  fault_scenarios/
    s1_redis_timeout.json           ← log sintético + ground truth
    s2_postgres_crashloop.json
    s3_catalog_overload.json
    s4_payment_unavailable.json
    s5_adservice_503.json
  rag_eval_results_<timestamp>.json  ← métricas brutas (12 queries × 3 runs)

agent/
  rag_corpus_builder.py    ← corpus indexador reproducible
  rag_baseline_agent.py    ← agente RAG con interfaz de evaluación
  rag_eval_runner.py       ← runner completo con detección de alucinaciones

docs/
  fase2_resultados_baseline.md  ← informe narrativo para la tesis
```

**El entregable científico de la Fase 2** es el **informe de diagnóstico baseline**:
un catálogo documentado de las brechas de razonamiento del RAG centralizado, con:

1. Tabla comparativa de RCA Accuracy por tipo de razonamiento
2. Catálogo de alucinaciones topológicas clasificadas por tipo
3. Análisis de costo-eficiencia (tokens vs. precisión)
4. Justificación cuantitativa de por qué el RAG centralizado es insuficiente para RCA en sistemas distribuidos

Este documento se convierte en la **Sección 5 del TFG** (Diagnóstico de la Línea Base) y
establece el baseline numérico contra el que se medirá la arquitectura multi-agente en la Fase 5.

---

## Reglas de Diseño para Fairness de la Comparación

Estas reglas son invariantes — no se pueden cambiar durante la implementación sin justificación explícita:

1. **Mismo modelo LLM:** Claude Sonnet 4.6 con `temperature=0` en ambos sistemas.
2. **Mismos datos fuente:** El corpus RAG indexa exactamente los mismos artefactos que SPADE analiza (`.proto` + manifiestos k8s).
3. **Sin "amputar" el RAG:** El RAG debe tener el mejor system prompt posible y retrieval tuneado — no un sistema deliberadamente malo.
4. **Sin información topológica estructurada en el RAG:** No se inyecta el KG en texto plano al RAG. El RAG solo tiene chunks de los artefactos fuente.
5. **Mismo conjunto de preguntas:** Las 12 consultas son idénticas para ambos sistemas en la Fase 5.
6. **Reproducibilidad:** Corpus de ChromaDB snapshoteado, semilla aleatoria fija, 3 repeticiones por consulta.

---

## Conexión con las Fases Siguientes

```
Fase 1 (COMPLETA)              Fase 2 (EN PROGRESO)          Fase 5 (Evaluación)
─────────────────              ─────────────────────         ──────────────────
KG en Memgraph          →      RAG Baseline metrics    →     Comparación A/B
7 benchmark queries     →      Ground truth para        →     KG-MAS vs RAG
Ground truth del KG     →      juicio de alucinaciones  →     Validación hipótesis
```

El resultado numérico de la Fase 2 es el **denominador** de la mejora que el sistema
propuesto deberá demostrar en la Fase 5.

---

*Documento creado: 2026-05-04*  
*Próxima revisión: al completar Etapa 2.1*
