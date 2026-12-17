# RCAEval RE2 data schema (E0 inspection, RCE-002)

Date: 2026-11-30. Scope: RE2-OB (Online Boutique), RE2-SS (Sock Shop), RE2-TT
(Train Ticket), as extracted from the Zenodo archives listed in
`experiments/v2/data_manifest.json` into `data/rcaeval/full/<dataset>/`.
RE3 and RE1 were added on 2026-12-17 in section 8 (differences from RE2 only).
This report extends `experiments/v2/rcaeval_data_notes.md` (first look at
RE2-OB, 2026-11-25); where the two overlap, this one is the reference.

The question this report must answer (spec 008, RCE-002 done criterion) is
**which dependencies are untraced per system**. The answer is in section 6.

## 1. Method

- Data is untrusted. Every script ran with `python -I` from a scratch directory
  outside the repository and outside `data/`; no code from the archives was run.
  No RCAEval method was run.
- Cheap checks over **all 270 cases**: file inventory, CSV headers of every
  file, `inject_time.txt`, pod lists (`pod-node-*.csv`), row count and time
  range of `metrics.csv`, first and last span of `traces.csv`, every
  `tracets_err.csv` (whether any bin is non-zero).
- Full reads (chunked, `usecols`, one case at a time) of a **sample of 19
  cases**: one per fault type per system, rotating root-cause service and rep,
  plus the smallest and the largest trace files.

| system | sampled cases |
|---|---|
| RE2-OB | checkoutservice_cpu/1, currencyservice_mem/2, emailservice_disk/3, productcatalogservice_delay/1, recommendationservice_loss/2, checkoutservice_socket/3 (+ checkoutservice_cpu/2 and checkoutservice_mem/2 for coverage only) |
| RE2-SS | carts_cpu/1, catalogue_mem/2, orders_disk/1, payment_delay/3, user_loss/1, user_socket/2 |
| RE2-TT | ts-auth-service_cpu/1, ts-order-service_mem/1, ts-travel-service_disk/2, ts-order-service_delay/2, ts-travel-service_loss/2, ts-train-service_socket/2, ts-route-service_socket/1 (largest, 233 MB) |

On each sampled trace file: span count per `serviceName`, every distinct
(`serviceName`, `operationName`, `methodName`), status codes, duration
statistics, parent links (cross-service parent -> child pairs, roots, orphans),
and a regex search for datastore operations (redis, mongo, mysql, postgres,
jdbc, sql, Repository, rabbit, amqp, cache). Two TT cases were also checked
span by span for HTTP client spans that have no child span.

## 2. Layout and sizes

All three systems: `RE2-<SYS>/<service>_<fault>/<rep>/`, 5 root-cause services
x 6 faults (cpu, mem, disk, delay, loss, socket) x 3 reps = 90 cases. Only the
numeric rep folders are cases.

| | RE2-OB | RE2-SS | RE2-TT |
|---|---|---|---|
| zip (bytes) | 1,191,025,569 | 245,629,018 | 2,801,345,134 |
| extracted | 8.1 GB | 2.2 GB | 22 GB |
| root-cause services | checkoutservice, currencyservice, emailservice, productcatalogservice, recommendationservice | carts, catalogue, orders, payment, user | ts-auth-service, ts-order-service, ts-route-service, ts-train-service, ts-travel-service |
| inject_time range (unix s) | 1705340542 .. 1708489141 | 1705596179 .. 1705848483 | 1705918105 .. 1708817505 |
| traces.csv per case | 70 MB mean (36.5 - 75.4) | absent | 114 MB mean (18.8 - 233.4) |
| logs.csv per case | 17.1 MB (9.9 - 24.5) | 17.8 MB (10.7 - 25.2) | 112 MB (13.7 - 202.3) |
| metrics.csv per case | 6.8 MB, 402-462 columns | 6.7 MB, 434-453 columns | 26.6 MB, 1510-1582 columns |
| simple_metrics.csv per case | 1.2 MB, 70-78 columns | 1.2 MB, 75-83 columns | 6.2 MB, 341-377 columns |

Totals by file type: OB traces 6.30 GB, logs 1.54 GB, metrics 0.61 GB; SS logs
1.60 GB, metrics 0.61 GB; TT traces 10.29 GB, logs 10.06 GB, metrics 2.40 GB,
simple_metrics 0.55 GB. The remaining files are below 0.1 MB each.

### Files per case

