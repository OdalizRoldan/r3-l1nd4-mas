"""Cost per case of LLM-arm runs, from the token counters and ``config/v2/pricing.yaml``.

    uv run python -m agent_v2.reporting.cost experiments/v2/runs/<run_id> [...]

Pure post-processing: reads ``run.json`` and ``cases.jsonl`` of run directories written by
``agent_v2.runner``; never calls an LLM or an API. Prices live in config, not here.

Token accounting (``counters`` of a case record):

- ``input_tokens``: every prompt token of every LLM call of the case (orchestrator and
  evidence agents), i.e. uncached + cache writes + cache reads. Same quantity with prompt
  caching on or off, and the one compared across arms (constitution section 3, item 5).
- ``cache_creation_input_tokens``, ``cache_read_input_tokens``: the parts of ``input_tokens``
  written to / read from the Anthropic prompt cache (present only when the provider reports
  them; 0 with caching off).
- ``output_tokens``: generated tokens.

Cost of a case = uncached * p_in + writes * p_in * m_write(ttl) + reads * p_in * m_read
+ output * p_out, with uncached = input - writes - reads. ``usd_no_cache`` prices the same
tokens as if nothing were cached (input * p_in + output * p_out), which is the counterfactual
cost of the same run with caching off (the tokens the model sees do not change).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
PRICING_YAML = ROOT / "config/v2/pricing.yaml"


def load_prices(path: Path = PRICING_YAML) -> dict[str, dict[str, float]]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["models"]


def case_cost(counters: dict[str, Any], price: dict[str, float], ttl: str = "5m") -> dict:
    """USD cost of one case from its counters. ``ttl``: cache-write TTL of the run (5m or 1h)."""
    if ttl not in ("5m", "1h"):
        raise ValueError(f"ttl must be 5m or 1h, not {ttl!r}")
    inp = int(counters.get("input_tokens", 0))
    out = int(counters.get("output_tokens", 0))
    write = int(counters.get("cache_creation_input_tokens", 0))
    read = int(counters.get("cache_read_input_tokens", 0))
    uncached = inp - write - read
    if uncached < 0:
        raise ValueError("cache tokens exceed input_tokens; counters are inconsistent")
    p_in, p_out = price["input_per_mtok"] / 1e6, price["output_per_mtok"] / 1e6
    m_write = price[f"cache_write_{ttl}_multiplier"]
    usd = (uncached * p_in + write * p_in * m_write + read * p_in * price["cache_read_multiplier"]
           + out * p_out)
    return {"input_tokens": inp, "uncached_input_tokens": uncached,
            "cache_creation_input_tokens": write, "cache_read_input_tokens": read,
            "output_tokens": out, "usd": usd, "usd_no_cache": inp * p_in + out * p_out}


def run_cost(run_dir: Path, prices: dict[str, dict[str, float]]) -> dict:
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    ttl = ((meta.get("provider") or {}).get("prompt_caching") or {}).get("ttl", "5m")
    recs = [json.loads(l) for l in (run_dir / "cases.jsonl").read_text(encoding="utf-8").splitlines()
            if l.strip()]
    cases = []
    for r in recs:
        model = r.get("model")
        if model not in prices:
            raise ValueError(f"no price for model {model!r} in pricing.yaml")
        cases.append({"case_id": r["case_id"], **case_cost(r.get("counters") or {}, prices[model], ttl)})
    n = len(cases)
    tot = {k: sum(c[k] for c in cases) for k in ("usd", "usd_no_cache", "input_tokens",
                                                  "cache_read_input_tokens",
                                                  "cache_creation_input_tokens", "output_tokens")}
    return {"run_id": meta.get("run_id"), "arm": meta.get("arm"), "n": n,
            "prompt_caching_ttl": ttl if "prompt_caching" in (meta.get("provider") or {}) else None,
            "total": tot, "usd_per_case": tot["usd"] / n if n else 0.0,
            "usd_no_cache_per_case": tot["usd_no_cache"] / n if n else 0.0, "cases": cases}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Cost per case of LLM-arm runs")
    ap.add_argument("run_dirs", nargs="+", type=Path)
    ap.add_argument("--pricing", type=Path, default=PRICING_YAML)
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    a = ap.parse_args(argv)
    prices = load_prices(a.pricing)
    for d in a.run_dirs:
        res = run_cost(d, prices)
        if a.json:
            print(json.dumps(res, indent=1))
            continue
        t = res["total"]
        print(f"{res['run_id']} arm={res['arm']} n={res['n']} caching={res['prompt_caching_ttl']} "
              f"usd={t['usd']:.4f} ({res['usd_per_case']:.4f}/case; without cache "
              f"{res['usd_no_cache_per_case']:.4f}/case) in={t['input_tokens']} "
              f"read={t['cache_read_input_tokens']} write={t['cache_creation_input_tokens']} "
              f"out={t['output_tokens']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
