<!-- menu -->
[Features](features.md) · [Using the page](using.md) · [Serving it](serving.md) · **Development** · [Security](security.md) · [References](index.md)

**Development:** [Overview](development.md) · **Sample graph** · [Tests](testing.md) · [How big a graph](graph-size.md)
<!-- /menu -->

# The sample graph

> **For:** developers of the page, and anyone who wants to try it. **You'll find:** running the page
> on its own with a sample graph, from VS Code or a terminal, what is in the graph, the queries it
> understands, and trying big graphs.

[sample/server.py](../sample/server.py) is a small server for trying the page **without running
sitelabs-partitioned-graph or sitelabs-graph-database**. It serves `ui/console.html` from this checkout,
the libraries, and every path the page calls ([Server contract](server-contract.md)), over the graph in
[sample/graph.json](../sample/graph.json). It needs Python 3.10 or later and nothing else: the
standard library only.

## Running it

**In VS Code:** open **Run and Debug** (Ctrl+Shift+D, ⇧⌘D on a Mac), choose **Sample graph**, and press
F5. The browser opens at the page when the server is ready. Stop it with Shift+F5. It needs the
Python extension (`ms-python.python`); the configurations are in
[.vscode/launch.json](../.vscode/launch.json).

**In a terminal:**

```bash
python sample/server.py                    # then open http://127.0.0.1:5055/console
python sample/server.py --people 2000      # with 2,000 more people, for trying big graphs
python sample/server.py --port 8000 --graph my-graph.json
```

| Option | Default | What |
|---|---|---|
| `--port` | `5055` | The port |
| `--host` | `127.0.0.1` | The address to listen on: this machine only, unless you change it |
| `--graph` | `sample/graph.json` | A graph as JSON ([below](#your-own-graph)) |
| `--people` | `0` | Adds this many generated people ([below](#trying-big-graphs)) |

**Changing the page:** the server reads `ui/console.html` on every request, so edit it and reload the
browser. No restart is needed (restart for changes to the server or the graph).

The server says it has `schema` and `pages` ([Choosing the features](serving.md#choosing-the-features)),
so the side panel shows counts and properties, and answers come 500 rows at a time with **More rows**.
`profile`, `past`, `cancel` and signing in are off.

## What is in the graph

25 nodes and 72 relationships: three companies, their people, projects and cities.

| Label | Nodes | Properties |
|---|---:|---|
| `Person` | 14 | `name`, `age` (three are also `Manager`) |
| `Company` | 3 | `name`, `founded`, `employees` |
| `Project` | 4 | `name`, `status`, `budget` |
| `City` | 4 | `name`, `population`, `country` |

| Type | From, to | Properties |
|---|---|---|
| `KNOWS` | Person to Person | `since` |
| `MANAGES` | Person to Person | |
| `WORKS_AT` | Person to Company | `role`, `since` |
| `WORKS_ON` | Person to Project | `hours_a_week` |
| `LIVES_IN` | Person to City | |
| `BASED_IN` | Company to City | |
| `OWNS` | Company to Project | |

Node ids are short names (`ann`, `acme`, `sydney`), so `{"id": "ann"}` works as a parameter.

## Queries to try

```cypher
MATCH (a)-[r]->(b) RETURN a, r, b
MATCH (p:Person {name: $name})-[r]-(x) RETURN p, r, x                // params: {"name": "Ann Lee"}
MATCH (p:Person)-[w:WORKS_AT]->(c:Company) WHERE c.name = 'Acme Analytics' RETURN p.name, w.role ORDER BY p.name
MATCH (c:City)<-[:LIVES_IN]-(p) RETURN c.name AS city, count(*) AS people ORDER BY people DESC
MATCH (p:Person) WHERE p.age >= 40 AND p:Manager RETURN p
MATCH path = (a)-[:MANAGES]->(b) RETURN path
MATCH (n) OPTIONAL MATCH (n)-[r]->(m) RETURN n, r, m
MATCH (p:Person) OPTIONAL MATCH (p)-[:MANAGES]->(m) RETURN p.name, count(m) AS reports ORDER BY reports DESC
```

Then click a node on **2D** or **3D** and **Expand neighbours**.

## The queries it understands

**It is not an openCypher engine.** It understands what the page sends by itself (the side panel's
lists and queries, expanding, the query it starts with), and queries of this shape:

```text
[EXPLAIN] MATCH [p =] (a:Label {key: value})[-[r:TYPE {key: value}]->(b:Label)]
[WHERE condition AND condition ...]
[[OPTIONAL] MATCH ... [WHERE ...]] ...
RETURN item, item ...
[ORDER BY column [DESC], ...] [SKIP n] [LIMIT n]
```

| Part | What it understands |
|---|---|
| Pattern | One node, or one relationship between two nodes: `->`, `<-`, or `-` for either way. Labels, a type, and properties to match. `p =` returns it as a path |
| More clauses | Any number of `MATCH` and `OPTIONAL MATCH` clauses, each with one pattern and its own `WHERE`. A variable named again is the same node or relationship. Where an `OPTIONAL MATCH` finds nothing, its new variables are `null`, and its `WHERE` makes them `null` rather than dropping the row. Write a longer pattern as several clauses: `MATCH (a)-[r]->(b) MATCH (b)-[s]->(c)` |
| `WHERE` | `a.key` compared with `=`, `<>`, `<`, `>`, `<=`, `>=`, `CONTAINS`, `STARTS WITH` or `ENDS WITH`; `id(a) = value`; `a:Label`; joined by `AND` |
| Values | `'text'`, `"text"`, numbers, `true`, `false`, `null`, `$parameter` |
| `RETURN` | `a`, `a.key`, `id(a)`, `type(r)`, `labels(a)`, `labels(a)[0]`, `count(*)` or `count(a)` (which counts by the other items; `count(a)` leaves out rows where `a` is `null`), each with an optional `AS name`. Any of them of a `null` is `null` |
| `ORDER BY` | A returned column, or its `AS` name |
| `EXPLAIN` | A short plan: the pattern, the condition and what is returned |
| `CALL` | `db.labels()` and `db.relationshipTypes()`, as the page sends them |

Anything else is refused with a message saying what it understands. Writes (`CREATE`, `MERGE`, `SET`,
`DELETE`, `REMOVE`) are refused as read-only, as a real server refuses the page's read-only
queries. An unclosed or stray bracket is a syntax error with an `offset`, so the query box marks it.

## Trying big graphs

`--people N` adds `N` generated people (`Person`, with a `name` and an `age`), each `KNOWS` the one
before it and up to three others: about 4 relationships a person, all connected. The same `N` gives
the same graph every time. For example, with `--people 2000`:

* `MATCH (a:Person)-[r:KNOWS]->(b) RETURN a, r, b` draws up to the **Draw up to** limit, and shows when
  names are hidden (past 300 nodes) and when the graph is too big to read
  ([How big a graph](graph-size.md)).
* **Fetch more rows to draw** fetches more pages.

The **Sample graph, with 2,000 more people** configuration in VS Code runs it this way.

## Your own graph

`--graph` takes a JSON file of the same shape as [sample/graph.json](../sample/graph.json):

```json
{
 "nodes": [{"id": "ann", "labels": ["Person"], "properties": {"name": "Ann Lee", "age": 41}}],
 "relationships": [{"id": "r1", "type": "KNOWS", "start": "ann", "end": "bob", "properties": {"since": 2021}}]
}
```

Every relationship's `start` and `end` must be a node's `id`; the server refuses to start otherwise.