| file | OB | SS | TT | content |
|---|---|---|---|---|
| `inject_time.txt` | 90 | 90 | 90 | failure start, unix seconds |
| `metrics.csv` | 90 | 90 | 90 | raw time series, 1 s step |
| `simple_metrics.csv` | 90 | 90 | 90 | subset of `metrics.csv`, renamed (section 3.2) |
| `logs.csv` | 90 | 90 | 90 | one row per log line |
| `logts.csv` | 90 | 90 | 90 | log lines per template, 15 s bins |
| `cluster_info.json` | 90 | 90 | 90 | log template id -> template and containers (Drain-style mining; not Kubernetes info) |
| `traces.csv` | 90 | **0** | 90 | one row per span |
| `tracets_lat.csv` | 90 | 0 | 90 | slow spans per operation, 15 s bins |
| `tracets_err.csv` | 90 | 0 | 90 | error spans per operation, 15 s bins |
| `pod-node-1.csv`, `pod-node-2.csv` | 90 | 90 | 90 | pod name -> GKE node, two snapshots |
| `metrics_postprocess.log` | 90 | 90 | 90 | preprocessing log (series with abnormal length) |

Extra, non-case content in RE2-OB only: `checkoutservice_cpu/multi-source-data/`
(same `inject_time` as rep 1, without `simple_metrics.csv`, `pod-node-*.csv`
and `metrics_postprocess.log`), `checkoutservice_cpu/multi-source-data.zip`, and
two `.DS_Store` files. RE2-SS and RE2-TT have no extra content.

The RCAEval README mentions `metrics.json`; none of the three RE2 archives has
it (they ship `metrics.csv`).

## 3. Columns and units

### 3.1 `metrics.csv`

- `time`: unix seconds (float-formatted `1708474641.0` in some OB cases), 1 s
  step, 1441 rows (720 s before `inject_time`, 720 s after) in 268 of 270 cases.
- Other columns: `<entity>_<metric>`. Entity and metric never contain `_`
  (entities use `-`), so splitting on the first `_` is safe.
- Metric families:
  - cAdvisor, per container: `container-cpu-{usage,system,user}-seconds-total`,
    `container-memory-{usage-bytes,working-set-bytes,rss,cache,swap,mapped-file,max-usage-bytes,failures-total}`,
    `container-spec-{cpu-quota,memory-limit-bytes}`, `container-sockets`,
    `container-fs-{reads,writes}-{total,bytes-total}`,
    `container-blkio-device-usage-total`,
    `container-network-{receive,transmit}-{bytes,packets,packets-dropped,errors}-total`.
  - Istio, per destination workload: `istio-request-total`, `istio-error-total`
    (only present when errors occurred, so the column count varies per case),
    `istio-latency-{50,90,95,99}`, `istio-bytes-{50,90,95,99}`. No
    source/destination pair is encoded: Istio metrics give no edges.
  - node-exporter, per GKE node: `gke-...-<node>_node-{cpu-seconds-total,memory-*,disk-*,network-*}`.
    Node names change between cases (node pools were recreated), which is the
    main reason the column count varies.
- Units: the `-total` counters are **not monotonic** in the files, so they were
  already converted to rates by RCAEval's preprocessing; the scale is not
  documented (OB `frontend_container-cpu-usage-seconds-total` has median 6.5,
  which would be 6.5 cores if it were a raw per-second rate, so a percent-like
  scaling is likely). Memory is in bytes. Istio latency magnitudes
  (productcatalogservice p50 about 2e-3, frontend p50 about 0.18) are
  consistent with seconds. None of these units is stated in the data; treat
  them as relative signals.

Entities per system (cAdvisor container names):

| system | application containers | datastores / middleware | other entities |
|---|---|---|---|
| OB | adservice, cartservice, checkoutservice, currencyservice, emailservice, frontend, paymentservice, productcatalogservice, recommendationservice, shippingservice | `redis` (container of deployment `redis-cart`) | `loadgenerator` (network metrics only), `frontend-external` (Istio only), occasionally `istio-init`, `frontend-check`, `PassthroughCluster`, `InboundPassthroughClusterIpv4` |
| SS | carts, catalogue, front-end, orders, payment, queue-master, shipping, user | `carts-db`, `catalogue-db`, `orders-db`, `user-db`, `session-db`, `rabbitmq`, `rabbitmq-exporter` | `loadgenerator` (network only), occasionally `istio-init` |
| TT | 42 `ts-*-service` plus `ts-ui-dashboard` | 24 `ts-*-mongo`, `ts-food-mysql`, `ts-voucher-mysql` | occasionally `istio-init` |

