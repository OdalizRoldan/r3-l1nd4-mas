"""Neutral rename maps for the perturbation test (spec 007 plan §9, spec 008 FR15; RDS-063).

One map per system, built from the KG export (``experiments/v2/kg/<sys>/kg.json``). Every
original name the leak test checks (``leak_test.rename_tokens``) gets a neutral token:

==============  ==============  ==============================================
kind            neutral token   originals
==============  ==============  ==============================================
service         ``svc-NN``      PascalCase name, k8s name, trace names, proto
datastore       ``store-NN``    PascalCase name, k8s name, metric entity
load generator  ``client-NN``   PascalCase name, k8s name
method          ``op-NNNN``     gRPC method names (OB)
REST segment    ``route-NN``    service path segment after ``/api/vN/`` (TT)
package         ``pkg-NN``      package prefixes (``hipstershop``)
==============  ==============  ==============================================

Engine names (``redis``, ``mongodb``) are technologies, not identities: they are not in
``rename_tokens`` and are not renamed (OB's datastore metric entity ``redis`` stays).

Numbering is deterministic but not alphabetical: within each kind, entities are ordered
by ``sha256(SEED + kind + name)``, so ``svc-01`` does not reveal the alphabetically first
service. Only the "neutral" level exists (spec 008 revision of 2026-12-09 dropped the
"plausible" level).

Rewriting (``Rewriter``) runs two passes over any string:

1. Whole-token, case-insensitive: each original is split into parts at separators
   (``-``, ``_``, whitespace) and camel-case boundaries, and the parts may be joined by any
   run of separators, or none. ``CheckoutService`` therefore also catches
   ``checkout-service``, ``checkout service`` and ``CHECKOUT_SERVICE`` (an env var prefix),
   which is a superset of what ``leak_test.scan`` matches. A match must not touch letters or
   digits on either side, as in the leak test. Alternatives are tried longest first, so
   ``ts-order-other-service`` is never split into ``ts-`` + ``order-other-service``.
   Replacement: the hyphenated neutral token.
2. Camel compounds, case-sensitive, for originals with capitals (``CheckoutService``,
   ``GetQuote``): a match inside an identifier (``NewCheckoutServiceClient``,
   ``GetQuoteRequest``) is replaced with the camel form of the neutral token (``Svc03``,
   ``Op0005``). The leak test does not require this (it only checks whole tokens); it
   removes the obvious remaining identity in code.

Residual leakage that no token list catches (a log line describing what a service does,
a lowercase name glued to another lowercase word) is a stated limitation of the test.

Usage::

    uv run python -m agent_v2.perturbation.rename_map --system OB --system TT
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_v2.knowledge.interface import KG_EXPORTS, ROOT, short_system
from agent_v2.perturbation.leak_test import PACKAGE_PREFIXES, _REST_PREFIX, rename_tokens

SEED = "r3l1nd4-rename-neutral-v1"
LEVEL = "neutral"
OUT_DIR = ROOT / "experiments/v2/perturbation"
_PREFIX = {"service": ("svc", 2), "datastore": ("store", 2), "load_generator": ("client", 2),
           "method": ("op", 4), "route": ("route", 2), "package": ("pkg", 2)}
_SEP = r"[-_\s]*"
_CAMEL_PARTS = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def _order(kind: str, names: list[str]) -> list[str]:
    return sorted(names, key=lambda n: hashlib.sha256(f"{SEED}|{kind}|{n}".encode()).hexdigest())


def camel(neutral: str) -> str:
    """``svc-03`` -> ``Svc03``."""
    return "".join(p[:1].upper() + p[1:] for p in re.split(r"[-_]", neutral))


def parts(token: str) -> list[str]:
    out: list[str] = []
    for chunk in re.split(r"[-_\s]+", token):
        out.extend(_CAMEL_PARTS.findall(chunk))
    return [p.lower() for p in out if p]


@dataclass
class RenameMap:
    system: str                          # OB | TT
    entries: dict[str, str]              # original token -> neutral token
    kinds: dict[str, str]                # neutral token -> kind
    back_map: dict[str, str]             # neutral canonical -> original canonical (entities)
    kg_sha256: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"system": self.system, "level": LEVEL, "seed": SEED,
                "kg_sha256": self.kg_sha256,
                "entries": dict(sorted(self.entries.items(), key=lambda kv: kv[0].lower())),
                "kinds": dict(sorted(self.kinds.items())),
                "back_map": dict(sorted(self.back_map.items()))}

    @classmethod
    def from_dict(cls, d: dict) -> "RenameMap":
        return cls(d["system"], d["entries"], d["kinds"], d["back_map"], d.get("kg_sha256", ""))

    def forward(self, canonical: str) -> str:
        """Original canonical entity name -> neutral canonical name."""
        fwd = {v: k for k, v in self.back_map.items()}
        return fwd[canonical]


def build_map(kg: dict, system: str | None = None) -> RenameMap:
    s = short_system(system or kg["system"])
    tokens = set(rename_tokens(kg, s))
    entries: dict[str, str] = {}
    kinds: dict[str, str] = {}
    back: dict[str, str] = {}

    def assign(token: str | None, neutral: str) -> None:
        if not token or token not in tokens:
            return
        prev = entries.get(token)
        if prev is not None and prev != neutral:
            raise ValueError(f"{token!r} names two entities ({prev}, {neutral})")
        entries[token] = neutral

    by_kind: dict[str, list[dict]] = {}
    for n in kg["nodes"]:
        if n.get("kind") in ("service", "datastore", "load_generator"):
            by_kind.setdefault(n["kind"], []).append(n)
    for kind, nodes in by_kind.items():
        pre, width = _PREFIX[kind]
        index = {n["name"]: n for n in nodes}
        for i, name in enumerate(_order(kind, list(index)), 1):
            n, neutral = index[name], f"{pre}-{i:0{width}d}"
            kinds[neutral] = kind
            for t in (n.get("name"), n.get("label"), n.get("k8s_name"), n.get("proto_service"),
                      n.get("metric_entity"), *(n.get("trace_names") or ())):
                assign(t, neutral)
            if kind in ("service", "datastore"):
                canon = n["k8s_name"] if kind == "service" else (n.get("metric_entity") or n["k8s_name"])
                # A canonical engine name (OB "redis") is not renamed, so it maps to itself.
                back[neutral if canon in tokens else canon] = canon

    methods, routes = set(), set()
    for e in kg["edges"]:
        if e.get("type") not in ("EXPOSES", "CALLS") or not e.get("method"):
            continue
        rest = _REST_PREFIX.match(e["method"])
        if rest:
            routes.add(rest.group(1))
        elif " " not in e["method"]:
            methods.add(e["method"])
    for kind, names in (("method", methods), ("route", routes),
                        ("package", set(PACKAGE_PREFIXES.get(s, ())))):
        pre, width = _PREFIX[kind]
        for i, name in enumerate(_order(kind, [n for n in names if n not in entries]), 1):
            neutral = f"{pre}-{i:0{width}d}"
            kinds[neutral] = kind
            assign(name, neutral)

    missing = tokens - set(entries)
    if missing:
        raise ValueError(f"tokens without a neutral name: {sorted(missing)[:10]}")
    clash = set(entries.values()) & {t.lower() for t in tokens}
    if clash:
        raise ValueError(f"neutral tokens equal to original names: {sorted(clash)}")
    kg_sha = hashlib.sha256(json.dumps(kg, sort_keys=True).encode()).hexdigest()
    return RenameMap(s, entries, kinds, back, kg_sha)


class Rewriter:
    """Applies a RenameMap to strings and nested JSON-like objects (keys included)."""

    def __init__(self, rmap: RenameMap):
        self.rmap = rmap
        toks = sorted(rmap.entries, key=lambda t: (-len("".join(parts(t))), t))
        self._neutral_a = [rmap.entries[t] for t in toks]
        alts = [f"({_SEP.join(re.escape(p) for p in parts(t))})" for t in toks]
        self._a = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(alts) + r")(?![A-Za-z0-9])",
                             re.IGNORECASE)
        camel_toks = [t for t in toks if re.search(r"[A-Z]", t) and re.fullmatch(r"[A-Za-z0-9]+", t)]
        self._neutral_b = [camel(rmap.entries[t]) for t in camel_toks]
        self._b = (re.compile(r"(?<![A-Z])(?:" + "|".join(f"({re.escape(t)})" for t in camel_toks)
                              + r")(?![a-z])") if camel_toks else None)

    def text(self, s: str) -> str:
        s = self._a.sub(lambda m: self._neutral_a[m.lastindex - 1], s)
        if self._b is not None:
            s = self._b.sub(lambda m: self._neutral_b[m.lastindex - 1], s)
        return s

    def obj(self, o: Any, keep: frozenset[str] = frozenset()) -> Any:
        """Rewrite every string, dict keys included; top-level keys in ``keep`` are copied."""
        if isinstance(o, str):
            return self.text(o)
        if isinstance(o, dict):
            return {(k if k in keep else self.text(k) if isinstance(k, str) else k):
                    (v if k in keep else self.obj(v)) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [self.obj(v) for v in o]
        return o


def load_kg_export(system: str) -> dict:
    return json.loads(KG_EXPORTS[short_system(system)].read_text(encoding="utf-8"))


def write_map(rmap: RenameMap, out_dir: Path = OUT_DIR) -> tuple[Path, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{rmap.system.lower()}_{LEVEL}.json"
    data = (json.dumps(rmap.to_dict(), indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    path.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    manifest = out_dir / "manifest.json"
    m = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    m[path.name] = {"sha256": sha, "kg_sha256": rmap.kg_sha256, "n_entries": len(rmap.entries)}
    manifest.write_text(json.dumps(dict(sorted(m.items())), indent=1) + "\n", encoding="utf-8")
    return path, sha


def load_map(system: str, out_dir: Path = OUT_DIR) -> RenameMap:
    """Load a written map; refuses one whose sha256 differs from the manifest."""
    path = out_dir / f"{short_system(system).lower()}_{LEVEL}.json"
    # Hashed with LF line ends, so a checkout with core.autocrlf still matches.
    data = path.read_bytes().replace(b"\r\n", b"\n")
    m = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(data).hexdigest() != m[path.name]["sha256"]:
        raise ValueError(f"{path} does not match experiments/v2/perturbation/manifest.json")
    return RenameMap.from_dict(json.loads(data))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Write the neutral rename map per system.")
    p.add_argument("--system", action="append", required=True)
    a = p.parse_args(argv)
    for s in a.system:
        rmap = build_map(load_kg_export(s), s)
        path, sha = write_map(rmap)
        print(f"{rmap.system}: {len(rmap.entries)} tokens -> {path.relative_to(ROOT)} sha256 {sha[:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
