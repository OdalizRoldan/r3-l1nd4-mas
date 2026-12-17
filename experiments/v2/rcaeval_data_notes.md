# RCAEval data notes (RE2-OB first look)

Date: 2026-11-25. Scope: factual inspection of the RCAEval RE2-OB traces, and a
first comparison of the service-level call graph they imply against the frozen v1
KG (`knowledge_graph/phase1_knowledge_graph.cypher`, tag `v1.0-online-boutique`).
No Memgraph was queried; no RCAEval code was installed or executed.

## 1. Acquisition and provenance

- Source: RCAEval README (github.com/phamquiluan/RCAEval). Three official mirrors:
  Hugging Face `phamquiluan/RCAEval` (Parquet, per-case download, "recommended"),
  Figshare article 31048672, and Zenodo record 14590730 (DOI 10.5281/zenodo.14590730;
  original CSV/JSON layout, one zip per system and suite).
- Per-system download is possible on Zenodo. Downloaded only `RE2-OB.zip`:
  1,191,025,569 bytes, md5 `b9e23f8842c404b396ffd2becff15de4` (matches the Zenodo
  API checksum). Path: `data/rcaeval/raw/RE2-OB.zip`. URL:
  `https://zenodo.org/api/records/14590730/files/RE2-OB.zip/content`.
- Other RE2 zips on Zenodo (not downloaded): RE2-TT 2,801,345,134 B, RE2-SS 245,629,018 B.
- The archive expands to about 8.66 GB (1214 entries). Partial extraction into
  `data/rcaeval/extracted/RE2-OB/`: `inject_time.txt` and `cluster_info.json` for
  every case, plus full folders for 5 cases (see section 3).
- One Train Ticket case was fetched from Hugging Face for the trace check:
  `data/rcaeval/sample_hf/re2tt_ts-auth-service_cpu_1/` (traces.parquet, 26.8 MB).
  Parquet was read with a separate venv at `data/rcaeval/venv` (pyarrow only).
- `data/` is excluded from git through `.git/info/exclude` (the line `data/`);
  `.gitignore` was not changed. All data is treated as untrusted and read with
  `python -I` from scripts kept outside the data directories.

## 2. Layout of RE2-OB

- Zenodo layout: `RE2-OB/<service>_<fault>/<rep>/`, 5 root-cause services
  (checkoutservice, currencyservice, emailservice, productcatalogservice,
  recommendationservice) x 6 faults (cpu, mem, disk, delay, loss, socket) x 3 reps
  = 90 cases. Hugging Face names the same cases `re2ob_<service>_<fault>_<rep>`.
- Note: cartservice, shippingservice, adservice, paymentservice and frontend are
  never the injected root cause in RE2-OB.
- Extra, non-case content: `checkoutservice_cpu/multi-source-data/` (a 91st
  folder with the same files, apparently a demo copy of rep 1),
  `checkoutservice_cpu/multi-source-data.zip`, and `.DS_Store` files. A loader must
  only accept the numeric rep folders.
- Files per case: `traces.csv`, `logs.csv`, `metrics.csv` (417 series),
  `simple_metrics.csv`, `inject_time.txt` (Unix seconds), `tracets_lat.csv` and
  `tracets_err.csv` (per-operation latency/error time series, 15 s bins),
  `logts.csv` (per-template log counts), `cluster_info.json` (log template
  clusters from Drain-style parsing, NOT Kubernetes info), `pod-node-{1,2}.csv`,
  `metrics_postprocess.log`. The README mentions `metrics.json`; the Zenodo RE2-OB
  zip has `metrics.csv` instead.
- Injection times range from 1705340542 (2024-01-15) to 1708489141 (2024-02-21).

### Columns

- `traces.csv`: `time, traceID, spanID, serviceName, methodName, operationName,
  startTimeMillis, startTime (us), duration (us), statusCode, parentSpanID`.
  `statusCode` is `0.0`, empty (HTTP root spans) or `14.0` (gRPC UNAVAILABLE, seen in
  loss and mem cases).