Naming conventions and quirks:

- Datastore suffixes: SS `-db` (carts-db, catalogue-db, orders-db, user-db,
  session-db); TT `-mongo` and `-mysql`; OB has no suffix (`redis`, deployment
  `redis-cart`).
- **Network metrics are keyed by the pod-name prefix before the first `-`, not
  by container.** OB is unaffected (no dashes in service names; `redis-cart`
  -> `redis`). SS has `front`, `queue`, `session`, and one `carts`, `catalogue`,
  `orders`, `user` each: the service and its `-db` share one series (which pod
  it represents is not recoverable). The SS `-db` containers and
  `rabbitmq-exporter` have no network series of their own. **TT has a single
  `ts_container-network-*` series for all 68 pods**: per-service network
  metrics do not exist in RE2-TT.
- Istio metrics exist only for workloads that receive mesh traffic: OB 10
  services plus `frontend-external` (not `redis`); SS 7 services (carts,
  catalogue, front-end, orders, payment, shipping, user; not queue-master nor
  any `-db`/rabbitmq); TT 28 services (the ones exercised by the workload).
- `container-blkio-device-usage-total` and `container-fs-*` exist only for a
  subset of containers (OB: adservice, emailservice, recommendationservice,
  redis; SS: the `-db` containers, queue-master, rabbitmq; TT: all).

### 3.2 `simple_metrics.csv`

Columns `time` plus `<entity>_<suffix>`, suffix in `cpu`, `mem`, `diskio`,
`socket`, `workload`, `error`, `latency-50`, `latency-90`. Verified on one OB
case: each column equals a `metrics.csv` column (median ratio 1.0):
`cpu` = `container-cpu-usage-seconds-total`, `mem` = memory usage bytes,
`socket` = `container-sockets`, `workload` = `istio-request-total`,
`latency-50/90` = `istio-latency-50/90`, `diskio` =
`container-blkio-device-usage-total`. Same time axis as `metrics.csv`.
RCAEval's SLI for RE2 is `frontend_latency` (OB), `front-end_latency` (SS),
`ts-ui-dashboard_latency` (TT), derived from `_latency-90`.

### 3.3 `logs.csv`

- Columns: `time, timestamp, container_name, message, level, req_path, error`;
  24 RE2-OB cases (all rep 1 except checkoutservice_{delay,socket},
  currencyservice_{cpu,delay}, emailservice_{delay,socket}) and the
  `multi-source-data` folder add `cluster_id, log_template`.
- `time`: `HH:MM`, UTC, minute resolution. `timestamp`: unix **nanoseconds**
  (19 digits in every sampled row).
- `level`, `req_path`, `error` are filled only in OB (`info`, `debug`, `INFO`,
  `warning`, empty); empty in every sampled SS and TT row.
- Line formats are heterogeneous: Go logfmt (SS catalogue, user, payment), Java
  Spring (SS orders, carts, queue-master; all TT services), nginx access log
  (TT ts-ui-dashboard; local time `+0800`), MongoDB JSON (TT `*-mongo`, SS
  carts-db), Redis (OB `redis`, SS session-db).

### 3.4 `traces.csv` (OB and TT only)

- Columns: `time, traceID, spanID, serviceName, methodName, operationName,
  startTimeMillis, startTime, duration, statusCode, parentSpanID`.
