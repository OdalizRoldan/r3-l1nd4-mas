"""REST helpers shared by S2 (client calls) and S3 (controller mappings).

A REST method of a workload is identified by its endpoint as the server
declares it: `"<VERB> <path template>"`, e.g. `GET /api/v1/orderservice/order/{orderId}`
(class-level prefix + method-level mapping, as Spring MVC routes it). This is
also the shape of the `http.route` an OpenTelemetry server span carries, so a
future S4 for REST systems can use the same identifier.

Client URLs are evaluated from the AST into a template where every
non-constant part is the HOLE character; a path segment that contains a hole
matches only a path variable of the server template (it cannot be proven equal
to a literal segment).
"""
from __future__ import annotations

import re
from itertools import product
from typing import Any, Callable, Iterable
from urllib.parse import urlparse

HOLE = "\x00"
VERBS = ("GET", "POST", "PUT", "DELETE", "PATCH")
MAX_VALUES = 16      # cap on the alternatives of one URL expression
MAX_DEPTH = 6        # cap on identifier indirections


# --- templates ---------------------------------------------------------------
_REGEX_VAR = re.compile(r"\{(\w+):[^{}]*\}")
PREFIX = "**"        # last segment of a prefix route (gorilla/mux PathPrefix): any rest


def join_path(prefix: str, path: str) -> str:
    """Normalised route template. A path variable with a regex (`{id:.*}`, Spring and
    gorilla/mux) is written by its name only (`{id}`): the regex restricts what the
    variable accepts, not which endpoint it is."""
    p = "/" + "/".join(s for s in (prefix + "/" + path).split("/") if s)
    return _REGEX_VAR.sub(r"{\1}", p)


def prefix_path(prefix: str) -> str:
    """Template of a prefix route: `/customers` -> `/customers/**`, `/` -> `/**`."""
    return join_path(prefix, PREFIX)


def method_id(verb: str, path: str) -> str:
    return f"{verb} {path}"


def split_method_id(mid: str) -> tuple[str, str]:
    verb, _, path = mid.partition(" ")
    return verb, path


def _segments(path: str) -> list[str]:
    return [s for s in path.split("?", 1)[0].split("/") if s]


def match_endpoint(verb: str, client_path: str, endpoints: Iterable[str]) -> list[str]:
    """Endpoints (method ids) of the callee that a client (verb, path) can reach.

    Same verb, same number of segments; a literal client segment equals a
    literal server segment or fills a path variable; a client segment with a
    hole fills a path variable only. Among the matches, the most specific ones
    (most literal-to-literal segments) win, as in Spring's own ordering.

    A prefix route (template ending in `/**`, gorilla/mux `PathPrefix`) matches a
    client path that starts with its segments and may continue; at equal
    literal count an exact-length template wins over a prefix route.
    """
    cs = _segments(client_path)
    scored: list[tuple[tuple[int, int], str]] = []
    for mid in endpoints:
        v, tpl = split_method_id(mid)
        if v != verb:
            continue
        ts = _segments(tpl)
        exact = 1
        if ts and ts[-1] == PREFIX:      # prefix route: the client path may continue
            ts, exact = ts[:-1], 0
            if len(cs) < len(ts):
                continue
        elif len(ts) != len(cs):
            continue
        score, ok = 0, True
        for c, t in zip(cs, ts):
            if t.startswith("{") and t.endswith("}"):
                continue
            if HOLE in c or c != t:
                ok = False
                break
            score += 1
        if ok:
            scored.append(((score, exact), mid))
    if not scored:
        return []
    best = max(s for s, _ in scored)
    return sorted(m for s, m in scored if s == best)


def parse_url(url: str) -> tuple[str, str] | None:
    """(host, path) of an absolute http(s) URL template, or None."""
    if not re.match(r"^https?://", url):
        return None
    head = url.split("/", 3)
    netloc = head[2] if len(head) > 2 else ""
    if HOLE in netloc:
        return None
    host = urlparse("http://" + netloc).hostname
    if not host:
        return None
    path = "/" + head[3] if len(head) > 3 else "/"
    return host, path


