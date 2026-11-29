# sitelabs-graph-ui

A read-only web page for a graph server: run openCypher queries, and see the answer as a table, in 3D,
in 2D or as JSON. Used by [sitelabs-graph-database](https://github.com/sitelabs-com/sitelabs-graph-database)
and [sitelabs-partitioned-graph](https://github.com/sitelabs-com/sitelabs-partitioned-graph).

> **For:** developers of the page, and of a server that serves it. **You'll find:** what it does, how a
> project uses it, what a server must provide, how big a graph is worth drawing, and how to test it.
>
> **The full documentation** is in [docs/](docs/index.md), and as a site at
> <https://sitelabs-com.github.io/sitelabs-graph-ui/>.

It is one page and two libraries, with nothing to build and nothing fetched from the internet, so it
works on a private network. The query box's highlighting and completion are its own, about 100 lines:
the usual editor libraries' language modes use a bare name for the language that both projects refuse.

## What it does

* **Queries** with parameters, in a box. Every query goes with `"read_only": true`, so the server
  refuses a write, whatever the key may do. **Explain** puts `EXPLAIN` before the query.
* **The query box** colours the language, completes keywords as you type and labels and types after a
  `:` (Tab or Enter to accept), and marks where a syntax error is. Tab indents; Escape, then Tab, leaves
  the box. Ctrl+Enter or ⌘+Enter runs.
* **History:** the last 50 queries, in this browser, newest first. Click one to load it. Their text
  only, not their parameters, which may be private. **Clear** forgets them.
* **The answer** as a table (the first 2,000 rows), in 3D, in 2D, or as JSON.
* **The graph views:** the nodes, relationships and paths in the answer, each node an icon for its
  first label ([Lucide](https://lucide.dev)'s), coloured by first label, with
  each node's name and each relationship's type written on them (up to 300 nodes; **Names** switches
  them off). Hover for a label; click a node or relationship for its details, as a table. Each label
  keeps one colour, in the graph, the legend and the side panel. A relationship whose ends the answer didn't
  return gets grey placeholders. Everything from the graph is escaped before it is shown.
* **Highlighting:** hover a node for it, its neighbours and their relationships, the rest faded back.
* **Pinning:** drag a node and it stays where you drop it; right-click it to let it go.
* **Expanding:** click a node, then **Expand neighbours**, to add what it connects to (its first 100
  relationships), and carry on from there: the way to explore a graph too big to draw. What was
  expanded stays when you switch between 3D and 2D, is drawn whatever the size limit, and goes with the
  next query or **Back to the answer**. It sends `MATCH (a)-[r]-(b) WHERE id(a) = $id RETURN a, r, b`.
* **Labels and types** beside the query, with their icons and counts, a filter, and sections that fold:
  click one to see some of them.
* **What a server has beyond that** shows only there: counts and properties (`schema`), paging (`pages`),
  profiles (`profile`), reading the past (`past`), cancelling (`cancel`), and signing in (`login`).

## Using it in a project

A project keeps a pinned copy of a release in its own repository, with a manifest of its version and
files' hashes, which the project's tests check. It needs no submodule or package, and builds offline.

```bash
python install.py ../sitelabs-partitioned-graph/app/static/graph-ui          # replaces the copy
python install.py --check ../sitelabs-partitioned-graph/app/static/graph-ui  # is it this release?
```

Change the page here, raise `VERSION`, then install into each project. Don't edit the copies: their
tests fail.

## What a server must provide

Each is about 30 lines in the projects' `app/routers/console.py`.

| Path | What |
|---|---|
| `GET /console` | `ui/console.html`, with the security policy below. Needs no key: the page asks for one |
| `GET /console/config.json` | `{"title", "schema", "pages", "profile", "past", "cancel", "login"}`: the page's title, and which of those the server has |
| `GET /console/vendor/<file>` | `ui/vendor/3d-force-graph.min.js` and `force-graph.min.js`, and no other file |
| `POST /opencypher` | `{"query", "params", "read_only"}` answers `{"columns", "rows", "stats"}`, or `{"error"}`. With `read_only`, a write answers 400. `X-API-Key` is the key. A node is `{"id", "labels", "properties"}`, a relationship `{"id", "type", "start", "end", "properties"}`, a path `{"nodes", "relationships"}` |
| `CALL db.labels()`, `CALL db.relationshipTypes()` | Without `schema`, the page lists labels and types with these |
| `id(a) = $id` in a `WHERE` | Expanding finds a node by it |
| `offset N` in a syntax error's message | Optional: where the page marks the error |

With `schema`: `GET /schema`, answering `{"load", "nodes", "relationships", "labels", "node_types",
"relationship_types"}` (each type: `name`, `count`, `properties`). With `pages`: `page_size` in the
request, `cursor` in the answer, and `GET /opencypher/cursors/{cursor}`. With `profile`: `profile` in the request and answer. With `past`:
`at_load`. With `cancel`: `DELETE /queries/{X-Request-ID}`. With `login` (`{"sso", "keys"}`): `GET`, `POST` and
`DELETE /session`, and with `sso`, `GET /console/sso/start` (docs/server-contract.md#login).

The policy: `default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; img-src
'self' data: blob:; connect-src 'self'; frame-ancestors 'none'`. It refuses `eval`, and the libraries
work under it.

## How big a graph

**What limits a graph is what you can read, long before what the browser can draw.** Measured on an
Apple M2 laptop (Chrome, its GPU) on connected data of about 8 relationships per node, all of it drawn:

| Nodes, relationships | View | Layout | While laid out | Turning or panning | Can you read it? |
|---|---|---:|---:|---:|---|
| 116, 794 | 3D | 5.1 s | 60 fps | 60 fps | Yes |
| | 2D | 5.0 s | 60 fps | 61 fps | Yes |
| 1,052, 8,032 | 3D | 4.0 s | 31 fps | 48 fps | The clusters only, as a hairball |
| | 2D | 2.0 s | 61 fps | 60 fps | The clusters only, as a hairball |
| 5,212, 40,198 | 3D | 15.4 s | 5 fps | 7 fps | No: a solid disc |
| | 2D | 3.5 s | 36 fps | 55 fps | No: a solid disc |

Focused answers read well in either view, at any size of graph. So the limit starts at 1,000 nodes, the
page says when a graph is too big to read, or too big for 3D, and expanding lets you start small. Very
large answers (cosmos.gl draws hundreds of thousands of points) aren't worth adding for that reason.

## Trying it locally

```bash
python sample/server.py          # then open http://127.0.0.1:5055/console
```

A small server with a sample graph, and nothing else to run: the standard library only. In VS Code,
**Run and Debug → Sample graph** (F5) starts it and opens the browser. It serves the page from this
checkout, so edit `ui/console.html` and reload. It understands the page's own queries and simple
`MATCH` and `OPTIONAL MATCH` queries, not all of openCypher ([docs/sample-graph.md](docs/sample-graph.md)).

## Testing

```bash
pip install playwright pytest && playwright install chromium
python -m pytest
```

[`tests/test_ui.py`](tests/test_ui.py) runs the page in a real browser against a stand-in server, once
with every feature and once with none; [`tests/test_sample.py`](tests/test_sample.py) tests the
sample server, and the page against it. Without Playwright, only the install is tested; CI (on every push
and pull request) installs it and sets `REQUIRE_BROWSER=1`, which turns that skip into a failure. Each
project also tests the page against itself.

## Licence

Apache-2.0 ([LICENSE.txt](LICENSE.txt)). The two libraries are MIT ([ui/vendor](ui/vendor/README.md),
[NOTICES.txt](NOTICES.txt)).