- `time`: `HH:MM` UTC. `startTimeMillis`: unix ms. `startTime`: unix
  **microseconds** (`startTime // 1000 == startTimeMillis` for every sampled
  span). `duration`: **microseconds** (OB productcatalogservice median 11-13,
  TT ts-station-service median 804; RCAEval's own code also treats it as us).
- `parentSpanID` empty for roots. Orphans (parent id not in the file) are rare:
  0 - 180 per OB case, 0 - 1,536 per TT case.
- `methodName`: filled in OB (gRPC method, e.g. `Convert`); **always empty in
  TT**.
- `statusCode`: OB `0.0`, empty (HTTP root spans), `4.0`, `14.0` (gRPC
  DEADLINE_EXCEEDED, UNAVAILABLE). **TT: empty for every span** in the 7
  sampled files, and `tracets_err.csv` is all zeros in **all 90 TT cases**
  (20 of 90 OB cases have non-zero bins). RE2-TT carries no trace error signal.
- Span volume: OB 365k - 410k spans per full case; TT 123k - 1.54M (driven by
  `ts-station-service`, 20k - 1.06M spans).

### 3.5 Derived files

`logts.csv`, `tracets_lat.csv`, `tracets_err.csv`: `time` in unix seconds,
15 s bins aligned to the epoch (97 rows for a full window). Columns:
`<container>_<template id>` (logts) and `<serviceName>_<methodName or
operationName>` (tracets). Per the docstring of RCAEval 1.12.3
`RCAEval/convert/derive.py`, `tracets_lat` counts spans slower than mean + 3 sd
of the pre-failure spans of that operation, and the released `tracets_err`
summed status codes rather than counting error spans. OB tracets always have 17
operation columns (including noise operations `traceservice_Export` and
`health_Check`); TT has 77 - 168.

## 4. Service naming per system

| | OB | SS | TT |
|---|---|---|---|
| case directory | `checkoutservice` | `carts` | `ts-auth-service` |
| metrics / logs / pods | `checkoutservice`; front end is `frontend` | `carts`; front end is `front-end` | `ts-auth-service`; gateway is `ts-ui-dashboard` |
| traces `serviceName` | same as metrics, **except `frontendservice`** for the front end | n/a | identical to metrics |
| trace operation names | client `hipstershop.<Svc>/<Method>`; server `grpc.hipstershop.<Svc>/<Method>` or `/hipstershop.<Svc>/<Method>`; root `frontend` | n/a | server `<VERB> /api/v1/<path>`; HTTP client bare `GET`/`POST`; DB `XRepository.method` and `find|update|getMore|killCursors <db>.<collection>` |
| tracets columns | `<svc>_<method>`, front end `frontendservice_frontend` | n/a | `<svc>_<operation>` with spaces and `/` replaced, e.g. `ts-station-service_find-ts.station` |

## 5. Time windows and anomalous cases

- 268 of 270 cases have 720 s before and 720 s after `inject_time` in
  `metrics.csv`; traces and logs cover the same window.
- **RE2-OB checkoutservice_cpu/2**: `metrics.csv` has 1186 rows, of which 256
  have an empty `time` (and mostly empty values); timed rows cover -720 s to
  +209 s. Traces stop at +38 s, logs at +172 s, tracets at +24 s. Effectively
  no post-failure trace data. Smallest OB trace file (36.5 MB).
- **RE2-OB checkoutservice_mem/2**: `metrics.csv` 1262 rows, 258 with empty
  `time`; timed rows -720 s to +283 s; traces stop at about +431 s.
- **RE2-OB emailservice_disk/3**: metrics complete, but traces and logs stop
  at +590 s (88 tracets bins instead of 97).
- **RE2-TT reduced workload**: 12 cases have 18.8 - 25.4 MB traces with **no
  ts-seat-service and no ts-preserve-service spans at all** (20 - 21 services
  emit spans instead of 27): ts-order-service_{delay,disk,loss}/{2,3},
  ts-order-service_socket/2, ts-route-service_cpu/{2,3},
  ts-travel-service_disk/{2,3}, ts-travel-service_socket/1. Two more
  (ts-route-service_disk/2, ts-train-service_socket/1) have a partial workload
  (seat spans at 20 - 40 % of normal). The time window is complete in all of
  them, so this is a load-generator difference, not truncation. In those cases
  the booking path (preserve -> seat, security, contacts, user, assurance) is
  absent from traces, not just untraced.
- RE2-TT ts-order-service_delay/1 (traces end about +430 s) and
  ts-order-service_cpu/3 (about +633 s) were flagged by a last-line check
  only; not confirmed with a full read.
- `metrics_postprocess.log` warns about series one or two samples short in most
  cases (padded by preprocessing).
- **Update 2026-12-01 (RCE-003).** The registry now flags these cases with the
  deterministic rule of spec 008 plan section 2.1 (`agent_v2/data/quality.py`,
  column `quality_flag` of `cases.csv`). It reproduces the three truncated
  RE2-OB cases and the 12 reduced-workload RE2-TT cases above, and confirms two
  more truncated RE2-TT cases: ts-order-service_delay/1 (logs and tracets end at
  +425 s; logs.csv ends at +429 s) and ts-train-service_socket/1 (logs.csv
  starts at +123 s, so no pre-failure log baseline; tracets end at +563 s).
  ts-order-service_cpu/3 (tracets end at +624 s) is within the 600 s margin
  and stays `ok`. Author's decision (2026-12-01): all 17 flagged cases (5
  truncated, 12 reduced workload) stay in the main analysis and are also
  analysed separately; the two extra RE2-TT truncated cases are confirmed.
  The 600 s margin is the rule's single parameter, chosen to catch the three
  RE2-OB cases above. The two partial-workload cases keep the full set of span
  services and are `ok` (ts-train-service_socket/1 is `truncated` anyway).

