"""Blind LLM annotator (A3) of the runtime topology, from the upstream code only.

A model of a different family than A1/A2 (Gemini, through the REST API) annotates the
system with the same guide a human would use. Blindness holds by construction: the
model gets the guide as its only document and three read-only tools (list_dir,
read_file, grep) confined to the upstream checkout, so it cannot see the KG, the
extractors, the profiles or the other annotations.

Procedure, per service of the guide's node table (one "unit"):
1. two independent annotation runs (same prompt, fresh context each);
2. entries produced by both runs are kept; entries produced by only one run are
   re-checked by a third, fresh verification run that reads the code and answers
   keep/drop (self-consistency plus targeted verification);
3. the unit result is cached, so the run is resumable.
Then the units are merged into `<system>_a3.yaml` (the template schema), and every
transcript and token count is written next to it for audit.

Usage:
  uv run python -I agent_v2/kg/annotate/llm_annotator.py --system tt --model <id> [--units TsAuthService,...]
  uv run python -I agent_v2/kg/annotate/llm_annotator.py --list-models
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests
import yaml

REPO = Path(__file__).resolve().parents[3]
THIRD = Path(os.environ.get("R3_THIRD_PARTY") or next(
    (p / "third_party" for p in REPO.parents if (p / "third_party").is_dir()), REPO / "third_party"))
REF_DIR = REPO / "agent_v2" / "kg" / "validator" / "reference"
API = "https://generativelanguage.googleapis.com/v1beta"

SYSTEMS = {
    "ob": {"guide": REF_DIR / "ANNOTATION_GUIDE.md", "template": REF_DIR / "ob_human_TEMPLATE.yaml",
           "checkout": "microservices-demo-v0.9.0", "out": REF_DIR / "ob_a3.yaml",
           "skip": ["*/test/*", "*/tests/*", "*/node_modules/*", ".git/*"]},
    "tt": {"guide": REF_DIR / "ANNOTATION_GUIDE_TT.md", "template": REF_DIR / "tt_human_TEMPLATE.yaml",
           "checkout": "train-ticket-v0.1.0", "out": REF_DIR / "tt_a3.yaml",
           "skip": ["*/src/test/*", "old-docs/*", "*/node_modules/*", "ts-ui-dashboard/static/*", ".git/*"]},
}
TEXT_EXT = {".java", ".py", ".go", ".js", ".ts", ".cs", ".yml", ".yaml", ".conf", ".proto", ".xml",
            ".properties", ".json", ".sh", ".md", ".txt", ".gradle", ".mod", ".csproj", ".cfg", ".ini",
            ".html", ".toml", ""}
MAX_TURNS = 60
MAX_READ_LINES = 400
MAX_GREP_HITS = 150


# --- sandboxed read-only tools -----------------------------------------------------------
class Sandbox:
    def __init__(self, root: Path, skip: list[str]):
        self.root = root.resolve()
        self.skip = skip

    def _rel(self, p: Path) -> str:
        return p.relative_to(self.root).as_posix()

    def _skipped(self, rel: str) -> bool:
        return any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel + "/", pat) for pat in self.skip)

    def _resolve(self, path: str) -> Path:
        p = (self.root / (path or ".").lstrip("/\\")).resolve()
        if p != self.root and self.root not in p.parents:
            raise ValueError("path outside the code checkout")
        if p != self.root and self._skipped(self._rel(p)):
            raise ValueError("path excluded by the guide (tests, old docs, third-party or browser code)")
        return p

    def list_dir(self, path: str = ".") -> str:
        p = self._resolve(path)
        if not p.is_dir():
            return f"error: {path} is not a directory"
        rows = []
        for c in sorted(p.iterdir()):
            rel = self._rel(c)
            if self._skipped(rel):
                continue
            rows.append(rel + ("/" if c.is_dir() else f"  ({c.stat().st_size} bytes)"))
        return "\n".join(rows) or "(empty)"

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        p = self._resolve(path)
        if not p.is_file():
            return f"error: {path} is not a file"
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(1, int(start_line or 1))
        end = min(len(lines), int(end_line) if end_line else start + MAX_READ_LINES - 1,
                  start + MAX_READ_LINES - 1)
        body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))
        more = f"\n... ({len(lines)} lines in total; ask for start_line={end + 1} to continue)" if end < len(lines) else ""
        return f"{self._rel(p)} lines {start}-{end} of {len(lines)}\n{body}{more}"

    def grep(self, pattern: str, path: str = ".", file_glob: str | None = None) -> str:
        try:
            rx = re.compile(pattern)
        except re.error as e:
            return f"error: invalid regex: {e}"
        base = self._resolve(path)
        files = [base] if base.is_file() else sorted(f for f in base.rglob("*") if f.is_file())
        hits, n = [], 0
        for f in files:
            rel = self._rel(f)
            if self._skipped(rel) or f.suffix.lower() not in TEXT_EXT or f.stat().st_size > 2_000_000:
                continue
            if file_glob and not fnmatch.fnmatch(f.name, file_glob):
                continue
            try:
                for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if rx.search(line):
                        n += 1
                        if len(hits) < MAX_GREP_HITS:
                            hits.append(f"{rel}:{i}: {line.strip()[:240]}")
            except OSError:
                continue
        tail = f"\n... {n - len(hits)} more matches not shown; narrow the path or pattern" if n > len(hits) else ""
        return ("\n".join(hits) or "no matches") + tail


TOOLS = [{"functionDeclarations": [
    {"name": "list_dir", "description": "List a directory of the code checkout (paths relative to its root).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}},
    {"name": "read_file", "description": f"Read a file with line numbers, at most {MAX_READ_LINES} lines per call.",
     "parameters": {"type": "object", "properties": {
         "path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}},
         "required": ["path"]}},
    {"name": "grep", "description": "Search a Python regular expression in the checkout (or under a path); "
                                    "returns file:line: text.",
     "parameters": {"type": "object", "properties": {
         "pattern": {"type": "string"}, "path": {"type": "string"},
         "file_glob": {"type": "string", "description": "e.g. *.java"}}, "required": ["pattern"]}},
    {"name": "submit", "description": "Submit the final answer (YAML text) and stop.",
     "parameters": {"type": "object", "properties": {"yaml": {"type": "string"}}, "required": ["yaml"]}},
]}]


# --- Gemini REST client -------------------------------------------------------------------
def api_key() -> str:
    key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not key:
        env = REPO / ".env"
        for cand in (env, REPO.parents[1] / ".env"):
            if cand.exists():
                for line in cand.read_text(encoding="utf-8").splitlines():
                    m = re.match(r"\s*(GOOGLE_API_KEY|GEMINI_API_KEY)\s*=\s*(\S+)", line)
                    if m:
                        key = m.group(2).strip("'\"")
    if not key:
        sys.exit("no GOOGLE_API_KEY / GEMINI_API_KEY in the environment or .env")
    return key


def generate(model: str, body: dict[str, Any], retries: int = 6) -> dict[str, Any]:
    url = f"{API}/models/{model}:generateContent"
    for attempt in range(retries):
        r = requests.post(url, headers={"x-goog-api-key": api_key()}, json=body, timeout=600)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 429 and ("limit: 0" in r.text or "free_tier" in r.text):
            raise SystemExit(f"Gemini quota: this key has no quota for {model} (free tier without billing). "
                             f"{r.text[:300]}")
        if r.status_code in (429, 500, 503) and attempt < retries - 1:
            time.sleep(min(120, 10 * 2 ** attempt))
            continue
        raise RuntimeError(f"Gemini API {r.status_code}: {r.text[:500]}")
    raise RuntimeError("unreachable")


def list_models() -> list[dict[str, Any]]:
    r = requests.get(f"{API}/models", headers={"x-goog-api-key": api_key()}, params={"pageSize": 1000}, timeout=60)
    r.raise_for_status()
    return r.json().get("models", [])


PRICES = {"gemini-4-neon": (3.0, 15.0, 0.15), "gemini-4-carbon": (4.0, 20.0, 0.20),
          "gemini-4-hydrogen": (1.5, 7.5, 0.075)}  # USD per 1M tokens: input, output(+thinking), cached input
SPENT = {"usd": 0.0, "cap": None}


def charge(model: str, um: dict[str, Any]) -> None:
    pin, pout, pcache = PRICES.get(model, (4.0, 20.0, 0.2))
    cached = um.get("cachedContentTokenCount", 0)
    SPENT["usd"] += ((um.get("promptTokenCount", 0) - cached) * pin + cached * pcache
                     + (um.get("candidatesTokenCount", 0) + um.get("thoughtsTokenCount", 0)) * pout) / 1e6
    if SPENT["cap"] is not None and SPENT["usd"] > SPENT["cap"]:
        raise SystemExit(f"spend cap reached: ~{SPENT['usd']:.2f} USD > {SPENT['cap']} USD (resume later; "
                         "finished units are cached)")


class Agent:
    """One fresh conversation: tool loop until `submit`."""

    def __init__(self, model: str, sandbox: Sandbox, system_text: str, thinking_budget: int | None):
        self.model, self.sb, self.system_text = model, sandbox, system_text
        self.thinking_budget = thinking_budget
        self.usage = {"prompt": 0, "output": 0, "thoughts": 0, "calls": 0}

    def run(self, task: str, log: list[dict[str, Any]]) -> str:
        contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": task}]}]
        gen_cfg: dict[str, Any] = {"temperature": 1.0}
        if self.thinking_budget is not None:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": self.thinking_budget}
        for turn in range(MAX_TURNS):
            last = turn == MAX_TURNS - 1
            body = {"systemInstruction": {"parts": [{"text": self.system_text}]}, "contents": contents,
                    "tools": TOOLS, "generationConfig": gen_cfg}
            if last:
                body["toolConfig"] = {"functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": ["submit"]}}
            resp = generate(self.model, body)
            um = resp.get("usageMetadata", {})
            charge(self.model, um)
            self.usage["cached"] = self.usage.get("cached", 0) + um.get("cachedContentTokenCount", 0)
            self.usage["prompt"] += um.get("promptTokenCount", 0)
            self.usage["output"] += um.get("candidatesTokenCount", 0)
            self.usage["thoughts"] += um.get("thoughtsTokenCount", 0)
            self.usage["calls"] += 1
            cand = (resp.get("candidates") or [{}])[0]
            content = cand.get("content") or {"role": "model", "parts": []}
            content.setdefault("role", "model")
            contents.append(content)  # verbatim, keeps thought signatures
            calls = [p["functionCall"] for p in content.get("parts", []) if "functionCall" in p]
            print(f"[a3]   turn {turn}: {[c['name'] for c in calls] or 'text'} "
                  f"(prompt {um.get('promptTokenCount', 0)}, out {um.get('candidatesTokenCount', 0)}, "
                  f"think {um.get('thoughtsTokenCount', 0)})", file=sys.stderr, flush=True)
            log.append({"turn": turn, "calls": calls,
                        "text": "".join(p.get("text", "") for p in content.get("parts", [])
                                        if not p.get("thought"))[:2000]})
            if not calls:
                contents.append({"role": "user", "parts": [{"text":
                                 "Usa las herramientas para leer el codigo y termina llamando a submit."}]})
                continue
            responses = []
            for c in calls:
                name, args = c["name"], c.get("args") or {}
                if name == "submit":
                    return args.get("yaml", "")
                try:
                    out = getattr(self.sb, name)(**args)
                except Exception as e:  # tool misuse is reported back to the model
                    out = f"error: {e}"
                responses.append({"functionResponse": {"name": name, "response": {"result": out[:60_000]}}})
                log[-1].setdefault("tool_results_chars", []).append(len(out))
            contents.append({"role": "user", "parts": responses})
        raise RuntimeError("no submit within the turn limit")


# --- prompts --------------------------------------------------------------------------------
SYSTEM_PROMPT = """Eres un anotador experto en arquitectura de microservicios. Tu tarea es anotar,
a mano y SOLO desde el codigo fuente, la topologia de runtime de un sistema, siguiendo al pie de
la letra la guia de anotacion que se incluye abajo. Solo tienes acceso de lectura al codigo
upstream mediante las herramientas list_dir, read_file y grep. No existe otra fuente.

