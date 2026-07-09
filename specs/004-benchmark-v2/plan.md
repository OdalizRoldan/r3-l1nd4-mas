# Plan — 004 · Benchmark v2 (COMO)

> Implementa `spec.md`. Gobernado por `specs/constitution.md`.

## 1. Composicion del set v2 (~54 queries)

| Bloque | N | Ground truth | Nivel de tarea | Costo |
|---|---|---|---|---|
| Plantillas KG (ver §3) | ~25 | automatico (Cypher) | localizacion/estructura | offline |
| Escenarios S1-S5, pregunta 1 (v1) | 5 | existente | RCA | ninguno |
| Escenarios S1-S5, pregunta 2 | 5 | curar referencia por pregunta | RCA/localizacion | offline |
| Escenarios nuevos S6-S10 (×3) | 15 | curar por escenario | deteccion/RCA/blast | cluster |
| Controles sin fallo S0a-S0d | 4 | "no hay evidencia de fallo" | deteccion | barato |
| **Total** | **54** | | | |

El set se congela en un artefacto unico (`experiments/eval_set_v2.json`) que ambos
runners cargan (`--queryset v2`; default `v1` = comportamiento actual intacto).
Cada entrada: id, kind, question, reference, expected_services, etiquetas
(task_level, fault_type, gt_source), blast_applicable.

## 2. Escenarios de fallo nuevos (S6-S10)

Cubren lo que S1-S5 no cubre (taxonomia RCAEval + ideas OpenRCA/AIOpsLab). Los
fallos son operativos: NO alteran artefactos estaticos (el KG base sigue valido).

| Id | Tipo | Fallo | Mecanismo de inyeccion (preferido / fallback) | Sintoma observable |
|---|---|---|---|---|
| S6 | red (latencia) | CurrencyService degradado | `kubectl patch` CPU limit minimo (latencia inducida) / tc netem si la imagen lo permite | conversiones lentas -> frontend y checkout lentos |
| S7 | recurso | OOM en RecommendationService | bajar memory limit hasta OOMKill loop / stress via `kubectl exec` | recomendaciones intermitentes, frontend parcial |
| S8 | codigo/config | env var rota Checkout->Shipping | `kubectl set env SHIPPING_SERVICE_ADDR=host-inexistente:50051` | PlaceOrder falla UNAVAILABLE; /cart OK |
| S9 | multi-fallo | AdService caido + CurrencyService lento SIMULTANEOS | scale=0 + patch de S6 a la vez | dos sintomas independientes; el agente debe reportar DOS causas (OpenRCA) |
| S10 | parcial silencioso | EmailService caido | `kubectl scale --replicas=0` | checkout OK pero sin confirmaciones; warning en logs de CheckoutService |

**Procedimiento por escenario (opcion B, confirmada 09-07-26).** Los logs de
S1-S5 (v1) son curados sintetico-realistas (escritos a mano modelando el
comportamiento real — declararlo en el capitulo de evaluacion). Para S6-S10:
(1) **inyectar el fallo real** en el cluster con trafico del loadgenerator —
la inyeccion ademas VALIDA los supuestos de diseno del escenario (p. ej. que el
checkout sobrevive a EmailService caido en S10); (2) capturar los logs crudos
(`kubectl logs` de sintomaticos + causante) y **archivarlos como evidencia** en
`experiments/fault_scenarios/raw_captures/`; (3) revertir y verificar el
cluster sano; (4) **destilar** la captura al formato v1 (~7 lineas, timestamps
uniformes) — contenido real, formato consistente; (5) curar ground truth (RCA +
blast radius, verificado contra el KG y contra el comportamiento observado);
(6) registrar en `FAULT_SCENARIOS` (fuente unica compartida por ambos sistemas).
Provenance declarable: "fallos inyectados sobre el cluster real; logs destilados
de capturas reales al formato del benchmark; capturas crudas archivadas".
Los 4 controles S0a-S0d usan logs del sistema sano (con ruido realista del
loadgenerator) y preguntas con el MISMO fraseo sintomatico que los escenarios
reales ("se reporta lentitud en X; ¿cual es la causa raiz?") — la respuesta
correcta es que no hay evidencia de fallo.

Nota de scoring: el juez (`judge_rca`) ya recibe `reference` libre; para S9 la
referencia declara ambas causas y la completitud exige las dos; para S0x declara
la ausencia de fallo. Verificar con un smoke que el prompt del juez lo maneja.

## 3. Plantillas KG (~25 queries con ground truth automatico)

Script generador (`agent/benchmark_v2_builder.py`): corre Cypher contra el KG
congelado y emite pregunta + referencia + expected_services. Distribucion:

- blast_radius (8): "si <X> falla, ¿que servicios pierden funcionalidad?" para
  los 8 servicios con blast no trivial.
- call_chain / trace_path (4): rutas Frontend->{Payment, Email, Shipping},
  Checkout->hoja.
- cross_db_traceability (4): propietario de cada DB; donde vive `product_id`
  cross-database; tablas de PostgreSQL; campos del Cart en Redis.
- failure_domain (3): dominio de fallo de cada tecnologia de persistencia.
- criticality_fanin (2), dependency_depth (2), stateless (2).

La referencia se deriva del grafo por construccion (cero curacion); el script es
determinista y se versiona junto al set. Las 7 queries v1 se conservan identicas
(comparabilidad v1-v2 por interseccion).

## 4. Corpus RAG v2