## 6. Untraced dependencies per system (RCE-002 answer)

"Untraced" means: the dependency exists in the deployed system (pods, metrics,
logs) but no span links its two ends. Three degrees are distinguished:
**invisible** (no span on either side), **half-traced** (the caller emits a
client span, but the callee emits nothing, so its identity comes from the span
name or a naming convention), **traced** (client span and child server span).

### 6.1 RE2-OB (Online Boutique, gRPC, OpenTelemetry)

Services emitting spans (identical in all sampled cases): frontend
(`frontendservice`), productcatalogservice, currencyservice,
recommendationservice, checkoutservice, emailservice, paymentservice.

| dependency | status | evidence available |
|---|---|---|
| frontend -> productcatalog, currency, recommendation, checkout; recommendation -> productcatalog; checkout -> currency, productcatalog, payment, email | traced (9 pairs, parent -> child, every sampled case) | traces, logs, metrics |
| frontend -> cartservice (GetCart, AddItem), shippingservice (GetQuote), adservice (GetAds); checkout -> cartservice (GetCart, EmptyCart), shippingservice (GetQuote, ShipOrder) | **half-traced**: cartservice, shippingservice and adservice emit no spans; the edge is only the caller's client span `hipstershop.<Svc>/<Method>` | caller client spans; callee logs and metrics (incl. Istio) |
| cartservice -> redis-cart (`redis`) | **invisible**: no span or operation mentions Redis | `redis_*` cAdvisor metrics (no Istio), 20 - 25 Redis persistence log lines per case |
| loadgenerator -> frontend | invisible as an edge; shows up as frontend root spans | `loadgenerator_container-network-*` only (no logs) |
| frontend-external (ingress) -> frontend | invisible | Istio request/error metrics only |

Not observed at all in RE2-OB (so neither traced nor untraced in the data):
frontend -> cartservice EmptyCart. RCAEval runs upstream Online Boutique: no
PostgreSQL, unlike the frozen v1 fork.

### 6.2 RE2-SS (Sock Shop)

**No traces in any of the 90 cases** (`traces.csv`, `tracets_lat.csv`,
`tracets_err.csv` absent). Every dependency is untraced. What the data does
show:

- Components (pods): front-end, catalogue, carts, orders, payment, shipping,
  user, queue-master; datastores carts-db, catalogue-db, orders-db, user-db,
  session-db; rabbitmq (+ rabbitmq-exporter); loadgenerator.
- Expected edges, from the upstream Sock Shop design (not verifiable in this
  data, to be fixed by the manual KG annotation of RCE-040): front-end ->
  catalogue, carts, orders, user and session-db; orders -> carts, user, payment, shipping, orders-db; carts ->
  carts-db; catalogue -> catalogue-db; user -> user-db; shipping -> rabbitmq ->
  queue-master.
- Edge evidence in the data is indirect only: front-end access lines name
  request paths (`GET /catalogue 200 ...`), shipping logs `Adding shipment to
  queue...` and queue-master `Received shipment task`, Istio metrics on the 7
  HTTP services (per service, no pairs). Datastores appear in cAdvisor metrics
  and sparse logs (carts-db and orders-db MongoDB, session-db Redis;
  catalogue-db and user-db produced no or almost no log lines in the sample).
- Java services carry Spring Sleuth trace ids in their log lines
  (`[orders,<traceId>,<spanId>,false]`) and carts logs
  `Dropped N spans due to UnknownHostException(zipkin)`: the services were
  instrumented, but no collector existed, so trace context survives only
  inside log text for some services.
- Per-container network metrics cannot separate a service from its `-db`
  (section 3.1).

### 6.3 RE2-TT (Train Ticket, HTTP, Java agent)

68 pods: 42 `ts-*-service` + ts-ui-dashboard, 24 `ts-*-mongo`, 2 `ts-*-mysql`.
27 services emit spans in full-workload cases (20 - 21 in the reduced ones).

