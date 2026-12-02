# Extraction rules of the v2 KG (spec 007 FR8, plan section 3, RDS-034)

This is the published rules table. Every KG edge carries the id of the rule
that admitted it (`rule`), the sources that support it (`sources`), and a
rule-based `confidence`. Code: `agent_v2/kg/fusion.py`.

## Sources

| Id | Source | Method | Produces |
|---|---|---|---|
| S1 | config | k8s manifests: env var values that are `host:port` or URLs whose host is a k8s Service; chart values blocks scoped to one service; service configuration files declared in the profile (`config_files`: Spring `application.yml` host keys, nginx `proxy_pass`) | service-level `DEPENDS_ON`, `USES_DB`, `OWNS_DB` candidates; deployed workload list |
| S2 | code | tree-sitter AST of every source file of the service (Go, Python, C#, Java, JavaScript grammars): generated client stub constructors and the methods called on them (chained or through a bound name); datastore driver invocations/types; `CREATE TABLE` literals next to a driver; REST client invocations (profile `rest_client`) whose URL argument, evaluated on the AST, names a workload host and a path of one of its S3 endpoints | method-level `CALLS`, `USES_DB`, `OWNS_DB` candidates; service-level `DEPENDS_ON` for a REST call whose path matches no endpoint |
| S3 | contract | tree-sitter AST of `.proto` files (gRPC), or of Spring MVC controllers (REST, profile `contract.kind: spring_mvc`): class `@RequestMapping` prefix + method `@Get/Post/Put/Delete/PatchMapping` | `RpcMethod` nodes, `EXPOSES` |
| S4 | observed | RCAEval traces, normal window only (span start < inject_time), dev split only | `CALLS{method}`; `DEPENDS_ON` for cross-service links without a method |
| S5 | curated | YAML with mandatory `justification`, `reference`, `author` | any edge |

## Rules

| Rule | Edge | Required evidence | Ambiguity resolution |
|---|---|---|---|
| R-CALL-M | `CALLS{method}` | S2 invocation of that method on a stub of the callee's proto service, or S2 REST call whose (verb, path) matches exactly one endpoint of the callee (most specific match, as Spring routes), or S4 span naming that method | none: without it, R-DEP |
| R-DEP | `DEPENDS_ON` | S1 configured target, or S2 REST call to a workload host with no matching endpoint, or S4 cross-service link without a method; only when the pair has no `CALLS` edge | kept service-level |
| R-USES | `USES_DB` | S1 connection config pointing at a deployed datastore, or S2 driver use whose engine resolves to exactly one deployed datastore | engine not deployed or ambiguous: dropped and logged |
| R-OWNS | `OWNS_DB` | S2 DDL/migrations next to a driver of the datastore's engine, or S1 chart values block scoped to the service that declares the in-cluster datastore and switches it on | absent: `USES_DB` only + flag `owner_unknown`; two owners: no `OWNS_DB`, flag `owner_ambiguous` |
| R-EXP | `EXPOSES` | S3 contract rpc of a proto service mapped to a deployed workload, or S3 controller endpoint of a deployed workload | none |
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

## Refinements made while building RE2-TT (2026-12-02), pending author review

Train Ticket v0.1.0 (`config/v2/profiles/tt_v010.yaml`) is REST over HTTP/JSON
with hardcoded service addresses and one MongoDB per service. None of these
changes the RE2-OB graph (its KG, candidates and report regenerate byte for
byte).

7. **REST method identity.** A REST method is the callee's endpoint as its
   controller declares it, `"VERB /path/{var}"` (class prefix + method
   mapping). This is also the `http.route` that OpenTelemetry server spans
   carry, so a future S4 for REST uses the same identifier. `RpcMethod` nodes
   keep their label (`<Service>.<VERB /path>`); only Spring MVC controllers are
   parsed, so the four non-Java workloads expose no endpoints (nobody calls
   them by method; the gateway reaches them at service level).
8. **REST client calls (S2).** The URL argument is evaluated on the AST:
   literals and `+` concatenation, identifiers bound in the enclosing method or
   class (one alternative per reaching assignment, so `travel`/`travel2`
   branches give two candidates); a non-constant part matches only a path
   variable. A resolved host whose path matches no endpoint (TT `RebookService`
   posts to a DELETE-only path) is a service-level `DEPENDS_ON` candidate, not a
   method edge.
9. **Service configuration files are S1.** Train Ticket keeps no addresses in
   the k8s manifests: datastore hosts are in each `application.yml`, gateway
   routes in `ts-ui-dashboard/nginx.conf`. Both are deployment configuration
   shipped in the image, declared per system in the profile. Commented-out
   entries are not data.
10. **Datastore identity with several instances of one engine (S2).** R-USES
    as written drops a driver whose engine has more than one deployed instance
    (21 MongoDB pods in TT). The identity is taken, in order, from a datastore
    host written as a string literal in the same file, or from the single
    datastore of that engine that the service's own S1 configuration names;
    otherwise the candidate is dropped as ambiguous. The S2 evidence then
    confirms the code really uses the store (e.g. the commented-out
    `ts-preserve-mongo` gets no edge); its identity rests on S1, recorded in the
    evidence detail.
11. **No S4 for RE2-TT.** `build --no-s4`, and `validate` without
    `--observed-all`: the reference is the manual annotation only, K11 is
    vacuous, drift and the observed-calls pin check are not applicable. Every
    TT `CALLS` edge therefore rests on S2 alone (`medium`).

## Open points for the author (RE2-TT)

1. **S4 for RE2-TT.** Spec 008 puts all of RE2-TT in the test split, so the
   OB recipe (normal window of dev-split cases) does not exist for TT. Options:
   (a) no S4 for TT (current state): the TT KG is static, every CALLS edge is
   `medium`, and TT cannot test whether traces add edges; cleanest leakage
   story. (b) S4 from the normal window (before `inject_time`) of the test
   cases, aggregated without case names as for OB: the window precedes the
   injection, so it carries no label, but it is still test-split data feeding
   a KG used on those same cases, which the spec's split discipline forbids as
   written; needs an explicit amendment and a leakage argument. (c) Move a few
   RE2-TT cases (e.g. one rep) to a TT dev split: gives a clean S4 and a TT
   tuning set, but shrinks the TT test set (90 -> 60) and changes spec 008's
   preregistered split. (d) S4 from a separate, self-collected normal run of TT
   v0.1.0 (no faults): no leakage at all, but a deployment that is not
   RCAEval's (instrumentation, load, manifests differ) and costs a cluster run.
2. **OWNS_DB for one-store-per-service datastores.** The rules give `OWNS_DB`
   only on DDL or a scoped chart block; TT has neither for MongoDB, so only
   `TsVoucherService -> TsVoucherMysql` (DDL in `server.py`) is owned and the
   21 Mongo edges carry `owner_unknown`. The annotation guide defines the owner
   as "the only workload configured to use it", so the reference has 22
   `OWNS_DB` and the datastore F1 is 0.687. Options: (a) keep the rule and the
   gap (honest, documented); (b) add an S1 owner signal "dedicated datastore
   workload named by exactly one service's configuration" (closes the gap, but
   it is derived from the same configuration as `USES_DB`, which K7 forbids in
   spirit); (c) change the guide so annotators mark `OWNS_DB` only with owner
   evidence (schema/DDL), aligning reference and rule.
3. **Four deployed but unused datastores** (`ts-food-mysql`,
   `ts-notification-mongo`, `ts-preserve-mongo`, `ts-preserve-other-mongo`):
   RCAEval ran them, no v0.1.0 code or config names them. They are not KG nodes
   (no edge could connect them; K4). Their metrics exist in RE2-TT; decide
   whether the agent must know they exist (e.g. as isolated `Database` nodes
   with a flag, which needs a K4 exception).
4. **Blind second annotation.** `tt.yaml` (A1) was written by the agent that
   extended the extractors, with a grep method different from the extractor's
   AST but the same endpoint-matching semantics; method-level agreement
   between A1 and the KG is therefore not independent evidence. A blind A2
   (`tt_a2.yaml`, from the code only, guide `ANNOTATION_GUIDE_TT.md`) and the
   author's `tt_human.yaml` are pending.
