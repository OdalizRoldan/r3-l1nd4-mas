# Spec — 003 · System Profile: extractores del KG dirigidos por perfil declarativo

> **QUE** y **POR QUE** — sin el COMO (`plan.md`). Gobernado por
> `specs/constitution.md`. No toca el MAS (`mas-v1.0`) ni el baseline ni el KG
> congelado. Estado: implementado (aprobado 02-07-26; CA1-CA5 verificados
> 03-07-26, ver `tasks.md`).

## Proposito (POR QUE)

Hoy los tres extractores del KG (`agent/kg_pipeline/phase{1,2,3}_*.py`) mezclan
tres capas: (a) parsing generico de formatos estandar (proto3, YAML de k8s),
(b) convenciones del sistema (patron `*_SERVICE_ADDR`, prefijos de cliente gRPC) y
(c) conocimiento curado especifico de Online Boutique hardcodeado en el codigo
(`KNOWN_CALLS`, `SERVICE_META`, `HOST_TO_CANONICAL`, `SPECIAL_ENV_VARS`, DDL
inferido de PostgreSQL, key pattern de Redis). Consecuencias:

1. **Generalizabilidad indefendible:** no se puede afirmar en la defensa que el
   metodo aplica a otros sistemas — portar exige editar codigo fuente.
2. **Duplicacion con riesgo de divergencia:** `KNOWN_CALLS` vive en la fase 1 y
   duplicado (sin metodos) como `PHASE1_KNOWN_CALLS` en la fase 2.
3. **Bloquea el benchmark v2:** la prueba de contaminacion por perturbacion de
   topologia (renombrar servicios del KG) requiere regenerar el grafo con nombres
   alternativos sin tocar codigo.

Este feature separa las capas: los scripts quedan como **parsers genericos** y todo
el conocimiento del sistema pasa a un **perfil declarativo**
(`config/system_profile.yaml`). El reclamo de defensa pasa a ser preciso y
verificable: *portar el pipeline a otro sistema que cumpla el contrato de entrada =
escribir un perfil, cero cambios de codigo*.

## Capacidad (QUE)

Un unico archivo `config/system_profile.yaml` que describe el sistema bajo estudio
(rutas, convenciones, registro de servicios, ground truth curado, esquemas de
persistencia), un modulo cargador con validacion, y las tres fases consumiendolo
via flag `--profile` (default: el perfil de Online Boutique). El KG resultante es
**equivalente al actual** (verificado contra salida golden pre-refactor).

## Requisitos funcionales

- **RF1** — `config/system_profile.yaml` contiene TODO el conocimiento especifico
  del sistema hoy hardcodeado (inventario completo en `plan.md` §1). Ningun nombre
  de servicio, host, deployment, env var especial, tabla o campo del sistema queda
  en los `.py` de `kg_pipeline/`.
- **RF2** — Modulo cargador (`agent/kg_pipeline/profile.py`) con validacion
  **fail-fast**: claves faltantes, referencias cruzadas rotas (p. ej. un caller de
  `ground_truth.calls` que no existe en el registro de servicios) y tipos invalidos
  abortan con mensaje claro que senala la clave ofensora.
- **RF3** — Las fases 1-3 aceptan `--profile <ruta>` (default
  `config/system_profile.yaml`) y derivan de el rutas, convenciones y conocimiento
  curado. La fase 2 deriva los pares de cross-validacion del mismo
  `ground_truth.calls` de la fase 1 (fin de la duplicacion).
- **RF4** — El perfil soporta un `rename_map` opcional (canonico → alias) que el
  cargador aplica a todos los nombres canonicos al cargar. Es el gancho mecanico
  para los perfiles perturbados del benchmark v2 (la perturbacion de logs y
  queries queda FUERA de este feature).
- **RF5** — **Equivalencia de salida** con el perfil default: mismo `--output json`
  y mismo conjunto de statements Cypher que antes del refactor (protocolo de
  comparacion en `plan.md` §4, con las dos excepciones documentadas: orden de
  nodos de la fase 1, ya no determinista hoy, y stats vivas de Redis en fase 3).
- **RF6** — Documento del **contrato de entrada** (`docs/kg/system_profile_contract.md`):
  las caracteristicas X,Y,Z que un sistema debe cumplir (IDL protobuf/gRPC,
  manifests k8s declarativos con dependencias descubribles por env vars,
  persistencia introspectable o declarada), el esquema del perfil, y el
  procedimiento de porteo con su esfuerzo estimado.

## Requisitos no funcionales / invariantes

- **RNF1** — **El KG en Memgraph no se toca** (constitution §3.6): este feature no
  ejecuta `--execute`. La equivalencia de salida (RF5) garantiza que el grafo
  congelado sigue siendo el que generarian los scripts refactorizados.
- **RNF2** — Sin dependencias nuevas (PyYAML ya esta en el proyecto).
- **RNF3** — Los scripts siguen siendo ejecutables standalone con la misma CLI
  actual; `--profile` es aditivo y con default. Cero cambios en `mas/`, `rag_*` y
  `experiments/`.
- **RNF4** — Scope: NO se porta ningun segundo sistema (eso es la opcion B /
  trabajo futuro); NO se implementa el experimento de perturbacion (benchmark v2);
  NO se cambia la taxonomia del KG.

## Criterios de aceptacion

- **CA1** — Diff golden en verde para las 3 fases segun el protocolo de `plan.md`
  §4: JSON byte-identico (con mascara de stats vivas en fase 3) y Cypher
  equivalente como conjunto de statements.
- **CA2** — `grep` de identificadores del sistema (nombres de servicios, hosts
  k8s, env vars especiales, tablas) sobre los `.py` de `kg_pipeline/` = 0
  ocurrencias fuera de comentarios/docstrings.
- **CA3** — El cargador rechaza un perfil malformado (clave faltante y referencia
  cruzada rota) con mensaje que identifica la clave; casos cubiertos por un
  selftest del modulo.
- **CA4** — Smoke de `rename_map`: un perfil con `{CartService: ServiceA}` genera
  Cypher donde `ServiceA` sustituye a `CartService` en nodos y aristas, sin
  rastro del nombre original.
- **CA5** — `docs/kg/system_profile_contract.md` escrito (contrato X,Y,Z +
  esquema del perfil + procedimiento de porteo + como crear un perfil perturbado).

## Fuera de alcance (→ specs futuras)

Perfil de un segundo sistema real (DeathStarBench u otro); perturbacion de logs y
queries de evaluacion; extraccion LLM-asistida; cambios de taxonomia; Etapa 2.

## Dependencias

- Submodulo `infrastructure/k8s-cluster` @ `research/thesis` (fuente de artefactos).
- Ninguna sobre el MAS/baseline/eval: son consumidores del KG, no de los scripts.

## Relacion con otras specs

- **Habilita** la prueba de perturbacion de topologia del benchmark v2 (idea 6.1,
  `docs/tfg/estado_del_arte_jul2026.md` §6) via RF4.
- **No modifica** nada gobernado por 001 (MAS) ni 002 (evaluacion).
