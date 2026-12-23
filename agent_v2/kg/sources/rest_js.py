"""REST client calls in JavaScript (Node.js), S2 (spec 008 RCE-040, Sock Shop front-end).

Same contract as the Java and Python helpers of `rest.py`: every call site of a
client function declared in the profile yields `{line, verb, urls, client}`, where
`urls` are the string templates the URL argument can take (HOLE for unknown parts).

Client call shapes (profile `code.javascript.rest_client`):

    functions: {request: GET, "request.get": GET, "request.post": POST,
                "helpers.simpleHttpRequest": GET}
    options_url_keys: [uri, url]      # request(options, cb) with options = {uri, method}
    options_verb_key: method

The first argument is either the URL expression or an options object (literal or a
name bound to one); for an options object the URL is its `uri`/`url` property and the
verb its `method` property (default: the function's verb).

URL evaluation on the AST (no regex over source text):
- string literals, template strings (substitutions become HOLE), `+` concatenation;
- identifiers: every value bound to the name (declarations and assignments) in the
  innermost enclosing function that binds it, walking out to the program; one
  alternative per binding (no alternative is dropped: `var domain = ""` and a later
  `domain = "." + arg` are both real configurations);
- `x.prop` where `x` is bound to `require("./relative/module")`: the `prop` entry of
  that module's `module.exports = {...}` object, evaluated in that module;
- `util.format(fmt, ...)`: each `%s`/`%d` replaced by the next argument's values;
- anything else (calls, request data such as `req.params.id`) is HOLE.

An alternative `http://host.<HOLE>/...` is dropped when `http://host/...` is also an
alternative (the hole is an optional domain suffix of the same host;
drop_domain_variants).
"""
from __future__ import annotations

import re
from itertools import product
from pathlib import Path
from typing import Any, Callable, Iterable

from agent_v2.kg.sources.rest import HOLE, MAX_DEPTH, _cap

SCOPES = {"function_declaration", "function_expression", "function", "arrow_function",
          "method_definition", "generator_function_declaration", "program"}
_FMT = re.compile(r"%[sdj]")


def _txt(n) -> str:
    return n.text.decode("utf-8", "replace") if n is not None else ""


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def _scope_chain(node):
    n = node.parent
    while n is not None:
        if n.type in SCOPES:
            yield n
        n = n.parent


class Module:
    """One parsed JavaScript file plus a cache of the modules it requires."""

    def __init__(self, path: Path, root, parser, cache: dict[Path, "Module"] | None = None):
        self.path, self.root, self.parser = path, root, parser
        self.cache = cache if cache is not None else {}
        self.cache[path.resolve()] = self

    def required(self, spec: str) -> "Module | None":
        if not spec.startswith("."):
            return None  # package, not a file of this service
        base = (self.path.parent / spec)
        for cand in (base.with_suffix(".js") if base.suffix != ".js" else base, base / "index.js"):
            cand = cand.resolve()
            if cand in self.cache:
                return self.cache[cand]
            if cand.is_file():
                return Module(cand, self.parser.parse(cand.read_bytes()).root_node, self.parser, self.cache)
        return None

    def exports(self, prop: str) -> list:
        """Value nodes of `module.exports = {prop: ...}` in this module."""
        out = []
        for n in _walk(self.root):
            if n.type != "assignment_expression" or _txt(n.child_by_field_name("left")) != "module.exports":
                continue
            obj = n.child_by_field_name("right")
            if obj is not None and obj.type == "object":
                v = _object_value(obj, (prop,))
                if v is not None:
                    out.append(v)
        return out


def _key(pair) -> str:
    k = pair.child_by_field_name("key")
    t = _txt(k)
    return t[1:-1] if k is not None and k.type == "string" else t


def _object_value(obj, keys: Iterable[str]):
    keys = tuple(keys)
    for c in obj.named_children:
        if c.type == "pair" and _key(c) in keys:
            return c.child_by_field_name("value")
    return None


def _bindings(name: str, scope) -> list:
    out = []
    for n in _walk(scope):
        if n.type == "variable_declarator" and _txt(n.child_by_field_name("name")) == name:
            v = n.child_by_field_name("value")
            if v is not None:
                out.append(v)
        elif n.type == "assignment_expression" and _txt(n.child_by_field_name("left")) == name:
            v = n.child_by_field_name("right")
            if v is not None:
                out.append(v)
    return out


def resolve_name(name: str, at) -> list:
    """Value nodes bound to `name`, from the innermost enclosing scope that binds it."""
    for scope in _scope_chain(at):
        found = _bindings(name, scope)
        if found:
            return found
    return []


def _string(n) -> str | None:
    if n.type == "string":
        return _txt(n)[1:-1]
    if n.type == "template_string":
        parts = []
        for c in n.children:
            if c.type == "template_substitution":
                parts.append(HOLE)
            elif c.type == "string_fragment":
                parts.append(_txt(c))
        return "".join(parts)
    return None