- `logs.csv`: `time, timestamp (ns), container_name, message, level, req_path,
  error, cluster_id, log_template`.
- `metrics.csv`: `time` + `<container>_<metric>` (cAdvisor-style, e.g.
  `redis_container-cpu-usage-seconds-total`), 1 s resolution, 1441 rows per case.
- Train Ticket (HF parquet) traces use the same span schema.

## 3. Time windows

Inspected cases: `checkoutservice_cpu/1`, `currencyservice_delay/1`,
`emailservice_loss/2`, `recommendationservice_socket/3`, `productcatalogservice_mem/1`.

| case | spans | pre-injection (s) | post-injection (s) |
|---|---|---|---|
| checkoutservice_cpu/1 | 391,997 | 720 | 719 |
| currencyservice_delay/1 | 383,583 | 720 | 719 |
| emailservice_loss/2 | 410,063 | 720 | 720 |
| recommendationservice_socket/3 | 406,913 | 720 | 719 |
| productcatalogservice_mem/1 | 317,085 | 720 | 719 |

Every case has 12 min of normal traffic before `inject_time` and about 12 min after.
The TT sample has the same window (-720 s / +720 s).

## 4. What the traces contain

- Services that EMIT spans (`serviceName`), identical in all 5 cases: frontend
  (labelled `frontendservice`), productcatalogservice, currencyservice,
  recommendationservice, checkoutservice, emailservice, paymentservice.
- Services that emit NO spans: cartservice, shippingservice, adservice. They
  show up only as targets, through the caller's client span
  (`operationName` = `hipstershop.CartService/GetCart`, etc.). Their logs and
  metrics are present.
- Datastores: no Redis spans (no span or operation mentions redis), so
  cartservice -> redis-cart cannot be seen in traces. Redis appears only as the
  `redis` container in metrics (27 series) and in logs (20 lines). There is no
  PostgreSQL: RCAEval runs upstream Online Boutique, not the v1 fork.
- loadgenerator: no spans and no logs; only 8 network metrics
  (`loadgenerator_container-network-*`). Its traffic shows up as frontend root
  spans (`operationName = frontend`, ~18k per case).
- Noise spans to filter: `grpc.health.v1.Health/Check` (several spellings) and
  `opentelemetry.proto.collector.trace.v1.TraceService/Export`. Some
  checkoutservice `CurrencyService/Convert` client spans appear as roots (their
  parent is missing), so a few links in the trace trees are broken.
- Span convention: the caller emits a client span named `hipstershop.X/Method`; the
  instrumented callee emits a child server span (`grpc.hipstershop.X/Method` or
  `/hipstershop.X/Method`).

## 5. Service-level call graph from the normal window

Two ways to build it, both using only spans with `startTimeMillis < inject_time`.

- A. Strict parent -> child links where the two spans belong to different
  services. This needs both sides instrumented.
  Result: 9 caller -> callee pairs, 11 (pair, method) combinations.
- B. Caller = `serviceName` of a client span, callee and method parsed from
  `operationName` (`hipstershop.<Service>/<Method>`), skipping server-side and
  self spans. This also recovers callees that emit no spans.
  Result: 14 pairs, 19 (pair, method) combinations.

Both results were identical in all 5 cases, and the post-injection window added
no new pair.

Pairs from method B (pairs marked * are also found by A):

| caller | callee | methods |
|---|---|---|
| frontend | currencyservice* | Convert, GetSupportedCurrencies |
| frontend | productcatalogservice* | GetProduct, ListProducts |
| frontend | recommendationservice* | ListRecommendations |
| frontend | checkoutservice* | PlaceOrder |
| frontend | cartservice | GetCart, AddItem |
| frontend | shippingservice | GetQuote |
| frontend | adservice | GetAds |
| checkoutservice | currencyservice* | Convert |
| checkoutservice | productcatalogservice* | GetProduct |
| checkoutservice | paymentservice* | Charge |
| checkoutservice | emailservice* | SendOrderConfirmation |
| checkoutservice | cartservice | GetCart, EmptyCart |
| checkoutservice | shippingservice | GetQuote, ShipOrder |
| recommendationservice | productcatalogservice* | ListProducts |

