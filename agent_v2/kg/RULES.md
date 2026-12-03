# Extraction rules of the v2 KG (spec 007 FR8, plan section 3, RDS-034)

This is the published rules table. Every KG edge carries the id of the rule
that admitted it (`rule`), the sources that support it (`sources`), and a
rule-based `confidence`. Code: `agent_v2/kg/fusion.py`.

## Sources

| Id | Source | Method | Produces |
|---|---|---|---|
| S1 | config | k8s manifests: env var values that are `host:port` or URLs whose host is a k8s Service; chart values blocks scoped to one service | service-level `DEPENDS_ON`, `USES_DB`, `OWNS_DB` candidates; deployed workload list |
| S2 | code | tree-sitter AST of every source file of the service (Go, Python, C#, Java, JavaScript grammars): generated client stub constructors and the methods called on them (chained or through a bound name); datastore driver invocations/types; `CREATE TABLE` literals next to a driver | method-level `CALLS`, `USES_DB`, `OWNS_DB` candidates |
| S3 | contract | tree-sitter AST of `.proto` files | `RpcMethod` nodes, `EXPOSES` |
| S4 | observed | RCAEval traces, normal window only (span start < inject_time), dev split only | `CALLS{method}`; `DEPENDS_ON` for cross-service links without a method |
| S5 | curated | YAML with mandatory `justification`, `reference`, `author` | any edge |

## Rules

| Rule | Edge | Required evidence | Ambiguity resolution |
|---|---|---|---|
| R-CALL-M | `CALLS{method}` | S2 invocation of that method on a stub of the callee's proto service, or S4 span naming that method | none: without it, R-DEP |
| R-DEP | `DEPENDS_ON` | S1 configured target, or S4 cross-service link without a method; only when the pair has no `CALLS` edge | kept service-level |
| R-USES | `USES_DB` | S1 connection config pointing at a deployed datastore, or S2 driver use whose engine resolves to exactly one deployed datastore | engine not deployed or ambiguous: dropped and logged |
| R-OWNS | `OWNS_DB` | S2 DDL/migrations next to a driver of the datastore's engine, or S1 chart values block scoped to the service that declares the in-cluster datastore and switches it on | absent: `USES_DB` only + flag `owner_unknown`; two owners: no `OWNS_DB`, flag `owner_ambiguous` |
| R-EXP | `EXPOSES` | S3 contract rpc of a proto service mapped to a deployed workload | none |
| R-CUR | any | S5 entry with justification | logged in the curated file |

`OWNS_DB` is never derived from `USES_DB` (checked by K7).

## Confidence and provenance fields

- `sources`: sources with evidence at the edge's own granularity. For `CALLS`
  that is method-level evidence only (S2, S4, S5).
- `pair_sources` (`CALLS` only): sources supporting the service pair; adds S1
  configured targets and S4 method-less links.
- `confidence`: `high` if `sources` holds >= 2 distinct sources among S1-S4,
  `medium` if 1, `curated` if only S5.
- `evidence`: list of (source, kind, ref, detail); `ref` is a file:line in the
  pinned source checkout, a manifest path with env var, or the trace channel
  description with case counts.
- `flags`: `owner_unknown`, `owner_ambiguous`, `method_not_in_contract`.

## Refinements made while building RE2-OB (2026-12-01), pending author review

These clarify the plan's table; none changes a rule's intent.

1. **Datastore = separately deployed stateful workload.** Embedded files
   (`products.json` in productcatalogservice) and in-process maps are not
   datastores: they share the fate of the process and have no workload of
   their own. v1 modelled `products.json` as a JSON `Database`.
2. **Deployment gating of S2.** Code can contain drivers for backends the
   deployment does not run (Online Boutique v0.9.0 cartservice has Spanner
   and AlloyDB stores next to Redis). S2 datastore candidates for engines with
   no deployed instance are dropped and logged (`candidates.json` `s2.dropped`).
   Without this, R-USES as written would add `USES_DB` edges to systems that
   are not running.
3. **S1 owner evidence for umbrella charts.** The plan's "datastore deployed in
   the service's chart" does not discriminate when one chart deploys the whole
   application (Online Boutique). The S1 owner signal is narrowed to a chart
   values block scoped to one service that declares the in-cluster datastore
   and switches it on (`cartDatabase.inClusterRedis`). Declared per system in
   the profile (`helm_owner_blocks`). Alternative if this is rejected: no
   `OWNS_DB` for Online Boutique, `USES_DB` with `owner_unknown`.
4. **S4 span kind by emitter.** Operation-name prefixes depend on the
   instrumentation library (Go and Python use the same name for client and
   server spans), so a span is a client call iff it names a gRPC service its
   emitter does not implement.
5. **Self calls dropped.** Demo/test clients inside a service tree
   (`email_client.py`, `recommendationservice/client.py`) produce self calls;
   they are logged and not admitted.
6. **S4 uses the dev split only** (RE2-OB rep 1, 30 cases), normal window
   only; the aggregate keeps no case names, so the KG is identical for every
   case and cannot carry a label. For RE2-OB the dev and the all-cases edge
   sets are identical (1 distinct edge set over 90 cases).
