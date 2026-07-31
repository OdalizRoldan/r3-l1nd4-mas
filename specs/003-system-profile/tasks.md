# Tasks — 003 · System Profile

> **Fuente de verdad** de las tareas del feature. Jira la espeja. ID = `PROF-NNN`.
> Cada tarea lleva su **Done** verificable. Gobernado por `spec.md` / `plan.md`.

**Leyenda:** `[ ]` pendiente · `[~]` en progreso · `[x]` hecho · `[!]` bloqueada.

---

## P-M1 — Red de seguridad

- [x] **PROF-001** Capturar salida golden pre-refactor de las 3 fases
  (`--output json` + `.cypher` generado) en el scratchpad, con el cluster en el
  estado actual.
  **Done:** 6 archivos golden capturados; sin `--execute` en ninguna corrida.
  *(PG/Redis sin driver -> fallback `inferred` determinista, mejor para el diff.)* ✓

## P-M2 — Perfil y cargador

- [x] **PROF-002** Escribir `config/system_profile.yaml` transcribiendo 1:1 el
  inventario (`plan.md` §1, items 1-17) segun el esquema de §2.
  **Done:** el YAML carga con `yaml.safe_load` y contiene los 10 servicios, las
  14 llamadas curadas, las 3 tablas PG completas y el key pattern de Redis.
  *(196 lineas — el dato citable de esfuerzo de porteo.)* ✓
- [x] **PROF-003** Implementar el cargador: dataclasses, `load_profile()`,
  validacion fail-fast, aplicacion de `rename_map` al cargar, helpers
  `canonical_from_{proto,host,deployment,src}` y `--selftest`.
  **Done:** `uv run python agent/kg_pipeline/system_profile.py --selftest`
  GREEN 13/13. *(Desviacion del plan: el modulo se llama `system_profile.py`,
  no `profile.py`, para no colisionar con el modulo stdlib `profile` en
  ejecucion standalone. El selftest deriva sus expectativas del propio perfil
  — cero identificadores del sistema en codigo, coherente con CA2.)* ✓

## P-M3 — Refactor de las fases → **CA1, CA2**

- [x] **PROF-004** Fase 1 dirigida por perfil: rutas, regex de clientes, mapa de
  src, `ground_truth.calls`, metadata de servicios, bolt URI, dir de salida;
  nodos iterados en orden del perfil (salida determinista). Flag `--profile`.
  **Done:** `phase1 --output json` byte-identico al golden; Cypher equivalente
  como conjunto de statements (43). ✓
- [x] **PROF-005** Fase 2 dirigida por perfil: mapas host/deployment, sufijo de
  env var, especiales y skip; cross-validacion derivada de `ground_truth.calls`
  (eliminado `PHASE1_KNOWN_CALLS`). Flag `--profile`.
  **Done:** JSON byte-identico al golden; misma tabla de cross-validacion. ✓
- [x] **PROF-006** Fase 3 dirigida por perfil: DDL inferido, key pattern,
  conexion PG (CLI sigue overrideando), ruta de products.json. Flag `--profile`.
  **Done:** JSON byte-identico al golden (sin necesidad de mascara: fallback
  `inferred` determinista); Cypher identico (90 statements). ✓
- [x] **PROF-007** Verificacion integral: `golden_diff.py` (normalizaciones de
  `plan.md` §4) sobre las 3 fases + grep de identificadores del sistema en
  `kg_pipeline/phase[123]*.py`.
  **Done:** CA1 en verde 6/6 comparaciones; CA2 = 10 ocurrencias, todas en
  comentarios/docstrings, 0 en codigo ejecutable. ✓

## P-M4 — Rename hook y contrato → **CA4, CA5**

- [x] **PROF-008** Smoke de perfil perturbado: copia del perfil con
  `rename_map: {CartService: ServiceA}`; generar Cypher de las 3 fases.
  **Done:** 11 ocurrencias de `ServiceA`, 0 de `CartService` en el Cypher
  generado (CA4); salida desviada al scratchpad, `knowledge_graph/` intacto.
  El perfil de prueba NO se versiona. ✓
- [x] **PROF-009** Escribir `docs/kg/system_profile_contract.md`: contrato de
  entrada X,Y,Z, esquema del perfil, procedimiento de porteo (esfuerzo estimado
  citable) y receta de perfil perturbado. Actualizar CLAUDE.md (flag `--profile`
  en la seccion del pipeline).
  **Done:** doc escrito (CA5) + CLAUDE.md actualizado. ✓

---

*Nota de fairness: ninguna tarea ejecuta `--execute`; el KG congelado en Memgraph
no se regenera (constitution §3.6, RNF1). La perturbacion de logs/queries y el
segundo sistema quedan fuera (spec §Fuera de alcance).*