Reglas de trabajo:
- Cada entrada debe apoyarse en una linea de codigo que hayas leido con read_file o visto con grep.
  Si no encuentras la evidencia, la entrada no va.
- Verifica alcanzabilidad, destino y metodo/endpoint como pide la guia. Lee el codigo del servicio
  destino cuando la guia lo exija (por ejemplo, el controlador para el endpoint).
- Usa exactamente los nombres de nodo de la tabla de la guia.
- Se exhaustivo: recorre todos los archivos relevantes del servicio, no te detengas en el primer cliente.
- Al terminar llama a submit con un YAML que tenga solo las claves calls, dependencies, datastores
  y excluded (listas, con el formato de la plantilla). No agregues texto fuera del YAML.

=== GUIA DE ANOTACION ===
{guide}

=== PLANTILLA (formato de las entradas) ===
{template}
"""

UNIT_TASK = """Anota el servicio {name} (carpeta/carga de trabajo: {where}).

Incluye SOLO:
- calls y dependencies cuyo origen (src) es {name};
- datastores cuyo service es {name} (USES_DB y, si corresponde segun la guia, OWNS_DB: para decidir
  OWNS_DB busca el nombre del almacen en todo el codigo y la configuracion desplegada);
- excluded: lo que consideraste para {name} y descartaste, con el motivo.
Si {name} no hace ninguna llamada ni usa almacenes, devuelve listas vacias (y explica en excluded si
hay algo descartado). Termina con submit."""

VERIFY_TASK = """Dos anotadores independientes no coincidieron en la siguiente entrada, propuesta para el
servicio {name}:

