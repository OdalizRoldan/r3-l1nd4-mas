# Extraction rules of the v2 KG (spec 007 FR8, plan section 3, RDS-034)

This is the published rules table. Every KG edge carries the id of the rule
that admitted it (`rule`), the sources that support it (`sources`), and a
rule-based `confidence`. Code: `agent_v2/kg/fusion.py`.

## Sources

| Id | Source | Method | Produces |
|---|---|---|---|
| S1 | config | k8s manifests: env var values that are `host:port` or URLs whose host is a k8s Service; service configuration files declared in the profile (`config_files`: Spring `application.yml` host keys, nginx `proxy_pass`) | service-level `DEPENDS_ON`, `USES_DB` candidates; deployed workload list |
| S2 | code | tree-sitter AST of every source file of the service (Go, Python, C#, Java, JavaScript grammars): generated client stub constructors and the methods called on them (chained or through a bound name); datastore driver invocations/types; REST client invocations (profile `rest_client`) whose URL argument, evaluated on the AST, names a workload host and a path of one of its S3 endpoints | method-level `CALLS`, `USES_DB` candidates; service-level `DEPENDS_ON` for a REST call whose path matches no endpoint |
| S3 | contract | tree-sitter AST of `.proto` files (gRPC), or of Spring MVC controllers (REST, profile `contract.kind: spring_mvc`): class `@RequestMapping` prefix + method `@Get/Post/Put/Delete/PatchMapping` | `RpcMethod` nodes, `EXPOSES` |
| S4 | observed | RCAEval traces, normal window only (span start < inject_time), dev split only | `CALLS{method}`; `DEPENDS_ON` for cross-service links without a method |
| S5 | curated | YAML with mandatory `justification`, `reference`, `author` | any edge |

## Rules

| Rule | Edge | Required evidence | Ambiguity resolution |
|---|---|---|---|
| R-CALL-M | `CALLS{method}` | S2 invocation of that method on a stub of the callee's proto service, or S2 REST call whose (verb, path) matches exactly one endpoint of the callee (most specific match, as Spring routes), or S4 span naming that method | none: without it, R-DEP |
| R-DEP | `DEPENDS_ON` | S1 configured target, or S2 REST call to a workload host with no matching endpoint, or S4 cross-service link without a method; only when the pair has no `CALLS` edge | kept service-level |
| R-USES | `USES_DB` | S1 connection config pointing at a deployed datastore, or S2 driver use whose engine resolves to exactly one deployed datastore | engine not deployed or ambiguous: dropped and logged |
| R-EXP | `EXPOSES` | S3 contract rpc of a proto service mapped to a deployed workload, or S3 controller endpoint of a deployed workload | none |
| R-CUR | any | S5 entry with justification | logged in the curated file |

There is no `OWNS_DB` relation in v2 (dropped on 2026-12-10, see the last section).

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
- `flags`: `method_not_in_contract`.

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

## Decisions on RE2-TT (author, 2026-12-03)

The four open points raised when the TT KG was built were decided by the author
on 2026-12-03. The options considered are kept in the git history of this file
(commit 0d67890).

1. **No S4 for RE2-TT** (option a). All of RE2-TT is in the test split; the
   normal window of test cases (b) would feed test data into a KG used on those
   cases, and (c)/(d) change the preregistered split or need a cluster run.
   Without S4 the static KG already reaches F1 = 1.000 on service pairs and
   methods against the annotators. Consequence: every TT CALLS edge rests on S2
   (confidence `medium`) and TT cannot test whether traces add edges.
2. **OWNS_DB rule unchanged** (option a). `OWNS_DB` still needs owner evidence
   (DDL or a scoped chart block; K7); the annotators' "only configured
   workload" criterion is not changed after seeing the results. The gap is
   reported, not closed: the validator splits the datastore level by relation
   (USES_DB 22/22; OWNS_DB 1 of 22, the voucher MySQL with DDL), and the thesis
   explains it as a difference of definition, not an extraction error.
3. **Unused datastores stay out of the KG.** `ts-food-mysql`,
   `ts-notification-mongo`, `ts-preserve-mongo` and `ts-preserve-other-mongo`
   are deployed but named by no code or configuration; they would be dangling
   nodes (K4). They are reported as deployment-vs-code drift. No RE2-TT fault
   targets them.
4. **Unreachable calls are excluded from the reference.** The blind A2 found
   three calls to `TsNotificationService` whose only call sites are commented
   out; adjudicated `exclude` (corrects A1) in
   `validator/reference/tt_annotator_adjudication.yaml`. S2 is not changed: it
   extracts call sites, not reachability, so these three edges stay in the KG
   and are reported as false positives, a known limit of static extraction.
   The author's `tt_human.yaml` is still pending.

## OWNS_DB dropped (author decision, 2026-12-10)

The relation `OWNS_DB` is removed from the v2 KG, the extractors, the validator
and the annotation guides. Reason (second E0 review, section 5): the annotation
guides defined an owner as "the only workload configured to use the datastore",
while the rule (FR8) required declared-owner evidence (DDL or a scoped chart
block). The two definitions disagreed, so TT recall at that level was 1 of 22
and measured conformity to a definition, not extraction quality; no tool or arm
of the evaluation reads ownership, so it produced no result cell. Effects:

- rule R-OWNS, the S1 chart-owner and S2 DDL candidates, the `owner_unknown` /
  `owner_ambiguous` flags and checks K3 and K7 are gone (the other check ids
  keep their numbers); refinement 3 and RE2-TT decision 2 above are superseded;
- the KGs lose one edge each: OB 38 -> 37 (`CartService -> RedisCart`), TT
  455 -> 454 (`TsVoucherService -> TsVoucherMysql`);
- the datastore level is `USES_DB` only. Annotation files are not edited:
  their `OWNS_DB` items are ignored when they are read. TT datastore F1 goes
  from 0.687 to 1.000 because the level no longer mixes the two definitions.

## Refinements made while building RE2-SS (2026-12-18), pending author review

Sock Shop (`config/v2/profiles/ss_upstream.yaml`, spec 008 RCE-040) is poly-repo,
mixes Node.js, Go and Java, talks REST plus one message queue, and has no traces in
RE2-SS. The OB and TT KGs regenerate byte for byte with every change below (checked by
rebuilding both from their pinned checkouts).

12. **Poly-repo source pin.** `source.repo/commit` is the deployment repository;
    `source.service_repos` pins one repository per service (dir, repo, tag, full
    commit), checked out side by side under one source root. Each service is pinned at
    the image tag its manifests deploy, which is also the last tag of its repository.
13. **More REST route parsers (S3).** Contract kind `rest` runs the parsers listed in
    the profile: Spring MVC (as TT), Spring Data REST (an exported
    `@RepositoryRestResource` interface gets the framework's default collection, item
    and search resources) and gorilla/mux in Go (`Methods(V).Path(p)`; a
    `PathPrefix(p)` route is written `"V p/**"` and matches any client path under
    `p`; at equal literal count an exact route wins). Path variables with a regex are
    written by name (`{id:.*}` -> `{id}`).
14. **Node.js REST clients (S2).** `request(url|options, cb)`, `request.get(...)` and
    profile-declared wrappers (`helpers.simpleHttpRequest`). The URL is evaluated on
    the AST across `require`d relative modules (`module.exports = {...}`) and
    `util.format`; an alternative with an optional domain suffix
    (`http://carts.<unknown>/...` next to `http://carts/...`) is the same host and is
    dropped. A host followed directly by an unknown part (`"http://catalogue" +
    req.url`) is not resolved (the unknown part could change the host) and is logged.
15. **Spring `.properties` files are S1** (`config_files` kind `spring_properties`),
    as `application.yml` is for TT; a placeholder with a default
    (`${db:carts-db}`) takes the default, since the manifests define no override.
16. **k8s selector label from the profile** (`k8s.selector_label`, default `app`):
    Sock Shop Services select by `name`.
17. **Message broker as a datastore.** RabbitMQ is a separately deployed stateful
    workload reached through a client library, so it is a `:Database` node (engine
    `rabbitmq`) with `USES_DB` from the services that publish to it or consume from it
    (`RabbitTemplate`, `CachingConnectionFactory`, `spring.rabbitmq.host`). The
    asynchronous producer -> consumer link through the queue is not a service edge.
    This matches L0, which already classifies the `rabbitmq` metric entity as a
    datastore. Alternative if rejected: a `:MessageBroker` label, or service-level
    `DEPENDS_ON` producer -> consumer.
18. **Load generator outside the KG.** RCAEval runs its own `loadgenerator` pod, which
    is in no pinned repository; with no source and no configuration it would be a
    dangling node (K4). It is declared in the profile (`deployment_extra_workloads`)
    and the deployment-conformance check reports it separately.
19. **Curated hypermedia and helper-built calls (S5, proposed).** `orders` calls
    `payment` and `shipping` through URIs built by a helper class
    (`OrdersConfigurationProperties.ServiceUri`) and calls `user` and `carts` through
    links received in the request body. S2 records the six call sites as unresolved;
    six S5 edges with file:line justifications are proposed in
    `ss_upstream.curated.yaml`, approved by the author on 2026-12-23. Without them the KG
    has 73 edges and L3 fallback on RE2-SS has no caller of `payment`, `shipping` or
    the `orders` -> `user`/`carts` links.
20. **No S4 and no trace part of the reference** (as RE2-TT): RE2-SS ships no traces.
    Until the author's `ss_human.yaml` exists, `validate` runs without `--reference`
    (structural checks only: K1-K10, deployment conformance, extractor logs and the
    text-sweep recall bound, `experiments/v2/kg_validation/ss_structural.{json,md}`).
