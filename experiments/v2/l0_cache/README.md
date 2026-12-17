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
