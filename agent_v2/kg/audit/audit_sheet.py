"""Blind human audit of the TT KG (spec 008 CE12, RCE-009).

``build`` writes two files:

- the **sheet** the author fills (``agent_v2/kg/validator/reference/audit/tt_audit_sheet.csv``):
  one row per item, shuffled, with only the two endpoints and the question; nothing says
  whether the KG holds the item, which source or annotator proposed it, or why it was
  picked;
- the **key** (``experiments/v2/kg_validation/tt_audit_key.json``, a folder the guide
  forbids opening while annotating): the stratum of every item and the sha256 of the
  blank sheet.

Items:

- positives to audit = every KG service pair (CALLS or DEPENDS_ON) not observed in any
  normal-window trace, and every KG USES_DB whose service shows no Mongo client span;
- hard negatives = plausible pairs absent from the KG and from the traces, drawn with a
  fixed seed from six strata: every service the gateway does not proxy to, reverse of a KG call, two-hop shortcut (a -> b -> c, no
  a -> c), sibling of a callee (``travel``/``travel2``, ``x``/``x-other``, ``admin-x``/``x``),
  sweep hits on commented lines, and the datastore of a callee (a -> b, a never uses b's
  store).

A subsample of the sheet (``tt_audit_second.csv``) is for the second person.

``score`` reads the filled sheet(s) and the key: precision of the unobserved positives and
the share of negatives confirmed absent, each with an exact (Clopper-Pearson) 95 % CI,
and Cohen's kappa between the two people on the subsample.

  uv run python -m agent_v2.kg.audit.audit_sheet build
  uv run python -m agent_v2.kg.audit.audit_sheet score
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
KG = REPO / "experiments/v2/kg/tt/kg.json"
OBS = REPO / "experiments/v2/kg_validation/tt_trace_observed.json"
SWEEP = REPO / "experiments/v2/kg_validation/tt_text_sweep.json"
SHEET_DIR = REPO / "agent_v2/kg/validator/reference/audit"
SHEET = SHEET_DIR / "tt_audit_sheet.csv"
SECOND = SHEET_DIR / "tt_audit_second.csv"
KEY = REPO / "experiments/v2/kg_validation/tt_audit_key.json"
SEED = 20261210
N_NEG = 120          # >= 100 after discarding unusable items
N_SECOND = 36        # 30-40 (CE12)
N_STORE = 30         # datastore negatives; the rest are call pairs
COLUMNS = ["item", "tipo", "origen", "destino", "pregunta", "respuesta", "evidencia", "nota"]
GATEWAY = "ts-ui-dashboard"   # nginx: its edges are proxy routes, asked as their own type
Q = {"servicio": "Existe en el despliegue una llamada alcanzable de origen a destino?",
     "proxy": "La configuracion nginx de origen reenvia peticiones a destino?",
     "almacen": "Origen lee o escribe el almacen destino en el despliegue?"}
SIBLING = [(re.compile(r"^ts-(\w+)2-service$"), r"ts-\g<1>-service"),
           (re.compile(r"^ts-(\w+)-service$"), r"ts-\g<1>2-service"),
           (re.compile(r"^ts-([\w-]+)-other-service$"), r"ts-\g<1>-service"),
           (re.compile(r"^ts-([\w-]+)-service$"), r"ts-\g<1>-other-service"),
           (re.compile(r"^ts-admin-([\w-]+)-service$"), r"ts-\g<1>-service")]


def _load():
    kg = json.loads(KG.read_text(encoding="utf-8"))
    k8s = {n["name"]: n["k8s_name"] for n in kg["nodes"] if n.get("k8s_name")}
    kind = {n["k8s_name"]: n["kind"] for n in kg["nodes"] if n.get("k8s_name")}
    pairs = {(k8s[e["src"]], k8s[e["dst"]]) for e in kg["edges"] if e["type"] in ("CALLS", "DEPENDS_ON")}
    uses = {(k8s[e["src"]], k8s[e["dst"]]) for e in kg["edges"] if e["type"] == "USES_DB"}
    obs = json.loads(OBS.read_text(encoding="utf-8"))
    sweep = json.loads(SWEEP.read_text(encoding="utf-8"))
    return kg, k8s, kind, pairs, uses, obs, sweep


def build_items() -> tuple[list[dict], dict]:
    kg, k8s, kind, pairs, uses, obs, sweep = _load()
    services = sorted(k for k, v in kind.items() if v != "datastore")
    stores = sorted(k for k, v in kind.items() if v == "datastore")
    seen_pairs = {(p["src"], p["dst"]) for p in obs["pairs"]}
    mongo_clients = {m["service"] for m in obs["mongo_clients"]}
    recall_misses = sorted(seen_pairs - pairs)          # observed but not in the KG
    pos = [("proxy" if a == GATEWAY else "servicio", a, b, "kg_pair_unobserved") for a, b in sorted(pairs - seen_pairs)]
    pos += [("almacen", a, b, "kg_uses_db_unobserved") for a, b in sorted(uses) if a not in mongo_clients]

    def absent(a, b):
        return a != b and (a, b) not in pairs and (a, b) not in seen_pairs
    strata: dict[str, set] = {"reverse": set(), "two_hop": set(), "sibling": set(), "sweep_comment": set(),
                              "callee_store": set(), "gateway_other": set()}
    strata["gateway_other"] = {("proxy", GATEWAY, s) for s in services if absent(GATEWAY, s)}
    for a, b in pairs:
        if b in services and absent(b, a) and b != GATEWAY:
            strata["reverse"].add(("servicio", b, a))
        for b2, c in pairs:
            if b2 == b and c in services and absent(a, c) and a != GATEWAY:
                strata["two_hop"].add(("servicio", a, c))
        for rx, rep in SIBLING:
            if rx.match(b) and a != GATEWAY:
                s = rx.sub(rep, b)
                if s in services and absent(a, s):
                    strata["sibling"].add(("servicio", a, s))
        store = b.replace("-service", "-mongo")
        if store in stores and (a, store) not in uses and a != GATEWAY:
            strata["callee_store"].add(("almacen", a, store))
    for p in sweep["pairs"]:
        if p["active_hits"] == 0:
            t = "servicio" if p["dst_kind"] == "service" else "almacen"
            known = pairs if t == "servicio" else uses
            if (p["src"], p["dst"]) not in known:
                strata["sweep_comment"].add((t, p["src"], p["dst"]))
    rng = random.Random(SEED)
    chosen: dict[tuple, str] = {}
    # small strata whole; datastore items capped at N_STORE; then calls until N_NEG
    for name in ("sweep_comment", "sibling", "gateway_other"):
        for x in sorted(strata[name]):
            chosen.setdefault(x, name)
    stores_pool = sorted(strata["callee_store"] - set(chosen))
    rng.shuffle(stores_pool)
    for x in stores_pool[:N_STORE]:
        chosen[x] = "callee_store"
    rest = sorted({x for n in ("two_hop", "reverse") for x in strata[n]} - set(chosen))
    rng.shuffle(rest)
    for x in rest:
        if len(chosen) >= N_NEG:
            break
        chosen[x] = "two_hop" if x in strata["two_hop"] else "reverse"
    neg = [(t, a, b, "neg_" + s) for (t, a, b), s in sorted(chosen.items())]
    items = pos + neg
    rng.shuffle(items)
    rows, key = [], {}
    for i, (t, a, b, s) in enumerate(items, 1):
        iid = f"T{i:03d}"
        rows.append({"item": iid, "tipo": t, "origen": a, "destino": b, "pregunta": Q[t],
                     "respuesta": "", "evidencia": "", "nota": ""})
        key[iid] = {"stratum": s, "in_kg": not s.startswith("neg_")}
    meta = {"seed": SEED, "n_items": len(rows), "n_positive": len(pos), "n_negative": len(neg),
            "pool_sizes": {k: len(v) for k, v in strata.items()},
            "negatives_by_stratum": {s: sum(1 for x in neg if x[3] == "neg_" + s) for s in strata},
            "recall_misses_observed_not_in_kg": [list(x) for x in recall_misses],
            "kg_pairs": len(pairs), "observed_pairs": len(seen_pairs),
            "kg_pairs_observed": len(pairs & seen_pairs), "kg_uses_db": len(uses),
            "uses_db_with_mongo_spans": sum(1 for a, _ in uses if a in mongo_clients)}
    return rows, {"meta": meta, "items": key}


def _csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def build() -> None:
    rows, key = build_items()
    text = _csv(rows)
    rng = random.Random(SEED + 1)
    pos = [r for r in rows if key["items"][r["item"]]["in_kg"]]
    neg = [r for r in rows if not key["items"][r["item"]]["in_kg"]]
    sub = sorted(rng.sample(pos, N_SECOND // 2) + rng.sample(neg, N_SECOND // 2), key=lambda r: r["item"])
    SHEET_DIR.mkdir(parents=True, exist_ok=True)
    SHEET.write_text(text, encoding="utf-8", newline="\n")
    SECOND.write_text(_csv(sub), encoding="utf-8", newline="\n")
    key["meta"]["sheet_sha256"] = hashlib.sha256(text.encode()).hexdigest()
    key["meta"]["second_items"] = [r["item"] for r in sub]
    KEY.write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8", newline="\n")
    m = key["meta"]
    print(f"[audit] {m['n_items']} items: {m['n_positive']} positives, {m['n_negative']} negatives; "
          f"second person {len(sub)}; pools {m['pool_sizes']}")


# --- scoring ------------------------------------------------------------------
def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    from scipy.stats import beta
    lo = 0.0 if k == 0 else float(beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(1 - alpha / 2, k + 1, n - k))
    return lo, hi


def _answers(path: Path) -> dict[str, str]:
    out = {}
    for r in csv.DictReader(open(path, encoding="utf-8")):
        a = r["respuesta"].strip().lower()
        out[r["item"]] = {"si": "si", "sí": "si", "s": "si", "no": "no", "n": "no"}.get(a, "duda" if a else "")
    return out


def kappa(x: list[str], y: list[str]) -> float | None:
    n = len(x)
    if not n:
        return None
    po = sum(a == b for a, b in zip(x, y)) / n
    labels = set(x) | set(y)
    pe = sum((x.count(l) / n) * (y.count(l) / n) for l in labels)
    return None if pe == 1 else (po - pe) / (1 - pe)


def score(sheet: Path, second: Path | None) -> dict:
    key = json.loads(KEY.read_text(encoding="utf-8"))
    ans = _answers(sheet)
    res = {}
    for name, want_kg, ok in (("positives_correct", True, "si"), ("negatives_absent", False, "no")):
        ids = [i for i, k in key["items"].items() if k["in_kg"] == want_kg]
        decided = [i for i in ids if ans.get(i) in ("si", "no")]
        k = sum(ans[i] == ok for i in decided)
        lo, hi = clopper_pearson(k, len(decided)) if decided else (None, None)
        res[name] = {"n_items": len(ids), "n_decided": len(decided), "k": k,
                     "rate": k / len(decided) if decided else None, "ci95": [lo, hi],
                     "undecided": sorted(set(ids) - set(decided)),
                     "errors": sorted(i for i in decided if ans[i] != ok)}
        if name == "positives_correct":
            tipo = {r["item"]: r["tipo"] for r in csv.DictReader(open(sheet, encoding="utf-8"))}
            res[name]["by_type"] = {t: {"n_decided": sum(tipo[i] == t for i in decided),
                                        "k": sum(tipo[i] == t and ans[i] == ok for i in decided)}
                                    for t in sorted({tipo[i] for i in ids})}
    if second and second.exists():
        b = _answers(second)
        ids = [i for i in key["meta"]["second_items"] if ans.get(i) and b.get(i)]
        res["second_person"] = {"n": len(ids), "kappa": kappa([ans[i] for i in ids], [b[i] for i in ids]),
                                "disagreements": [i for i in ids if ans[i] != b[i]]}
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("build")
    s = sp.add_parser("score")
    s.add_argument("--sheet", type=Path, default=SHEET_DIR / "tt_audit_sheet_filled.csv")
    s.add_argument("--second", type=Path, default=SHEET_DIR / "tt_audit_second_filled.csv")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        build()
    else:
        print(json.dumps(score(a.sheet, a.second), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
