"""External research review of the v2 evaluation work, by Claude Fable 5.2 over the API.

A single request, not an agent: the script bundles a fixed list of project documents (specs,
preregistration draft, result reports), sends them to the model with a reviewer brief, and
writes the review as Markdown plus a JSON record of what was sent and what it cost.

The documents are read from git refs (``ref:path``) or from files on disk (any other line),
so a review can cover work that is still in open pull requests. The bundle list is a text
file, one source per line; ``#`` starts a comment.

The API key is read from ``ANTHROPIC_API_KEY_TUTOR`` (environment first, then the repo's
``.env``). It is never printed or written to the outputs.

Usage:
  uv run python agent_v2/review/research_review.py --bundle agent_v2/review/bundles/e0.txt \
      --question-file agent_v2/review/questions/e0.md --out experiments/v2/reviews/e0
  add --dry-run to count tokens and estimate the cost without generating anything.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import anthropic

REPO = Path(__file__).resolve().parents[2]
MODEL = "claude-fable-5-2"
KEY_VAR = "ANTHROPIC_API_KEY_TUTOR"
# USD per million tokens: input, output, cache write (5 min), cache read.
PRICE = {"claude-fable-5-2": (8.0, 40.0, 10.0, 0.20)}

SYSTEM = """You are an external reviewer for an undergraduate thesis (TFG) in computer \
engineering at a Bolivian university, with a companion paper aimed at an AIOps / software \
engineering workshop. You are a senior researcher in root-cause analysis for microservices, \
LLM agents and empirical evaluation methodology, and you have reviewed for venues such as \
ICSE, FSE, ASE and WWW. The author works with an AI coding assistant; the documents you get \
are the project's own specs, preregistration draft and result reports.

Review the work the way a demanding but constructive advisor would: judge whether the \
evaluation will support the claims the thesis wants to make, find the weaknesses a program \
committee or examining board would find, and say what to do about each. Be concrete: point to \
the document and section, quote numbers from the reports, and say what change you recommend. \
Prefer a few well-argued points over an exhaustive list; skip praise that does not inform a \
decision.

When you mention literature, give enough to find it (authors, venue, year) and say how \
confident you are that the reference is exact; the author will verify every reference before \
citing it. If a document does not let you judge something, say what is missing instead of \
assuming.

Write in Spanish (the author's language), in plain Markdown with headings, and keep the \
review between 2500 and 4500 words."""


def api_key() -> str:
    if os.environ.get(KEY_VAR):
        return os.environ[KEY_VAR]
    env = REPO / ".env"
    if not env.exists():
        env = next((p / ".env" for p in REPO.parents if (p / ".env").exists()), env)
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            m = re.match(rf"\s*{KEY_VAR}\s*=\s*(.+?)\s*$", line)
            if m:
                return m.group(1).strip("'\"")
    raise SystemExit(f"{KEY_VAR} not found in the environment or in .env")


def read_source(spec: str) -> tuple[str, str]:
    """Return (label, text) for a bundle line: ``ref:path`` from git, or a file path."""
    path = Path(spec)
    if not path.is_absolute():
        path = REPO / spec
    if path.exists():
        return spec, path.read_text(encoding="utf-8")
    if ":" in spec:
        out = subprocess.run(["git", "-C", str(REPO), "show", spec], capture_output=True)
        if out.returncode == 0:
            return spec, out.stdout.decode("utf-8")
    raise SystemExit(f"cannot read bundle source {spec!r} (not a file, not a git ref:path)")


def html_to_text(text: str) -> str:
    text = re.sub(r"(?is)<(style|script)\b.*?</\1>", "", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|li|tr|h[1-6]|div)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()


def load_bundle(bundle: Path) -> list[dict]:
    docs = []
    for raw in bundle.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        label, text = read_source(line)
        if label.endswith((".html", ".htm")):
            text = html_to_text(text)
        docs.append({"source": label, "text": text,
                     "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
    return docs


def build_request(docs: list[dict], question: str) -> dict:
    corpus = "\n\n".join(
        f'<document index="{i}" source="{d["source"]}">\n{d["text"]}\n</document>'
        for i, d in enumerate(docs, 1))
    return {
        "model": MODEL,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": [
            # The documents first and cached: later reviews of the same bundle with another
            # question reuse them.
            {"type": "text", "text": f"<documents>\n{corpus}\n</documents>",
             "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": question},
        ]}],
    }


def cost(usage) -> float:
    pin, pout, pwrite, pread = PRICE[MODEL]
    return (usage.input_tokens * pin + usage.output_tokens * pout
            + (usage.cache_creation_input_tokens or 0) * pwrite
            + (usage.cache_read_input_tokens or 0) * pread) / 1e6


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--question-file", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True, help="output stem (writes .md and .json)")
    ap.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--max-usd", type=float, default=10.0,
                    help="refuse to run if the estimated input cost alone exceeds this")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    docs = load_bundle(args.bundle if args.bundle.is_absolute() else REPO / args.bundle)
    qpath = args.question_file if args.question_file.is_absolute() else REPO / args.question_file
    request = build_request(docs, qpath.read_text(encoding="utf-8"))
    client = anthropic.Anthropic(api_key=api_key(), timeout=1800.0)

    n_in = client.messages.count_tokens(**request).input_tokens
    est_in = n_in * PRICE[MODEL][2] / 1e6  # first run writes the cache
    print(f"{len(docs)} documents, {n_in} input tokens, input cost ~${est_in:.2f} "
          f"(+ output at ${PRICE[MODEL][1]:.0f}/M)", file=sys.stderr)
    if args.dry_run:
        return 0
    if est_in > args.max_usd:
        raise SystemExit(f"estimated input cost ${est_in:.2f} exceeds --max-usd {args.max_usd}")

    # Refusal fallback: the installed SDK predates the `fallbacks` parameter, so it goes in
    # extra_body together with its beta header.
    with client.beta.messages.stream(
        **request,
        max_tokens=64000,
        output_config={"effort": args.effort},
        betas=["server-side-fallback-2026-07-01"],
        extra_body={"fallbacks": "default"},
    ) as stream:
        message = stream.get_final_message()

    if message.stop_reason == "refusal":
        raise SystemExit(f"the model declined: {message.stop_details}")
    text = "\n".join(b.text for b in message.content if b.type == "text").strip()
    if message.stop_reason == "max_tokens":
        text += "\n\n(La revision se corto por el limite de tokens de salida.)"

    out = args.out if args.out.is_absolute() else REPO / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = (f"<!-- Generated by agent_v2/review/research_review.py with {message.model}, "
              f"effort {args.effort}, {now}. Sources: see {out.name}.json -->\n\n")
    out.with_suffix(".md").write_text(header + text + "\n", encoding="utf-8", newline="\n")
    u = message.usage
    record = {
        "model_requested": MODEL, "model_served": message.model, "effort": args.effort,
        "date_utc": now, "request_id": getattr(message, "_request_id", None), "stop_reason": message.stop_reason,
        "question_file": str(args.question_file), "bundle": str(args.bundle),
        "documents": [{"source": d["source"], "sha256": d["sha256"]} for d in docs],
        "usage": {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                  "cache_creation_input_tokens": u.cache_creation_input_tokens,
                  "cache_read_input_tokens": u.cache_read_input_tokens},
        "cost_usd_estimate": round(cost(u), 4),
    }
    out.with_suffix(".json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"review -> {out.with_suffix('.md')} (stop {message.stop_reason}, "
          f"~${record['cost_usd_estimate']:.2f})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