{entry}

Verifica contra el codigo, siguiendo la guia, si esta entrada es correcta tal como esta escrita
(origen, destino, metodo/endpoint o relacion). Lee la evidencia y lo que haga falta (alcanzabilidad,
controlador destino, manifiestos). Llama a submit con un YAML de la forma:
decision: keep | drop
reason: "<una linea con la evidencia archivo:linea>"
"""


def nodes_from_guide(guide: str) -> list[tuple[str, str]]:
    """(name, where) rows of the node-name table of the guide (section 4)."""
    rows = []
    sec = guide.split("## 4.", 1)[1].split("\n## ", 1)[0]
    for line in sec.splitlines():
        m = re.match(r"\|\s*([A-Z][A-Za-z0-9]+)\s*\|\s*(.+?)\s*\|\s*$", line)
        if m and m.group(1) not in ("Nombre",):
            rows.append((m.group(1), m.group(2)))
    return rows


def is_datastore(where: str) -> bool:
    return "almacen" in where or "mongodb" in where or "mysql" in where


def parse_yaml(text: str) -> dict[str, Any]:
    t = text.strip()
    t = re.sub(r"^```(?:yaml)?\s*|\s*```$", "", t)
    doc = yaml.safe_load(t) or {}
    if not isinstance(doc, dict):
        raise ValueError("answer is not a YAML mapping")
    return {k: list(doc.get(k) or []) for k in ("calls", "dependencies", "datastores", "excluded")} | \
        ({"decision": doc["decision"], "reason": doc.get("reason")} if "decision" in doc else {})


def key_of(kind: str, e: dict[str, Any]) -> tuple:
    if kind == "calls":
        return (kind, e.get("src"), e.get("dst"), str(e.get("method", "")).strip())
    if kind == "dependencies":
        return (kind, e.get("src"), e.get("dst"))
    return (kind, e.get("service"), e.get("datastore"), e.get("relation"))


def run_unit(name: str, where: str, args, sb: Sandbox, sys_text: str, cache: Path) -> dict[str, Any]:
    out = cache / f"{name}.json"
    if out.exists():
        return json.loads(out.read_text(encoding="utf-8"))
    runs, logs, usage = [], [], []
    task = UNIT_TASK.format(name=name, where=where)
    for i in range(2):
        agent = Agent(args.model, sb, sys_text, args.thinking_budget)
        log: list[dict[str, Any]] = []
        for attempt in range(3):
            try:
                runs.append(parse_yaml(agent.run(task, log)))
                break
            except (ValueError, yaml.YAMLError, RuntimeError) as e:
                log.append({"error": str(e)})
                if attempt == 2:
                    raise
        logs.append(log)
        usage.append(agent.usage)
    merged: dict[str, list] = {"calls": [], "dependencies": [], "datastores": [], "excluded": []}
    verifications = []
    for kind in ("calls", "dependencies", "datastores"):
        a = {key_of(kind, e): e for e in runs[0][kind]}
        b = {key_of(kind, e): e for e in runs[1][kind]}
        for k in sorted(set(a) | set(b), key=str):
            entry = a.get(k) or b.get(k)
            if k in a and k in b:
                merged[kind].append(entry)
                continue
            agent = Agent(args.model, sb, sys_text, args.thinking_budget)
            log = []
            dec = parse_yaml(agent.run(VERIFY_TASK.format(name=name, entry=yaml.safe_dump(
                {kind: [entry]}, allow_unicode=True, sort_keys=False)), log))
            usage.append(agent.usage)
            verifications.append({"kind": kind, "entry": entry, "found_by": "run1" if k in a else "run2",
                                  "decision": dec.get("decision"), "reason": dec.get("reason"), "log": log})
            if str(dec.get("decision")).strip().lower() == "keep":
                merged[kind].append(entry)
            else:
                merged["excluded"].append({"item": f"{kind}: {json.dumps(entry, ensure_ascii=False)}",
                                           "reason": f"descartada en verificacion: {dec.get('reason')}"})
    seen = set()
    for e in runs[0]["excluded"] + runs[1]["excluded"]:
        k = str(e.get("item"))
        if k not in seen:
            seen.add(k)
            merged["excluded"].append(e)
    res = {"unit": name, "runs": runs, "merged": merged, "verifications": verifications,
           "logs": logs, "usage": usage, "model": args.model}
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def write_annotation(system: str, cfg: dict[str, Any], results: list[dict[str, Any]], model: str) -> Path:
    tpl = yaml.safe_load(cfg["template"].read_text(encoding="utf-8"))
    doc = {"system": tpl["system"],
           "annotator": f"A3 (blind LLM agent, {model}, read-only tools on the upstream code; "
                        "two runs per service plus verification of disagreements)",
           "annotated_on": dt.date.today().isoformat(), "source_commit": tpl["source_commit"],
           "calls": [], "dependencies": [], "datastores": [], "excluded": []}
    for r in results:
        for k in ("calls", "dependencies", "datastores", "excluded"):
            doc[k].extend(r["merged"][k])
    header = (f"# Anotacion independiente A3 de {tpl['system']}, generada por "
              f"agent_v2/kg/annotate/llm_annotator.py con {model}.\n"
              "# Ciega por construccion: el modelo solo recibio la guia y herramientas de lectura sobre el\n"
              "# checkout upstream. Transcripciones y tokens en experiments/v2/kg_annotation_a3/.\n\n")
    cfg["out"].write_text(header + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=200),
                          encoding="utf-8")
    return cfg["out"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--system", choices=sorted(SYSTEMS))
    ap.add_argument("--model")
    ap.add_argument("--units", help="comma-separated node names (default: every service of the guide)")
    ap.add_argument("--thinking-budget", type=int, default=None)
    ap.add_argument("--max-usd", type=float, default=None, help="stop when the estimated spend exceeds this")
    ap.add_argument("--list-models", action="store_true")
    ap.add_argument("--no-write", action="store_true", help="run units, do not write <system>_a3.yaml")
    args = ap.parse_args(argv)
    if args.list_models:
        for m in list_models():
            if "generateContent" in m.get("supportedGenerationMethods", []):
                print(m["name"].split("/")[-1], m.get("inputTokenLimit"), m.get("outputTokenLimit"),
                      m.get("displayName"), sep="\t")
        return 0
    if not (args.system and args.model):
        ap.error("--system and --model are required")
    SPENT["cap"] = args.max_usd
    cfg = SYSTEMS[args.system]
    guide = cfg["guide"].read_text(encoding="utf-8")
    sb = Sandbox(THIRD / cfg["checkout"], cfg["skip"])
    sys_text = SYSTEM_PROMPT.format(guide=guide, template=cfg["template"].read_text(encoding="utf-8"))
    nodes = [(n, w) for n, w in nodes_from_guide(guide) if not is_datastore(w)]
    if args.units:
        want = set(args.units.split(","))
        nodes = [x for x in nodes if x[0] in want]
    cache = REPO / "experiments" / "v2" / "kg_annotation_a3" / args.system / args.model
    cache.mkdir(parents=True, exist_ok=True)
    results = []
    for name, where in nodes:
        t0 = time.time()
        r = run_unit(name, where, args, sb, sys_text, cache)
        tok = sum(u["prompt"] + u["output"] + u["thoughts"] for u in r["usage"])
        print(f"[a3] {name}: calls {len(r['merged']['calls'])}, ds {len(r['merged']['datastores'])}, "
              f"verified {len(r['verifications'])}, tokens {tok}, {time.time() - t0:.0f}s, "
              f"spent so far ~{SPENT['usd']:.2f} USD", flush=True)
        results.append(r)
    if not args.no_write and not args.units:
        print(f"[a3] wrote {write_annotation(args.system, cfg, results, args.model)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