| dependency | status | evidence available |
|---|---|---|
| service -> service HTTP calls (55 distinct pairs in full-workload cases, 20 - 21 in reduced ones) | traced: the caller emits a bare `GET`/`POST` client span and the callee a child server span `<VERB> /api/v1/...`; in two cases checked span by span, 0 of 28,623 and 0 of 150,476 client spans lacked a child | traces, logs, metrics |
| loadgenerator -> ts-ui-dashboard -> entry services (ts-auth-service login, ts-travel(2)-service trips/left, ts-admin-basic-info-service, ts-admin-travel-service, ts-food-service, ts-order-service, ts-order-other-service, ts-inside-payment-service, ts-consign-service, ts-assurance-service, ...) | **invisible**: ts-ui-dashboard (nginx gateway) emits no spans; entry services' server spans are trace roots | nginx access lines in ts-ui-dashboard logs (method + path, which names the target service), ts-ui-dashboard Istio metrics |
| service -> own MongoDB (20 services: assurance, auth, config, consign, consign-price, contacts, food, food-map, inside-payment, order, order-other, payment, price, route, security, station, train, travel, travel2, user) | **half-traced**: leaf client spans `find|update|getMore|killCursors <db>.<collection>` emitted by the caller (parent: a `XRepository.method` span of the same service). No span has a mongo `serviceName`. The database is `ts` for all but ts-auth-service (`ts-auth-mongo.user`) and ts-user-service (`ts-user-mongo.user`), so the target instance comes from the naming convention ts-X-service -> ts-X-mongo, not from the span. Collection names collide across instances (`ts.orders`: order and order-other; `ts.trip`: travel and travel2; `ts.payment`: payment and inside-payment) | caller DB spans; mongo cAdvisor metrics (no Istio); about 24 WiredTiger checkpoint log lines per mongo per case |
| ts-notification-mongo, ts-ticket-office-mongo, ts-preserve-mongo, ts-preserve-other-mongo | no DB span in any sampled case (owners untraced or never touch their DB) | metrics and checkpoint logs only |
| ts-voucher-service -> ts-voucher-mysql; ts-food-mysql | **invisible**: no SQL span anywhere, no log line from either MySQL, and ts-voucher-service has no spans and no logs. ts-food-service uses MongoDB (`ts.foodorder`) in traces | cAdvisor metrics only |
| 14 services with no spans and no logs: ts-admin-order, ts-admin-route, ts-admin-user, ts-avatar, ts-cancel, ts-execute, ts-news, ts-notification, ts-rebook, ts-route-plan, ts-ticket-office, ts-travel-plan, ts-verification-code, ts-voucher (`-service`) | idle under this workload, not hidden callees: no traced client span points to them (no client span without a child) | cAdvisor metrics only |

Two caveats: TT spans have no status code (no trace error signal at all), and
12 cases lack the booking path in traces because of the reduced workload
(section 5).

### 6.4 Summary

| | traced service -> service | half-traced | invisible |
|---|---|---|---|
| OB | 9 pairs among 7 instrumented services | calls into cartservice, shippingservice, adservice (5 caller -> callee pairs) | cartservice -> Redis; loadgenerator / ingress -> frontend |
| SS | none (no traces) | none | all dependencies, including the 5 datastores and RabbitMQ |
| TT | 55 pairs among 27 services (full workload) | service -> own MongoDB, 20 instances, target inferred by name | gateway hop (ui-dashboard -> entry services); both MySQL instances; 4 MongoDB instances; 14 idle services |

Implications for E0/E1 (input to H2 tags and the KG reference, RCE-003/005):
the H2 "untraced dependency" tag is well defined for OB (cart/shipping/ad
callees, Redis) and TT (gateway, MongoDB target identity, MySQL); in SS every
case is untraced by construction, which is why RCE-040 uses a manual reference
and the L3 declared-topology fallback. A topology reference built from traces
must use the caller client-span names (OB) or the naming convention (TT
MongoDB) to recover half-traced edges.

## 7. Not verified

- Units of the rate-converted cAdvisor counters and of Istio latency (no
  documentation in the archives; magnitudes only).
- Sock Shop edges listed in 6.2 come from the upstream design, not from this
  data. Datastore technology of catalogue-db (MySQL) and user-db (MongoDB) is
  from upstream; the sample had no log lines that would confirm it.
- Trace content was read fully for 6 OB and 7 TT cases; claims about all 90
  cases rest on headers, file sizes, first/last rows, all `tracets_err.csv`
  files, and a `grep` count of seat/preserve spans in the 32 TT trace files
  under 100 MB.
- The "idle, not hidden" reading of the 14 TT services without spans is
  backed by the client-span check on two cases (one reduced, one full
  workload), not all 90.

## 8. RE3 and RE1 (added 2026-12-17, RCE-003)