def printable(t: str) -> str:
    return t.replace(HOLE, "{}")


# --- expression evaluation over tree-sitter ASTs ----------------------------------
def _txt(n) -> str:
    return n.text.decode("utf-8", "replace") if n is not None else ""


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def _enclosing(node, types: set[str]):
    n = node.parent
    while n is not None and n.type not in types:
        n = n.parent
    return n


LANG = {
    "java": {
        "string": {"string_literal"}, "concat": "binary_expression", "paren": "parenthesized_expression",
        "ident": {"identifier"}, "scope": {"method_declaration", "constructor_declaration", "lambda_expression"},
        "class": {"class_declaration", "interface_declaration", "enum_declaration"},
    },
    "python": {
        "string": {"string"}, "concat": "binary_operator", "paren": "parenthesized_expression",
        "ident": {"identifier"}, "scope": {"function_definition"}, "class": {"class_definition"},
    },
}


def _string_value(n, lang: str) -> str:
    raw = _txt(n)
    if lang == "python":
        raw = re.sub(r"^[rRbBuUfF]{0,2}", "", raw)
        for q in ('"""', "'''", '"', "'"):
            if raw.startswith(q) and raw.endswith(q) and len(raw) >= 2 * len(q):
                return raw[len(q):-len(q)]
        return raw
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        return raw[1:-1]
    return raw


def _bindings(name: str, scope, lang: str) -> list:
    """Right-hand sides bound to `name` inside `scope` (declarations and assignments)."""
    out = []
    if scope is None:
        return out
    for n in _walk(scope):
        if lang == "java":
            if n.type == "variable_declarator" and _txt(n.child_by_field_name("name")) == name:
                v = n.child_by_field_name("value")
                if v is not None:
                    out.append(v)
            elif n.type == "assignment_expression":
                left = n.child_by_field_name("left")
                if left is not None and _txt(left).removeprefix("this.") == name:
                    out.append(n.child_by_field_name("right"))
        else:
            if n.type == "assignment" and _txt(n.child_by_field_name("left")) == name:
                r = n.child_by_field_name("right")
                if r is not None:
                    out.append(r)
    return [x for x in out if x is not None]


def _class_fields(name: str, node, lang: str) -> list:
    cls = _enclosing(node, LANG[lang]["class"])
    out = []
    while cls is not None:
        body = cls.child_by_field_name("body")
        for c in (body.children if body is not None else []):
            if lang == "java" and c.type == "field_declaration":
                for d in c.children:
                    if d.type == "variable_declarator" and _txt(d.child_by_field_name("name")) == name:
                        v = d.child_by_field_name("value")
                        if v is not None:
                            out.append(v)
        if out:
            break
        cls = _enclosing(cls, LANG[lang]["class"])
    return out


def evaluate(expr, lang: str, depth: int = 0) -> list[str]:
    """All string templates an expression can take (HOLE for unknown parts)."""
    syn = LANG[lang]
    if expr is None:
        return [HOLE]
    t = expr.type
    if t in syn["string"]:
        if lang == "python" and any(c.type == "interpolation" for c in expr.children):
            return [re.sub(r"\{[^}]*\}", HOLE, _string_value(expr, lang))]
        return [_string_value(expr, lang)]
    if t == syn["paren"]:
        inner = [c for c in expr.named_children]
        return evaluate(inner[0], lang, depth) if inner else [HOLE]
    if t == syn["concat"]:
        op = expr.child_by_field_name("operator")
        if op is not None and _txt(op) != "+":
            return [HOLE]
        left = evaluate(expr.child_by_field_name("left"), lang, depth)
        right = evaluate(expr.child_by_field_name("right"), lang, depth)
        return _cap([a + b for a, b in product(left, right)])
    if (t in syn["ident"] or (lang == "java" and t == "field_access"
                              and _txt(expr.child_by_field_name("object")) == "this")) and depth < MAX_DEPTH:
        name = _txt(expr) if t in syn["ident"] else _txt(expr.child_by_field_name("field"))
        scope = _enclosing(expr, syn["scope"])
        rhs = _bindings(name, scope, lang) or _class_fields(name, expr, lang)
        if not rhs:
            return [HOLE]
        vals: list[str] = []
        for r in rhs:
            vals.extend(evaluate(r, lang, depth + 1))
        # `String url = "";` followed by branch assignments: the empty initial
        # value is never used as a URL.
        nonempty = [v for v in vals if v]
        return _cap(sorted(set(nonempty or vals)))
    return [HOLE]


