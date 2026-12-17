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