## 6. Comparison with the frozen v1 KG

v1 KG (phase 1): 10 services, 20 CALLS edges (one per RPC method), 14 distinct
service pairs. Service names were matched case-insensitively
(`Frontend` = `frontend`/`frontendservice`).

| reference: RCAEval observed | KG pairs | P (pairs) | R (pairs) | KG methods | P (methods) | R (methods) |
|---|---|---|---|---|---|---|
| A. parent-child (9 pairs / 11 methods) | 14 | 9/9 = 1.00 | 9/14 = 0.64 | 20 | 11/11 = 1.00 | 11/20 = 0.55 |
| B. client-span op name (14 pairs / 19 methods) | 14 | 14/14 = 1.00 | 14/14 = 1.00 | 20 | 19/19 = 1.00 | 19/20 = 0.95 |

Direction convention: RCAEval-observed edges are the reference set and the KG is
the prediction. P = observed edges also in the KG / observed edges; R = KG edges
also observed / KG edges. With this framing, every edge seen in RCAEval exists in
the KG (P = 1.00 in both views). The only KG edge never observed in method B is
`Frontend -[CALLS {method: EmptyCart}]-> CartService`. That edge does exist in
upstream code; the RCAEval load generator most likely never empties the cart. So
it is an edge the data does not exercise, not a KG error. Read the other way round
(KG as reference, traces as prediction), the same counts give P and R swapped.

Caveats for any later claim:

- v1 is a fork with PostgreSQL in checkoutservice (`OWNS_DB`/`USES_DB`, schema
  nodes). RCAEval runs upstream OB, so the fork-only persistence edges cannot be
  checked against these traces. CartService -> Redis cannot be checked through
  traces either, only by the existence of the `redis` container in metrics and logs.
- This is a preliminary result from 5 of 90 cases. Running the same check on all
  90 cases is cheap and should be done before reporting numbers.
- Method A's recall (0.64) mostly reflects which services are instrumented
  (cart, shipping and ad emit no spans), not the system topology. Any topology
  ground truth built from RCAEval traces should use method B, or A plus B.

## 7. Other RE2 systems

- RE2-TT (Train Ticket): has traces. README table: Traces = Yes. Sample
  `re2tt_ts-auth-service_cpu_1`: 1,143,435 spans, same schema, 27 services
  emitting spans, 55 cross-service parent -> child pairs in the normal window.
  Logs: README says Yes, but this HF case has no `logs.parquet` (only
  `inject_time.txt`, `metrics.parquet`, `traces.parquet`); still to be checked
  on the Zenodo zip.
- RE2-SS (Sock Shop): no traces. README table: Traces = N/A. HF cases
  `re2ss_carts_cpu_1`, `re2ss_orders_delay_1`, `re2ss_user_mem_2` contain only
  `inject_time.txt`, `logs.parquet`, `metrics.parquet`.
- RE3 follows the same pattern (OB and TT have traces, SS does not), per the README.
  Confirmed on the Zenodo zips on 2026-12-17 (RE3-SS ships header-only
  `traces.csv` files in 13 cases and none in the other 17). RE3 and RE1 differ
  from RE2 in files, log columns, windows and front-end span naming; see
  `data_schema.md` section 8, which is the reference for both.

## 8. Reproduction

The analysis scripts were throwaway, kept outside the repo. Logic, for
re-implementation under `experiments/v2/`:

- Read `traces.csv` with `csv.DictReader` (raise `field_size_limit`). Keep spans
  with `startTimeMillis // 1000 < inject_time`.
- A: index spans by (traceID, spanID). For each span whose parent (traceID,
  parentSpanID) exists with a different `serviceName`, emit the pair
  parent.service -> span.service.
- B: regex `^/?(?:grpc\.)?hipstershop\.(\w+)/(\w+)$` on `operationName`. Skip the
  `grpc.`-prefixed (server) spans and spans whose callee equals their own
  service. The caller is `serviceName`, with `frontendservice` mapped to `frontend`.