def _cap(vals: list[str]) -> list[str]:
    seen, out = set(), []
    for v in vals:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out[:MAX_VALUES]


# --- REST client call sites ----------------------------------------------------------
def java_rest_calls(root, spec: dict[str, Any]) -> Iterable[dict[str, Any]]:
    """Call sites of the profile's REST client (Java). spec:
        receiver: regex on the receiver text (e.g. '(?i)^(this\\.)?resttemplate$')
        methods: {exchange: arg, getForObject: GET, ...}  ('arg' = verb from the
                 HttpMethod.<VERB> argument at position `verb_arg`)
        verb_arg: index of the verb argument for 'arg' methods (default 1)
    """
    recv = re.compile(spec["receiver"])
    methods: dict[str, str] = spec["methods"]
    for n in _walk(root):
        if n.type != "method_invocation":
            continue
        name = _txt(n.child_by_field_name("name"))
        obj = n.child_by_field_name("object")
        if name not in methods or obj is None or not recv.search(_txt(obj)):
            continue
        args = [a for a in n.child_by_field_name("arguments").named_children]
        if not args:
            continue
        verb = methods[name]
        if verb == "arg":
            i = spec.get("verb_arg", 1)
            va = args[i] if len(args) > i else None
            verb = _txt(va.child_by_field_name("field")) if va is not None and va.type == "field_access" else None
        yield {"line": n.start_point[0] + 1, "verb": verb, "urls": evaluate(args[0], "java"),
               "client": f"{_txt(obj)}.{name}"}


def python_rest_calls(root, spec: dict[str, Any]) -> Iterable[dict[str, Any]]:
    """Call sites of the profile's REST clients (Python). spec:
        functions: {"urllib.request.Request": GET, "requests.post": POST, ...}
        url_keyword: name of the URL keyword argument (default 'url')
    """
    funcs: dict[str, str] = spec["functions"]
    kw = spec.get("url_keyword", "url")
    for n in _walk(root):
        if n.type != "call":
            continue
        fn = re.sub(r"\s+", "", _txt(n.child_by_field_name("function")))
        verb = next((v for f, v in funcs.items() if fn == f or fn.endswith("." + f)), None)
        if verb is None:
            continue
        args = n.child_by_field_name("arguments")
        url = None
        for a in (args.named_children if args is not None else []):
            if a.type == "keyword_argument" and _txt(a.child_by_field_name("name")) == kw:
                url = a.child_by_field_name("value")
                break
        if url is None:
            pos = [a for a in (args.named_children if args is not None else []) if a.type != "keyword_argument"]
            url = pos[0] if pos else None
        if url is None:
            continue
        yield {"line": n.start_point[0] + 1, "verb": verb, "urls": evaluate(url, "python"), "client": fn}


REST_CALLS: dict[str, Callable[[Any, dict[str, Any]], Iterable[dict[str, Any]]]] = {
    "java": java_rest_calls,
    "python": python_rest_calls,
}


# --- Spring MVC controller mappings (S3) ----------------------------------------------
MAPPING_VERB = {"GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT",
                "DeleteMapping": "DELETE", "PatchMapping": "PATCH"}
CONTROLLER = {"RestController", "Controller"}


def _annotations(node) -> list:
    mods = next((c for c in node.children if c.type == "modifiers"), None)
    return [c for c in (mods.children if mods is not None else []) if c.type in ("annotation", "marker_annotation")]


def _ann_name(a) -> str:
    return _txt(a.child_by_field_name("name")).rsplit(".", 1)[-1]


