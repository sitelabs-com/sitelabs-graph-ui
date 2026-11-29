#!/usr/bin/env python3
# Copyright 2026 Sitelabs.com
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""A sample graph server for trying the page on its own (docs/sample-graph.md):

    python sample/server.py                    # http://127.0.0.1:5055/console
    python sample/server.py --people 2000      # and 2,000 more people, for trying big graphs
    python sample/server.py --port 8000 --graph my-graph.json

It serves ui/console.html from this checkout (edit it, reload the browser), the libraries, and the
paths the page calls (docs/server-contract.md), over sample/graph.json. The standard library only.

It is not an openCypher engine. It understands what the page itself sends, and queries of this shape:

    [EXPLAIN] MATCH [p =] (a:Label {key: value})[-[r:TYPE]->(b:Label)]
    [WHERE a.key = value AND id(b) = $id AND a:Label ...]
    [[OPTIONAL] MATCH ... [WHERE ...]] ...           (later clauses share the earlier ones' variables)
    RETURN a, r.key, id(b), labels(a)[0] AS name, type(r), count(*), count(b) ...
    [ORDER BY name [DESC]] [SKIP n] [LIMIT n]

and refuses writes, as a real server does for the page's read-only queries.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"
GRAPH = Path(__file__).resolve().parent / "graph.json"
VENDOR = ("3d-force-graph.min.js", "force-graph.min.js")
CONFIG = {"title": "Sample graph", "schema": True, "pages": True, "profile": False, "past": False, "cancel": False}
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'")
SHAPES = ("MATCH (a:Label {key: value}) RETURN a; MATCH (a)-[r:TYPE]->(b) WHERE a.key = value RETURN a, r, b LIMIT 25; "
          "more MATCH or OPTIONAL MATCH clauses, each of one node or one relationship, sharing variables; "
          "RETURN may have a.key, id(a), type(r), labels(a)[0] AS x, count(*), count(b); then ORDER BY, SKIP, LIMIT")


class QueryError(Exception):
    pass


# -- the graph ----------------------------------------------------------------------------------- #
class Graph:
    def __init__(self, data: dict):
        self.nodes = {n["id"]: n for n in data["nodes"]}
        self.rels = list(data["relationships"])
        self.touching: dict = {i: [] for i in self.nodes}     # node id -> its relationships, for matching from a bound node
        for r in self.rels:
            if r["start"] not in self.nodes or r["end"] not in self.nodes:
                raise SystemExit(f"relationship {r['id']} joins a node that isn't in the graph")
            self.touching[r["start"]].append(r)
            if r["end"] != r["start"]:
                self.touching[r["end"]].append(r)

    @classmethod
    def load(cls, path: Path, people: int = 0) -> "Graph":
        data = json.loads(path.read_text(encoding="utf-8"))
        if people:
            add_people(data, people)
        return cls(data)

    def schema(self) -> dict:
        def kinds(items, key):
            out = {}
            for x in items:
                for k in key(x):
                    t = out.setdefault(k, {"name": k, "count": 0, "props": {}})
                    t["count"] += 1
                    for p, v in x["properties"].items():
                        t["props"].setdefault(p, type(v).__name__)
            return [{"name": t["name"], "count": t["count"],
                     "properties": [{"name": p, "type": v} for p, v in sorted(t["props"].items())]}
                    for t in sorted(out.values(), key=lambda t: t["name"])]
        node_types = kinds(self.nodes.values(), lambda n: n["labels"])
        return {"load": 1, "nodes": len(self.nodes), "relationships": len(self.rels),
                "labels": [{"name": t["name"], "count": t["count"]} for t in node_types],
                "node_types": node_types, "relationship_types": kinds(self.rels, lambda r: [r["type"]])}


def add_people(data: dict, count: int) -> None:
    """count more Person nodes, each knowing its neighbour and up to 3 others (about 4 relationships a person, connected)."""
    rnd = random.Random(42)
    first = ["Ari", "Bea", "Cal", "Dee", "Eve", "Fin", "Gia", "Hal", "Isa", "Jem", "Kai", "Lia", "Max", "Nia", "Oz", "Pia"]
    last = ["Abbot", "Baker", "Cole", "Dunn", "Ellis", "Ford", "Grant", "Hale", "Irwin", "Judd", "Kerr", "Lowe"]
    ids = [f"p{i}" for i in range(count)]
    for i, pid in enumerate(ids):
        data["nodes"].append({"id": pid, "labels": ["Person"],
                              "properties": {"name": f"{rnd.choice(first)} {rnd.choice(last)} {i}", "age": rnd.randint(20, 70)}})
    n = len(data["relationships"])
    for i, pid in enumerate(ids):
        for other in {ids[i - 1]} | {rnd.choice(ids) for _ in range(3)} if i else {rnd.choice(ids) for _ in range(3)}:
            if other != pid:
                n += 1
                data["relationships"].append({"id": f"g{n}", "type": "KNOWS", "start": pid, "end": other,
                                              "properties": {"since": rnd.randint(1990, 2025)}})


# -- the queries --------------------------------------------------------------------------------- #
VALUE = r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?|true|false|null|\$\w+"""
NODE = re.compile(r"\(\s*(\w+)?\s*((?::\s*`?\w+`?\s*)*)(\{[^{}]*\})?\s*\)")
REL = re.compile(r"(<)?-\s*(?:\[\s*(\w+)?\s*(?::\s*`?(\w+)`?)?\s*(\{[^{}]*\})?\s*\])?\s*-(>)?")
QUERY = re.compile(r"""^\s*(?P<explain>EXPLAIN\s+)?(?P<clauses>(?:OPTIONAL\s+)?MATCH\s.+?)\s+RETURN\s+(?P<ret>.+?)
                       (?:\s+ORDER\s+BY\s+(?P<order>.+?))?(?:\s+SKIP\s+(?P<skip>\d+))?(?:\s+LIMIT\s+(?P<limit>\d+))?\s*;?\s*$""",
                   re.I | re.S | re.X)
CLAUSE_START = re.compile(r"\b(?:OPTIONAL\s+)?MATCH\b", re.I)
CLAUSE = re.compile(r"^(?P<optional>OPTIONAL\s+)?MATCH\s+(?:(?P<path>\w+)\s*=\s*)?(?P<pattern>.+?)(?:\s+WHERE\s+(?P<where>.+?))?\s*$",
                    re.I | re.S)
WRITES = re.compile(r"\b(CREATE|MERGE|SET|DELETE|REMOVE|DETACH|DROP|LOAD\s+CSV)\b", re.I)


def strip(query: str) -> str:
    """The query without its comments and with strings blanked, for finding keywords and checking brackets."""
    out = re.sub(r"//[^\n]*", lambda m: " " * len(m.group()), query)
    return re.sub(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|`[^`]*`", lambda m: m.group()[0] + " " * (len(m.group()) - 2) + m.group()[-1], out)


def check_brackets(bare: str) -> None:
    stack = []
    for i, c in enumerate(bare):
        if c in "([{":
            stack.append((c, i))
        elif c in ")]}":
            if not stack or "([{"[")]}".index(c)] != stack[-1][0]:
                raise QueryError(f"syntax error: unexpected '{c}' (offset {i})")
            stack.pop()
    if stack:
        raise QueryError(f"syntax error: '{stack[-1][0]}' is never closed (offset {stack[-1][1]})")


def value(text: str, params: dict):
    text = text.strip()
    if text.startswith("$"):
        if text[1:] not in params:
            raise QueryError(f"missing parameter {text}")
        return params[text[1:]]
    if text[:1] in "'\"":
        return re.sub(r"\\(.)", r"\1", text[1:-1])
    if text in ("true", "false", "null"):
        return {"true": True, "false": False, "null": None}[text]
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    raise QueryError(f"not a value the sample server understands: {text}")


def props(text: str | None, params: dict) -> dict:
    if not text:
        return {}
    out = {}
    for m in re.finditer(rf"(\w+)\s*:\s*({VALUE})", text[1:-1]):
        out[m.group(1)] = value(m.group(2), params)
    return out


def compare(a, op: str, b) -> bool:
    op = op.upper()
    if op == "=":
        return a == b
    if op == "<>":
        return a != b
    if a is None or b is None:
        return False
    try:
        if op == "CONTAINS":
            return str(b) in str(a)
        if op == "STARTS WITH":
            return str(a).startswith(str(b))
        if op == "ENDS WITH":
            return str(a).endswith(str(b))
        return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
    except TypeError:
        return False


def conditions(where: str | None, params: dict):
    """WHERE as a test on one match ({name: node or relationship}): conditions joined by AND."""
    tests = []

    def obj(b, v):
        if v not in b:
            raise QueryError(f"{v} isn't defined in a MATCH before this WHERE")
        return b[v] or {"id": None, "properties": {}, "labels": []}   # null (from OPTIONAL MATCH): nothing is true of it
    for part in re.split(r"\s+AND\s+", where or "", flags=re.I):
        part = part.strip()
        if not part:
            continue
        if m := re.fullmatch(rf"id\(\s*(\w+)\s*\)\s*=\s*({VALUE})", part, re.I):
            v, want = m.group(1), value(m.group(2), params)
            tests.append(lambda b, v=v, want=want: b[v] is not None and str(obj(b, v)["id"]) == str(want))
        elif m := re.fullmatch(rf"(\w+)\.(\w+)\s*(=|<>|<=|>=|<|>|CONTAINS|STARTS\s+WITH|ENDS\s+WITH)\s*({VALUE})", part, re.I):
            v, key, op, want = m.group(1), m.group(2), re.sub(r"\s+", " ", m.group(3)), value(m.group(4), params)
            tests.append(lambda b, v=v, key=key, op=op, want=want: obj(b, v) is not None and b[v] is not None
                         and compare(obj(b, v)["properties"].get(key), op, want))
        elif m := re.fullmatch(r"(\w+)\s*:\s*`?(\w+)`?", part):
            tests.append(lambda b, v=m.group(1), label=m.group(2): label in obj(b, v).get("labels", []))
        else:
            raise QueryError(f"the sample server can't test this in WHERE: {part}. It understands a.key = value, "
                             "id(a) = $id and a:Label, joined by AND")
    return lambda binding: all(t(binding) for t in tests)


def node_pattern(m: re.Match, params: dict) -> tuple[str | None, list[str], dict]:
    return m.group(1), re.findall(r"`?(\w+)`?", m.group(2) or ""), props(m.group(3), params)


def fits(node: dict, labels: list[str], want: dict) -> bool:
    return all(label in node["labels"] for label in labels) and all(node["properties"].get(k) == v for k, v in want.items())


def matches(graph: Graph, pattern: str, path: str | None, params: dict, bound: dict, n: int) -> tuple[list[str], list[dict]]:
    """A pattern of one node or one relationship: its variables, and every binding of it that agrees with bound
    (what earlier clauses matched: the same variable is the same node or relationship). n numbers the clause, to
    name its anonymous parts."""
    first = NODE.match(pattern)
    if not first:
        raise QueryError(f"the sample server can't match this pattern: {pattern}")
    a, a_labels, a_props = node_pattern(first, params)
    a = a or f"_a{n}"
    same = lambda v, x: v not in bound or (bound[v] is not None and bound[v]["id"] == x["id"])  # noqa: E731
    rest = pattern[first.end():].strip()
    if not rest:
        if path:
            raise QueryError("a path needs a relationship: MATCH p = (a)-[r]->(b)")
        nodes = [bound[a]] if a in bound else graph.nodes.values()
        return [a], [{**bound, a: x} for x in nodes if x is not None and fits(x, a_labels, a_props)]
    rel = REL.match(rest)
    second = rel and NODE.fullmatch(rest[rel.end():].strip())
    if not rel or not second:
        raise QueryError(f"the sample server matches one node or one relationship in each MATCH, not: {pattern}. "
                         "Write a longer pattern as several: MATCH (a)-[r]->(b) MATCH (b)-[s]->(c)")
    left, r, r_type, r_props, right = rel.groups()
    b, b_labels, b_props = node_pattern(second, params)
    r, b = r or f"_r{n}", b or f"_b{n}"
    r_props = props(r_props, params)
    names = [a, r, b] + ([path] if path else [])
    if any(v in bound and bound[v] is None for v in (a, r, b)):
        return names, []                                       # a null from an OPTIONAL MATCH matches nothing
    rels = [bound[r]] if r in bound else graph.touching[bound[a]["id"]] if a in bound \
        else graph.touching[bound[b]["id"]] if b in bound else graph.rels
    out = []
    for x in rels:
        if (r_type and x["type"] != r_type) or any(x["properties"].get(k) != v for k, v in r_props.items()):
            continue
        if right and not left:
            ends = [(x["start"], x["end"])]
        elif left and not right:
            ends = [(x["end"], x["start"])]
        else:                                                  # undirected: both ways round
            ends = [(x["start"], x["end"]), (x["end"], x["start"])] if x["start"] != x["end"] else [(x["start"], x["end"])]
        for s, e in ends:
            na, nb = graph.nodes[s], graph.nodes[e]
            if fits(na, a_labels, a_props) and fits(nb, b_labels, b_props) and same(a, na) and same(b, nb) and same(r, x):
                binding = {**bound, a: na, r: x, b: nb}
                if path:
                    binding[path] = {"nodes": [na, nb], "relationships": [x]}
                out.append(binding)
    return names, out


def split_items(text: str) -> list[str]:
    items, depth, last = [], 0, 0
    for i, c in enumerate(text):
        depth += c in "([{"
        depth -= c in ")]}"
        if c == "," and not depth:
            items.append(text[last:i].strip())
            last = i + 1
    return items + [text[last:].strip()]


def expression(text: str):
    """A RETURN item: (its column, a function of a binding, whether it is count())."""
    alias = re.fullmatch(r"(.+?)\s+AS\s+(\w+)", text, re.I | re.S)
    expr, column = (alias.group(1).strip(), alias.group(2)) if alias else (text, text)

    def var(b, v):
        if v not in b:
            raise QueryError(f"{v} isn't defined in a MATCH")
        return b[v]

    def of(v, f):                                             # f of v's node or relationship; null when v is null
        return lambda b: None if var(b, v) is None else f(var(b, v))
    if m := re.fullmatch(r"count\(\s*(\*|\w+)\s*\)", expr, re.I):
        arg = m.group(1)                                     # count(*) counts rows, count(x) the rows where x isn't null
        return column, (lambda b: 1) if arg == "*" else (lambda b: 0 if var(b, arg) is None else 1), True
    if m := re.fullmatch(r"labels\(\s*(\w+)\s*\)(?:\[(\d+)\])?", expr, re.I):
        i = m.group(2)
        return column, of(m.group(1), lambda o: (o["labels"][int(i)] if int(i) < len(o["labels"]) else None) if i else o["labels"]), False
    if m := re.fullmatch(r"type\(\s*(\w+)\s*\)", expr, re.I):
        return column, of(m.group(1), lambda o: o["type"]), False
    if m := re.fullmatch(r"id\(\s*(\w+)\s*\)", expr, re.I):
        return column, of(m.group(1), lambda o: o["id"]), False
    if m := re.fullmatch(r"(\w+)\.(\w+)", expr):
        return column, of(m.group(1), lambda o: o["properties"].get(m.group(2))), False
    if m := re.fullmatch(r"\w+", expr):
        return column, lambda b: var(b, expr), False
    raise QueryError(f"the sample server can't return this: {expr}. It returns a, a.key, id(a), type(r), "
                     "labels(a), labels(a)[0] and count(*), each with an optional AS")


def sort_key(v):
    return (v is None, type(v).__name__, v if isinstance(v, (int, float, str, bool)) else json.dumps(v, sort_keys=True))


def run(graph: Graph, query: str, params: dict | None = None) -> dict:
    """A query's answer: {"columns", "rows", "stats"}; QueryError for what it can't or won't do."""
    params = params or {}
    bare = strip(query)
    check_brackets(bare)
    if WRITES.search(bare):
        raise QueryError("read-only: the sample server doesn't change its graph (a real server refuses writes "
                         "from the page too, which sends read_only)")
    if m := re.fullmatch(r"\s*CALL\s+db\.(labels|relationshipTypes)\(\s*\)\s+YIELD\s+(\w+)\s+RETURN\s+(\w+)\s*;?\s*", bare, re.I):
        names = sorted({lab for n in graph.nodes.values() for lab in n["labels"]}) if m.group(1) == "labels" \
            else sorted({r["type"] for r in graph.rels})
        return {"columns": [m.group(3)], "rows": [{m.group(3): x} for x in names], "stats": {}}
    found = QUERY.match(bare)                              # on the blanked copy, so a keyword in a string can't split it
    if not found:
        raise QueryError(f"the sample server doesn't understand this query. It understands: {SHAPES}")
    part = lambda name: query[found.start(name):found.end(name)] if found.group(name) is not None else None  # noqa: E731
    clauses = []                                           # (optional, path, pattern, where), each cut from the query itself
    start, end = found.start("clauses"), found.end("clauses")
    cuts = [m.start() for m in CLAUSE_START.finditer(bare, start, end)] + [end]
    for i, j in zip(cuts, cuts[1:]):
        c = CLAUSE.match(bare[i:j].rstrip())
        if not c:
            raise QueryError(f"the sample server doesn't understand this clause: {query[i:j].strip()}")
        cut = lambda g: query[i + c.start(g):i + c.end(g)].strip() if c.group(g) is not None else None  # noqa: E731
        clauses.append((bool(c.group("optional")), c.group("path"), cut("pattern"), cut("where")))
    if found.group("explain"):
        plan = []
        for optional, path, pattern, where in clauses:
            plan += [f"{'Optional match' if optional else 'Match'} {(path + ' = ') if path else ''}{pattern}"]
            plan += [f"  Filter {where}"] if where else []
        return {"columns": ["plan"], "rows": [{"plan": line} for line in plan + [f"Return {part('ret').strip()}"]], "stats": {}}
    bindings = [{}]
    for n, (optional, path, pattern, where) in enumerate(clauses):
        test, out = conditions(where, params), []
        for bound in bindings:
            names, found_here = matches(graph, pattern, path, params, bound, n)
            kept = [b for b in found_here if test(b)]
            out += kept or ([{**bound, **{v: None for v in names if v not in bound}}] if optional else [])
        bindings = out
    items = [expression(x) for x in split_items(part("ret"))]
    columns = [c for c, _, _ in items]
    if any(is_count for _, _, is_count in items):            # count(): one row per group of the other items
        groups = {}
        for b in bindings:
            key = tuple(json.dumps(f(b), sort_keys=True) for _, f, is_count in items if not is_count)
            g = groups.setdefault(key, [b, {c: 0 for c, _, is_count in items if is_count}])
            for c, f, is_count in items:
                if is_count:
                    g[1][c] += f(b)
        if not groups and all(is_count for _, _, is_count in items):
            groups[()] = [None, {c: 0 for c, _, _ in items}]
        rows = [{c: (counts[c] if is_count else f(b)) for c, f, is_count in items} for b, counts in groups.values()]
    else:
        rows = [{c: f(b) for c, f, _ in items} for b in bindings]
    if part("order"):
        for item in reversed(split_items(part("order"))):
            m = re.fullmatch(r"(.+?)(?:\s+(ASC|DESC))?", item, re.I)
            col = m.group(1).strip()
            if col not in columns:
                raise QueryError(f"ORDER BY {col}: the sample server orders by a returned column or its AS name")
            rows.sort(key=lambda r: sort_key(r[col]), reverse=(m.group(2) or "").upper() == "DESC")
    skip = int(found.group("skip") or 0)
    rows = rows[skip:skip + int(found.group("limit"))] if found.group("limit") else rows[skip:]
    return {"columns": columns, "rows": rows, "stats": {}}


# -- the server ---------------------------------------------------------------------------------- #
def handler(graph: Graph, quiet: bool = False):
    cursors: dict[str, list] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            if not quiet:
                sys.stderr.write(f"{self.command} {self.path} {args[1] if len(args) > 1 else ''}\n")

        def send(self, body, status=200, kind="application/json", headers=None):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def page(self, rows, size):
            if not size or len(rows) <= size:
                return {"rows": rows}
            cursor = secrets.token_hex(8)
            cursors[cursor] = rows[size:]
            return {"rows": rows[:size], "cursor": cursor}

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                return self.send(b"", 302, headers={"Location": "/console"})
            if url.path == "/console":
                return self.send((UI / "console.html").read_bytes(), kind="text/html; charset=utf-8",
                                 headers={"Content-Security-Policy": CSP, "Cache-Control": "no-store",
                                          "X-Content-Type-Options": "nosniff"})
            if url.path == "/console/config.json":
                return self.send(CONFIG)
            if url.path.startswith("/console/vendor/") and url.path.rsplit("/", 1)[1] in VENDOR:
                return self.send((UI / "vendor" / url.path.rsplit("/", 1)[1]).read_bytes(), kind="text/javascript",
                                 headers={"X-Content-Type-Options": "nosniff"})
            if url.path == "/schema":
                return self.send(graph.schema())
            if url.path.startswith("/opencypher/cursors/"):
                rows = cursors.pop(url.path.rsplit("/", 1)[1], None)
                if rows is None:
                    return self.send({"error": "no such cursor (each is read once)"}, 404)
                size = int(parse_qs(url.query).get("page_size", ["500"])[0])
                return self.send(self.page(rows, size))
            self.send({"error": f"not here: {url.path}"}, 404)

        def do_POST(self):
            if urlparse(self.path).path != "/opencypher":
                return self.send({"error": "not here"}, 404)
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                out = run(graph, body.get("query", ""), body.get("params") or {})
            except QueryError as ex:
                return self.send({"error": str(ex)}, 400)
            except (ValueError, TypeError) as ex:
                return self.send({"error": f"a bad request: {ex}"}, 400)
            out.update(self.page(out["rows"], body.get("page_size")))
            self.send(out)

    return Handler


def serve(graph: Graph, host: str = "127.0.0.1", port: int = 5055, quiet: bool = False) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), handler(graph, quiet))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1", help="the address to listen on (default: this machine only)")
    ap.add_argument("--port", type=int, default=5055)
    ap.add_argument("--graph", type=Path, default=GRAPH, help="a graph as JSON: {nodes, relationships} (default: sample/graph.json)")
    ap.add_argument("--people", type=int, default=0, help="add this many generated people, for trying big graphs")
    a = ap.parse_args()
    graph = Graph.load(a.graph, a.people)
    server = serve(graph, a.host, a.port)
    print(f"Sample graph: {len(graph.nodes):,} nodes, {len(graph.rels):,} relationships.")
    print(f"Open http://{a.host}:{server.server_address[1]}/console   (Ctrl+C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
