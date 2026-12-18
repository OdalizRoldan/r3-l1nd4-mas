# L0 evidence cache: manifest (spec 008 RCE-004)

The cache itself lives in `experiments/v2/cache_l0/main/` and is gitignored. This folder
records what was built so a run can check it uses the same cache.

- `re2_main_manifest.json`: all 270 RE2 cases (OB, SS, TT, 90 each), variant `main`, built
  on 2026-12-16/17 with `agent_v2/evidence/cache.py` at the commit in `built_at_commit`.
  One parameter hash for every case, the same as the 30 dev entries built earlier.
  Per case: sha256 of the cache file (LF-normalized), sha256 of its inputs, availability,
  number of evidence items and of anomalous entities.
- Availability: OB has logs, traces and trace error rate in all cases; SS has logs only; TT
  has logs and traces but no trace error rate.
- Evidence items per case (median, max): OB 30.5, 75; SS 33.5, 103; TT 137.5, 235.

Rebuild (resumable; a case whose cache exists with the same parameter hash is skipped):

    uv run python -m agent_v2.evidence.cache --data-root <rcaeval data root> --dataset RE2 --variant main

About 17 s per case on the author's machine; the full RE2 build took about 1.5 h.

## Healthy-control variants (built 2026-12-17)

- `re2_case360_manifest.json`, `re2_control360_manifest.json`: all 270 RE2 cases each, same
  parameter hash as `main`, built at the commit in `built_at_commit` (cache code unchanged
  since `main`). Caches in `experiments/v2/cache_l0/{case360,control360}/` (gitignored).
  `case360`: time 0 at the injection, 360/360 s windows. `control360`: pseudo-injection at
  `inject_time - 360 s`, 360/360 s windows, so both windows precede the fault (plan section 5).
- About 15 s per case, 2 h 10 min for both variants. The manifests were written by a script
  that reproduces `re2_main_manifest.json` byte for byte (apart from its final newline).
- Evidence items per case (median, max) and anomalous entities (median):

  | Variant | OB | SS | TT |
  |---|---|---|---|
  | case360 | 29.5, 76; 8 | 30.5, 97; 8 | 128.5, 232; 35 |
  | control360 | 11, 25; 6 | 15, 87; 7 | 94, 142; 28.5 |

- Finding: L0 flags anomalous entities in every control window (no case with zero), fewer
  than in the matching case window. The healthy controls therefore test whether an arm can
  answer "no incident" in the presence of L0 anomalies, not on an empty evidence set; the
  false-positive rate of the LLM arms is the quantity of interest (RCE-024).

Rebuild:

    uv run python -m agent_v2.evidence.cache --data-root <rcaeval data root> --dataset RE2 --variant case360
    uv run python -m agent_v2.evidence.cache --data-root <rcaeval data root> --dataset RE2 --variant control360

## RE3, variant `main` (built 2026-12-17)

- `re3_main_manifest.json`: all 90 RE3 cases (OB, SS, TT, 30 each), variant `main`
  (600/600 s), same parameter hash as RE2 (`3a7e246078be...`). Written by
  `agent_v2/evidence/manifest.py` (same schema; the script reproduces the three RE2
  manifests byte for byte, apart from the final newline of `re2_main_manifest.json`).
  Cache in `experiments/v2/cache_l0/main/` next to the RE2 files (opaque ids do not collide).
- Builder change for RE3 (`agent_v2/evidence/cache.py`): a modality file with a header and
  no rows counts as absent (`has_rows`), because 13 RE3-SS cases ship a header-only
  `traces.csv`; their cache equals that of a case without the file (no `traces` entry in
  `inputs_sha256`). No other change was needed: L0 reads only `timestamp`,
  `container_name`, `message` of `logs.csv` (RE3 lacks `level`, `req_path`, `error`), the
  RE3 span columns equal RE2's, and RE3-OB's `frontend` is already canonical. RE3-TT's
  900/900 s data window is cut to 600/600 s like every other case. RE2 output is unchanged:
  one case per system rebuilt into a temporary root has the manifest sha256.
- Forbidden input: the builder opens only `inject_time.txt`, `metrics.csv`, `logs.csv` and
  `traces.csv` (`INPUT_FILES`); `root_cause.txt` (8 RE3-SS cases, holds the answer) is in
  `leak_test.FORBIDDEN_CASE_FILES` and a test checks with an audit hook that the builder
  never opens it (`tests/v2/test_l0_forbidden_inputs.py`).
- Availability: OB logs, traces and trace error rate in 30/30; SS logs only (no spans, as
  RE2-SS); TT logs and traces, no trace error rate. Same pattern as RE2.
- Per case, evidence items (median, max, min) and anomalous entities (median):

  | System | Evidence | Anomalous entities |
  |---|---|---|
  | RE3-OB | 22.5, 51, 14 | 8 |
  | RE3-SS | 59, 84, 18 | 11.5 |
  | RE3-TT | 152.5, 191, 123 | 47 |

- The true service is an anomalous candidate in 90/90 cases. Odd: on RE3-OB the A8
  pre-ranking puts it first in 1/30 cases (top 1 is `frontend` or `checkoutservice` in 22),
  although it is in the top 3 in 26; code-level faults on leaf services show first at
  their callers. Build time about 7 s per case, 11 min in total, sequential.
- Healthy controls: not built for RE3. The preregistration (section 3, RE3 row) and spec
  008 E4 give RE3 the main arms only; healthy controls are attached to OB and TT (RCE-024,
  RCE-030). If the author extends them to RE3, `case360` and `control360` take about 20 min
  with the commands below (`--dataset RE3`); RE3-TT's 900 s pre-injection segment fits them.

Rebuild:

    uv run python -m agent_v2.evidence.cache --data-root <rcaeval data root> --dataset RE3 --variant main
    uv run python -m agent_v2.evidence.manifest --dataset RE3 --variant main --commit <builder commit> \
        --out experiments/v2/l0_cache/re3_main_manifest.json