`rag_corpus_builder.py` sobre coleccion nueva (`--collection v2` o nombre
versionado): mismos chunks v1 + `fault_log` chunks de S6-S10 + chunks de logs
sanos (controles). El corpus v1 no se toca (D3/RNF3); documentar conteo de
chunks de ambos. Fairness: el MAS recibe los mismos logs via `get_fault_logs`.

## 5. Condicion perturbada (orden de operaciones)

Un unico `rename_map` (~6-10 servicios; alias sinteticos plausibles tipo
"InventoryHub", NUNCA "ServiceA" — no dar pistas de test sintetico) versionado en
`config/`. Transformacion textual consistente aplicada a: queries + referencias
del subset, logs de escenario (copias renombradas), corpus (coleccion perturbada
construida desde los textos renombrados) y KG (perfil perturbado, spec 003).

Secuencia (garantiza no contaminar las corridas base):
1. TODO el grid base (RF4) corre y se congela ANTES.
2. Repoblar Memgraph con el perfil perturbado (`--profile ... --execute`, 3 fases).
3. Correr el subset perturbado (~19 queries de escenario + controles) con los
   sistemas de D2 (Sonnet + gpt-oss-120b), ambas arquitecturas; el detector de
   alucinacion consulta el KG perturbado automaticamente (lee el Memgraph activo).
4. Restaurar el grafo base re-corriendo el pipeline con el perfil default (el
   grafo es 100% regenerable — no hace falta backup de volumen).
5. Analisis: Δ pareado base->perturbado por sistema/arquitectura/metrica.

## 6. Cambios de codigo (inventario)

| Pieza | Cambio | Nota |
|---|---|---|
| `agent/benchmark_v2_builder.py` | NUEVO: genera plantillas KG + ensambla eval_set_v2.json | determinista, versionado |
| `rag_corpus/scenarios.py` | anadir S6-S10 y S0a-S0d a `FAULT_SCENARIOS` + logs | datos, no logica (RNF2) |
| `rag_eval_runner.py` / `mas_eval_runner.py` | flag `--queryset {v1,v2}` que carga el set congelado | default v1 intacto |
| `agent/perturb_world.py` | NUEVO: aplica rename_map a queries/logs/corpus | usa el perfil de spec 003 |
| `experiments/benchmark_v2_analysis.py` | NUEVO: Majority@3/Pass@3, FP-rate, forest plot por modelo, Δ perturbacion | offline puro, seeds fijas |
| `rag_corpus_builder.py` | parametro de coleccion (si no existe ya) | corpus v2/perturbado |

Nada en `agent/mas/` cambia salvo el registro de datos de escenarios (RNF2).

## 7. Presupuesto estimado (tope en Sonnet + juez)

- Grid base Sonnet: 54×3 reps × (MAS ~15.7k + RAG ~1.6k tok) ≈ 2.8M tokens.
- Perturbado Sonnet: ~19×3 × ambas arquitecturas ≈ +1.0M tokens.
- Juez DeepSeek: ~2 llamadas/rep × ~3,000 reps ≈ 6,000 llamadas (barato).
- Orden de magnitud total API: decenas de dolares, no cientos. Modelos locales:
  costo cero, ~5-60 s/episodio segun modelo (smoke 03-07). Fallback hosted si el
  endpoint no vuelve (D2): una celda MAS ~2.5M tokens ≈ centavos en Gemini
  2.0-flash / gratis-barato en Groq llama-3.3-70b (ya configurados en llm.yaml).
- Tiempo de pared: grid base ~1-2 dias en background (MAS reanudable por
  checkpoint); perturbacion ~0.5 dia.

## 8. Riesgos y mitigaciones

- **Inyeccion de latencia sin service mesh** (S6): docker-desktop no trae tc en
  todas las imagenes -> fallback CPU-throttle (mismo sintoma observable).
- **Scoring multi-fallo (S9)**: el juez podria puntuar parcial una respuesta con
  una sola causa -> referencia explicita "dos causas independientes" + smoke.
- **Controles triviales**: si los logs sanos son obviamente vacios, el control no
  discrimina -> usar logs sanos reales con ruido del loadgenerator.
- **Fuga del rename**: si algun artefacto conserva un nombre original, el agente
  perturbado puede anclarse -> verificacion automatica de 0 ocurrencias de
  nombres originales en el mundo perturbado (patron CA4 de spec 003).
- **Drift del cluster entre capturas**: capturar S6-S10 en una misma sesion y
  documentar fecha/estado.
- **Costo Sonnet**: tope RNF5; el runner es reanudable, se puede pausar.

## 9. Fases de ejecucion

0. **F0 — KG base v2 (BEN-000, D4)** (~1 hora): fix del parser RpcMethod +
   regeneracion del grafo + delta documentado. Prerequisito de F1 (las
   plantillas derivan del grafo corregido).
1. **F1 — Set v2** (~2 dias): S6-S10 + controles + plantillas + referencias;
   freeze de `eval_set_v2.json`. -> CA1, CA2
2. **F2 — Corpus v2 + smoke** (~0.5 dia): recongelar, smoke 1 escenario nuevo
   end-to-end (ambos sistemas). -> CA3
3. **F3 — Grid base** (~1-2 dias, background): 8 celdas. -> CA4
4. **F4 — Perturbacion** (~0.5-1 dia): mundo perturbado + corridas D2 +
   restauracion del grafo. -> CA5
5. **F5 — Analisis y texto** (~1-2 dias): stats, figuras, seccion de robustez.
   -> CA6