Scope: RE3-OB/SS/TT and RE1-OB/SS/TT, extracted from the zips of
`data_manifest.json` (re-hashed on 2026-12-17, all match). Same method as
section 1: a throwaway `python -I` script outside the repository read, for
**every** case, the headers, the `time` range of the metrics file, the
`timestamp` range of `logs.csv`, and the `startTimeMillis` range, distinct
`serviceName` and `statusCode` values of `traces.csv` (full reads, csv module).
Trace content (parent links, operations) was not analysed.

### 8.1 Layout

| | RE3-OB | RE3-SS | RE3-TT | RE1-OB | RE1-SS | RE1-TT |
|---|---|---|---|---|---|---|
| cases | 30 | 30 | 30 | 125 | 125 | 125 |
| case folders x reps | 10 x 3 | 6 x 3, 3 x 4 | 5 x 3, 3 x 4, plus `ts-route-service_f3_1` x 3 | 25 x 5 | 25 x 5 | 25 x 5 |
| root-cause services | adservice, cartservice, currencyservice, emailservice | carts, front-end, orders | ts-auth-service, ts-route-service | adservice, cartservice, checkoutservice, currencyservice, productcatalogservice | carts, catalogue, orders, payment, user | ts-auth, ts-order, ts-route, ts-train, ts-travel (`-service`) |
| faults | f1-f5 (not every service has every fault) | f1-f4 | f1-f4 | cpu, mem, disk, delay, loss | same | same |
| extracted | 1.4 GB | 0.9 GB | 2.1 GB | 0.17 GB | 0.49 GB | 1.8 GB |

RE3 fault labels are opaque (`f1`..`f5`, code-level faults per the RCAEval
paper); the archives do not say which code change each label is. RE3 cells are
unbalanced: RE3-OB has 5 faults on emailservice and 1 on cartservice and
currencyservice; RE3-SS carts has faults f1, f3, f4 with 4 reps each.
`ts-route-service_f3_1` is a second batch of `ts-route-service_f3` with its own
injection times; `agent_v2/data/rcaeval.py` numbers its reps 4-6
(`REPS_PER_BATCH = 3`). The two `ts-route-service_f3` batches therefore give 6
cases of one (service, fault) cell.

### 8.2 Files per case

| file | RE3-OB | RE3-SS | RE3-TT | RE1-OB | RE1-SS | RE1-TT |
|---|---|---|---|---|---|---|
| `inject_time.txt` | 30 | 30 | 30 | 125 | 125 | 125 |
| `metrics.csv`, `simple_metrics.csv`, `metrics_postprocess.log` | 30 | 30 | 30 | 0 | 0 | 0 |
| `logs.csv` | 30 | 30 | 30 | 0 | 0 | 0 |
| `traces.csv` | 30 | 13, **header only** | 30 | 0 | 0 | 0 |
| `metrics.png` | 30 | 30 | 0 | 0 | 0 | 0 |
| `root_cause.txt` | 0 | 8 | 0 | 0 | 0 | 0 |
| `data.csv` | 0 | 0 | 0 | 125 | 125 | 125 |
| `simple_data.csv` | 0 | 0 | 0 | 0 | 125 | 125 |

Differences from RE2:

- **No derived files in RE3**: no `logts.csv`, `tracets_lat.csv`,
  `tracets_err.csv`, `cluster_info.json`, `pod-node-*.csv`. Anything built on
  them (the RE2 quality rule; RCAEval methods that read `logts`/`tracets`)
  must derive them from the raw files first.
- **RE3-SS has no spans**: 13 cases ship a `traces.csv` with the RE2 header and
  zero rows; the other 17 ship none. Like RE2-SS, Sock Shop has no traces.
- **RE1 is metrics only**: `data.csv` (time + `<entity>_<metric>`) and, for SS
  and TT, `simple_data.csv`. No logs, no traces, no `metrics.csv`.
- `root_cause.txt` (RE3-SS, 8 cases: carts f1/f3 reps 1-2, front-end f1/f2
  reps 1-2) holds one log line of the faulty service (`time, timestamp,
  container, message, ...`): the only fine-grained (code-level) indicator in
  the archives. RE3-OB and RE3-TT have none. In front-end_f2 rep 2 the file
  is a copy of rep 1 (its timestamp falls in rep 1's window, not rep 2's).
  It contains the answer: it must never reach a model (same rule as the
  directory names, CE2).

### 8.3 Columns and windows

- `metrics.csv` (RE3): same `<entity>_<metric>` scheme as RE2; OB 389-522
  columns, SS 438-551, TT 1301-1377. Windows: OB and SS 1441 rows (720 s before
  and after `inject_time`, as RE2); **TT 1801 rows, 900 s before and after**.