def _ann_paths(a) -> list[str] | None:
    """Path values of a mapping annotation; [""] when it has none."""
    args = a.child_by_field_name("arguments")
    if args is None:
        return [""]
    vals = []
    for c in args.named_children:
        if c.type == "element_value_pair":
            if _txt(c.child_by_field_name("key")) not in ("value", "path"):
                continue
            c = c.child_by_field_name("value")
        if c is None:
            continue
        if c.type == "string_literal":
            vals.append(_string_value(c, "java"))
        elif c.type == "element_value_array_initializer":
            vals.extend(_string_value(x, "java") for x in c.named_children if x.type == "string_literal")
        else:
            return None  # a constant or expression: not resolved
    return vals or [""]


def _ann_request_methods(a) -> list[str]:
    args = a.child_by_field_name("arguments")
    out = []
    for c in (args.named_children if args is not None else []):
        if c.type == "element_value_pair" and _txt(c.child_by_field_name("key")) == "method":
            out.extend(re.findall(r"RequestMethod\.(\w+)", _txt(c.child_by_field_name("value"))))
    return out


def spring_endpoints(root) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Endpoints declared by Spring MVC controllers in one Java file.
    Returns (endpoints, unresolved) with endpoint = {verb, path, line, handler}."""
    eps, unresolved = [], []
    for cls in _walk(root):
        if cls.type != "class_declaration":
            continue
        anns = _annotations(cls)
        if not any(_ann_name(a) in CONTROLLER for a in anns):
            continue
        prefixes = [""]
        for a in anns:
            if _ann_name(a) == "RequestMapping":
                prefixes = _ann_paths(a) or [""]
        cname = _txt(cls.child_by_field_name("name"))
        body = cls.child_by_field_name("body")
        for m in (body.children if body is not None else []):
            if m.type != "method_declaration":
                continue
            for a in _annotations(m):
                an = _ann_name(a)
                if an in MAPPING_VERB:
                    verbs = [MAPPING_VERB[an]]
                elif an == "RequestMapping":
                    verbs = _ann_request_methods(a)
                    if not verbs:
                        unresolved.append({"handler": f"{cname}.{_txt(m.child_by_field_name('name'))}",
                                           "line": m.start_point[0] + 1, "reason": "RequestMapping without method"})
                        continue
                else:
                    continue
                paths = _ann_paths(a)
                if paths is None:
                    unresolved.append({"handler": f"{cname}.{_txt(m.child_by_field_name('name'))}",
                                       "line": a.start_point[0] + 1, "reason": "mapping path is not a literal"})
                    continue
                for pre in prefixes:
                    for p in paths:
                        for v in verbs:
                            eps.append({"verb": v, "path": join_path(pre, p), "line": a.start_point[0] + 1,
                                        "handler": f"{cname}.{_txt(m.child_by_field_name('name'))}"})
    return eps, unresolved


# --- Spring Data REST repositories (S3, spec 008 RCE-040) ---------------------------------
# A repository interface annotated @RepositoryRestResource is served by Spring Data REST
# itself: there is no controller to parse. Its endpoints follow the framework defaults:
# collection and item resources plus one search resource per query method. Base path =
# the annotation's `path`, else the domain type uncapitalised and pluralised with "s"
# (Spring uses the Evo Inflector; "s" is exact for the type names met so far and the
# profile is the place to check a new system). `exported = false` exports nothing.
SDR_COLLECTION = ("GET", "POST")
SDR_ITEM = ("GET", "PUT", "PATCH", "DELETE")


def _ann_value(a, key: str) -> str | None:
    args = a.child_by_field_name("arguments")
    for c in (args.named_children if args is not None else []):
        if c.type == "element_value_pair" and _txt(c.child_by_field_name("key")) == key:
            v = c.child_by_field_name("value")
            return _string_value(v, "java") if v is not None and v.type == "string_literal" else _txt(v)
    return None


def _domain_type(iface) -> str | None:
    for c in iface.children:
        if c.type == "extends_interfaces":
            for n in _walk(c):
                if n.type == "type_arguments":
                    first = next((x for x in n.named_children), None)
                    return _txt(first).split("<", 1)[0] if first is not None else None
    return None


def spring_data_rest_endpoints(root) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    eps, unresolved = [], []
    for iface in _walk(root):
        if iface.type != "interface_declaration":
            continue
        ann = next((a for a in _annotations(iface) if _ann_name(a) == "RepositoryRestResource"), None)
        if ann is None or (_ann_value(ann, "exported") or "").strip() == "false":
            continue
        iname = _txt(iface.child_by_field_name("name"))
        base = _ann_value(ann, "path")
        if not base:
            dom = _domain_type(iface)
            if not dom:
                unresolved.append({"handler": iname, "line": iface.start_point[0] + 1,
                                   "reason": "repository without path and without a domain type"})
                continue
            base = dom[0].lower() + dom[1:] + "s"
        line = ann.start_point[0] + 1
        for v in SDR_COLLECTION:
            eps.append({"verb": v, "path": join_path(base, ""), "line": line, "handler": f"{iname} (collection)"})
        for v in SDR_ITEM:
            eps.append({"verb": v, "path": join_path(base, "{id}"), "line": line, "handler": f"{iname} (item)"})
        body = iface.child_by_field_name("body")
        searches = []
        for m in (body.children if body is not None else []):
            if m.type != "method_declaration":
                continue
            rr = next((a for a in _annotations(m) if _ann_name(a) == "RestResource"), None)
            if rr is not None and (_ann_value(rr, "exported") or "").strip() == "false":
                continue
            mname = _txt(m.child_by_field_name("name"))
            sp = (_ann_value(rr, "path") if rr is not None else None) or mname
            searches.append((sp, m.start_point[0] + 1, mname))
        if searches:
            eps.append({"verb": "GET", "path": join_path(base, "search"), "line": line,
                        "handler": f"{iname} (search index)"})
        for sp, ln, mname in searches:
            eps.append({"verb": "GET", "path": join_path(base, "search/" + sp), "line": ln,
                        "handler": f"{iname}.{mname}"})
    return eps, unresolved


# --- gorilla/mux routes in Go (S3, spec 008 RCE-040) -----------------------------------------
# `r.Methods("GET").Path("/catalogue")` and `r.Methods("GET").PathPrefix("/customers")`.
# A PathPrefix route is written with a trailing `/**` (PREFIX). A route without `Methods`
# (`r.Handle("/metrics", ...)`) has no verb and is logged as unresolved.
def _go_string(n) -> str | None:
    if n is None:
        return None
    if n.type == "interpreted_string_literal":
        return _txt(n)[1:-1]
    if n.type == "raw_string_literal":
        return _txt(n)[1:-1]
    return None


def _go_selector_call(n):
    """(field name, operand, argument nodes) of `operand.field(args)`, else None."""
    if n is None or n.type != "call_expression":
        return None
    fn = n.child_by_field_name("function")
    if fn is None or fn.type != "selector_expression":
        return None
    args = n.child_by_field_name("arguments")
    return (_txt(fn.child_by_field_name("field")), fn.child_by_field_name("operand"),
            [a for a in (args.named_children if args is not None else [])])


def gorilla_mux_endpoints(root) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    eps, unresolved = [], []
    for n in _walk(root):
        sc = _go_selector_call(n)
        if sc is None:
            continue
        field, operand, args = sc
        if field not in ("Path", "PathPrefix", "Handle", "HandleFunc"):
            continue
        path = _go_string(args[0]) if args else None
        line = n.start_point[0] + 1
        if field in ("Handle", "HandleFunc"):
            inner = _go_selector_call(operand)
            if inner is None or inner[0] not in ("Methods",):
                unresolved.append({"handler": f"{field}({path!r})", "line": line,
                                   "reason": "route without Methods: no verb"})
            continue
        inner = _go_selector_call(operand)
        verbs = [_go_string(a) for a in inner[2]] if inner is not None and inner[0] == "Methods" else []
        if path is None or not verbs or None in verbs:
            unresolved.append({"handler": f"{field}({path!r})", "line": line,
                               "reason": "route path or verb is not a literal"})
            continue
        tpl = prefix_path(path) if field == "PathPrefix" else join_path(path, "")
        for v in verbs:
            eps.append({"verb": v.upper(), "path": tpl, "line": line, "handler": f"{field}({path})"})
    return eps, unresolved