def _require_spec(n) -> str | None:
    """`require("x")` -> "x"."""
    if n is None or n.type != "call_expression" or _txt(n.child_by_field_name("function")) != "require":
        return None
    args = n.child_by_field_name("arguments")
    first = args.named_children[0] if args is not None and args.named_children else None
    return _string(first) if first is not None else None


def evaluate(expr, mod: Module, depth: int = 0) -> list[str]:
    if expr is None:
        return [HOLE]
    t = expr.type
    s = _string(expr)
    if s is not None:
        return [s]
    if t == "parenthesized_expression":
        inner = expr.named_children
        return evaluate(inner[0], mod, depth) if inner else [HOLE]
    if t == "binary_expression":
        if _txt(expr.child_by_field_name("operator")) != "+":
            return [HOLE]
        left = evaluate(expr.child_by_field_name("left"), mod, depth)
        right = evaluate(expr.child_by_field_name("right"), mod, depth)
        return _cap([a + b for a, b in product(left, right)])
    if depth >= MAX_DEPTH:
        return [HOLE]
    if t == "identifier":
        vals: list[str] = []
        for v in resolve_name(_txt(expr), expr):
            vals.extend(evaluate(v, mod, depth + 1))
        return _cap(vals) or [HOLE]
    if t == "member_expression":
        obj, prop = expr.child_by_field_name("object"), _txt(expr.child_by_field_name("property"))
        if obj is not None and obj.type == "identifier":
            vals = []
            for b in resolve_name(_txt(obj), obj):
                spec = _require_spec(b)
                other = mod.required(spec) if spec else None
                if other is None:
                    continue
                for v in other.exports(prop):
                    vals.extend(evaluate(v, other, depth + 1))
            if vals:
                return _cap(vals)
        return [HOLE]
    if t == "call_expression" and _txt(expr.child_by_field_name("function")) == "util.format":
        args = expr.child_by_field_name("arguments")
        a = [x for x in (args.named_children if args is not None else [])]
        if not a:
            return [HOLE]
        out = []
        for fmt in evaluate(a[0], mod, depth + 1):
            pieces = _FMT.split(fmt)
            alts = [evaluate(x, mod, depth + 1) for x in a[1:len(pieces)]]
            alts += [[HOLE]] * (len(pieces) - 1 - len(alts))
            for combo in product(*alts):
                out.append("".join(p + (combo[i] if i < len(combo) else "") for i, p in enumerate(pieces)))
        return _cap(out)
    return [HOLE]


_DOMAIN_VARIANT = re.compile(r"^(https?://[a-z0-9-]+)\." + HOLE + r"(.*)$", re.S)


def drop_domain_variants(urls: list[str]) -> list[str]:
    """Drop `http://host.<HOLE>...` when `http://host...` is also an alternative: the
    hole is an optional DNS domain suffix (front-end `--domain`), the same workload."""
    have = set(urls)
    out = []
    for u in urls:
        m = _DOMAIN_VARIANT.match(u)
        if m and m.group(1) + m.group(2) in have:
            continue
        out.append(u)
    return out


def _options(arg, mod: Module) -> list:
    """Options object literals an argument can be (literal or a bound name)."""
    if arg.type == "object":
        return [arg]
    if arg.type == "identifier":
        return [v for v in resolve_name(_txt(arg), arg) if v.type == "object"]
    return []


def js_rest_calls(root, spec: dict[str, Any], path: Path, parser) -> Iterable[dict[str, Any]]:
    funcs: dict[str, str] = spec["functions"]
    url_keys = tuple(spec.get("options_url_keys", ("uri", "url")))
    verb_key = spec.get("options_verb_key", "method")
    mod = Module(path, root, parser)
    for n in _walk(root):
        if n.type != "call_expression":
            continue
        fn = re.sub(r"\s+", "", _txt(n.child_by_field_name("function")))
        if fn not in funcs:
            continue
        args = n.child_by_field_name("arguments")
        first = args.named_children[0] if args is not None and args.named_children else None
        if first is None:
            continue
        opts = _options(first, mod)
        line = n.start_point[0] + 1
        if not opts:
            yield {"line": line, "verb": funcs[fn], "urls": drop_domain_variants(evaluate(first, mod)),
                   "client": fn}
            continue
        for o in opts:
            u = _object_value(o, url_keys)
            vnode = _object_value(o, (verb_key,))
            verb = funcs[fn]
            if vnode is not None:
                vs = _string(vnode)
                verb = vs.upper() if vs and HOLE not in vs else None
            yield {"line": line, "verb": verb,
                   "urls": drop_domain_variants(evaluate(u, mod)) if u is not None else [HOLE], "client": fn}


REST_CALLS_JS: dict[str, Callable[..., Iterable[dict[str, Any]]]] = {"javascript": js_rest_calls}