- `logs.csv` (RE3, all systems): `time, timestamp, container_name, message,
  pod_name, node_name`. RE2's `level`, `req_path`, `error` (and the OB
  `cluster_id`, `log_template`) are gone; `pod_name` and `node_name` are new.
  `timestamp` is unix ns as in RE2.
- `traces.csv` (RE3-OB/TT): same 11 columns as RE2.
  - RE3-OB: 7 services emit spans in all 30 cases, the same set as RE2-OB,
    but **the front end is `frontend`, not `frontendservice`** (RE2). L0's
    alias `frontendservice -> frontend` (`agent_v2/evidence/entities.py`) is a
    no-op here. `statusCode` values `0`, empty, `2`, `4`, `9`, `12`, `13`,
    `14`: RE3-OB carries more gRPC error codes than RE2-OB. `methodName` empty
    in 4.8 % of spans.
  - RE3-TT: `statusCode` and `methodName` empty in every span (as RE2-TT).
    27 services emit spans in 27 cases; the three ts-auth-service rep-4 cases
    (f1, f2, f3) have 20-21 services (ts-seat, ts-preserve, ts-preserve-other,
    ts-security, ts-contacts, ts-user and in two cases ts-payment missing) and
    about half the spans and log lines: the same reduced-workload pattern as
    the 12 RE2-TT cases of section 5.
- RE1 `data.csv`: windows are per (system, fault), not 720/720 s, at a 1 s
  step. RE1-OB: cpu and mem 2100 s before and after `inject_time` (50 cases),
  delay, disk and loss 360/360 s (75); RE1-SS: 360/360 s (125); RE1-TT:
  480/480 s (99) and 360/360 s (25 disk cases). Six cases end early relative to
  their own window: RE1-OB checkoutservice_cpu/4 (+464 s of 2100),
  adservice_cpu/5 (+2092), productcatalogservice_cpu/4 (+2086); RE1-SS
  user_mem/1 (+246 of 360), catalogue_disk/3 (+286); RE1-TT
  ts-order-service_mem/3 (+367 of 480). RE1-OB `data.csv` has 51-60 columns
  and a few SS-looking entity prefixes (`carts`, `catalogue`, `front-end`,
  `orders`, `main`) next to the OB services; not investigated further (RE1 is
  classical baselines only).
- RE3 log and trace coverage: first and last line within 3 s of the window
  ends in every RE3 case.

### 8.4 Untraced dependencies (RCE-002 question) for RE3

The span-emitting service sets equal RE2's (OB: the same 7; TT: the same 27 in
full-workload cases), so section 6 applies to RE3-OB and RE3-TT for the
service sets; parent-child pairs were not recomputed on RE3. RE3-SS, like
RE2-SS, has no traces: every dependency is untraced. RE1 has no traces nor
logs.

### 8.5 Data-quality flag on RE3 and RE1

`agent_v2/data/quality.py` was extended (RCE-003, 2026-12-17) without changing
any RE2 result: when a derived file is absent the same rule reads the raw file
(`logs.csv` `timestamp`, `traces.csv` `startTimeMillis` and `serviceName`); a
raw file with a header and no rows counts as absent (RE3-SS traces); a case
with none of the files the rule reads is `unchecked` (all of RE1). Results are
in section 8.6 and in `cases.csv`.

### 8.6 Registry result (`cases.csv`, 2026-12-17)

735 cases: RE2 270 (rows, ids, splits and flags unchanged), RE3 90, RE1 375.
All RE3 and RE1 cases are `test` (split rule of plan section 2).

| | ok | truncated | reduced_workload | unchecked |
|---|---|---|---|---|
| RE3-OB | 30 | 0 | 0 | 0 |
| RE3-SS | 30 | 0 | 0 | 0 |
| RE3-TT | 27 | 0 | 3 | 0 |
| RE1-OB/SS/TT | 0 | 0 | 0 | 125 each |

The three reduced RE3-TT cases are ts-auth-service_f1/4, f2/4, f3/4 (20-21 of
the 27 usual span services). No RE3 case is truncated: every modality covers
at least 897 s (TT) or 719 s (OB, SS) on each side. RE3-SS can only be checked
on metrics and logs (no spans). RE1 is `unchecked`: the rule's 600 s margin
assumes RE2's 720 s half-window, and RE1 windows are 360-2100 s per (system,
fault), so a rule for RE1 needs an author decision (six RE1 cases end early
relative to their own window, section 8.3).
