<!-- menu -->
[Features](features.md) · [Using the page](using.md) · [Serving it](serving.md) · **Development** · [Security](security.md) · [References](index.md)

**Development:** [Overview](development.md) · [Sample graph](sample-graph.md) · **Tests** · [How big a graph](graph-size.md)
<!-- /menu -->

# Tests

> **For:** developers of the page. **You'll find:** running the tests, the stand-in server, what each
> test checks, what CI runs, and what isn't tested.

## Running them

```bash
pip install playwright pytest && playwright install chromium
python -m pytest
```

Without Playwright, or without a browser, only the install is tested and the rest are skipped. With
`REQUIRE_BROWSER=1` (as in CI) a missing browser fails the run instead, so a broken setup can't pass
by skipping.

## The stand-in server

[tests/test_ui.py](../tests/test_ui.py) starts a small `http.server` on a free port for each test. It
serves the page with the [content security policy](security.md#the-content-security-policy), the
libraries, a `config.json` and `GET /schema`, and answers `POST /opencypher` by the query's start:

| Query | Answer |
|---|---|
| `CALL db.labels()`, `CALL db.relationshipTypes()` | `Person`, `KNOWS` |
| `CREATE ...` | 400, `read-only` |
| One with `$id` (expanding) | Ann, KNOWS, and a new node, Bob |
| `ONE ...` | One node, Ann |
| `BAD ...` | 400, a syntax error at `offset 4` |
| Anything else | Ann, and a KNOWS to a node not in the answer |

It records every request it gets, so a test can check what the page sent. Two configs: `FULL`, every
feature on, and `PLAIN`, none.

## What each test checks

| Test | What |
|---|---|
| `test_install_copies_and_checks` | Installing writes a manifest with the version and every file; checking finds a changed file and an added one; installing again replaces its own copy; it refuses a folder it didn't install |
| `test_the_page_shows_what_the_server_has` (full, plain) | The title from `config.json`; each feature's buttons shown or hidden; counts only with `schema`; a run sends `read_only` and `page_size` only with `pages`; both graph views lay out, with placeholders; a write is refused and shown; no script errors |
| `test_expanding_a_node_adds_its_neighbours` (2D, 3D) | Clicking a node shows it; expanding sends its id, read-only, and adds its neighbour; it carries over to the other view; **Back to the answer** removes it |
| `test_hovering_highlights_a_node_its_neighbours_and_their_links` (2D, 3D) | Hovering a node highlights it and its neighbour, with particles on their relationship; moving away clears it; in 2D, hovering a relationship highlights it and its ends |
| `test_a_dragged_node_stays_where_it_is_dropped` (2D, 3D) | Dragging pins a node (its depth too, in 3D), the line above the graph counts it, it stays put while the layout goes on, and a right-click lets it go |
| `test_a_new_answer_forgets_what_was_expanded` | A new query clears what was expanded |
| `test_names_are_drawn_on_the_graph_and_can_be_switched_off` (2D, 3D) | A node's name is drawn, a placeholder's isn't; 3D uses its layer over the view; **Names** off clears them, and is remembered after a reload |
| `test_nodes_get_icons_by_label` | A label's icon by its words (plurals, camelCase, underscores), the box for anything else, the question mark for a placeholder; a server's choice, and one the page hasn't got ignored; every icon the rules use is in the page; both views draw icons, and the legend shows them |
| `test_colours_match_and_details_read_as_text` | A label's colour is the same in the side panel, the graph and the legend; a node's details (name, labels, properties as a table, JSON folded), a relationship's (from, to, no expanding), a placeholder's; markup in a property shown as text, not run; lists and nulls; the cross closes it |
| `test_the_box_highlights_and_shows_where_a_syntax_error_is` | Keywords, labels, parameters, comments and numbers are coloured; the coloured text matches the query; HTML typed into the box isn't run; a syntax error is marked, and typing clears it |
| `test_completing_labels_and_keywords` | Labels after `:` and keywords complete with Tab and Enter; Escape closes; Tab indents; Escape, then Tab, leaves the box |
| `test_history_keeps_the_last_queries_not_their_parameters` | Newest first, no repeats; no parameters stored; a click loads one; it survives a reload; **Clear** empties it |

[tests/test_tools.py](../tests/test_tools.py) tests [tools/icons.py](../tools/icons.py): a path that
starts with a relative move made absolute (joined after another, it would start from that one's end),
shapes as paths, and that the page has every icon in `NAMES`, with no join left relative.

[tests/test_sample.py](../tests/test_sample.py) tests the [sample graph](sample-graph.md) server:

| Test | What |
|---|---|
| `test_the_sample_graph_holds_together` | The graph's counts, labels and types add up |
| `test_the_pages_own_queries` | The query the page starts with (read from `console.html`), a count by label, the label and type lists, a label's and a type's queries, expanding |
| `test_patterns_conditions_and_returns` | Property maps and parameters, `WHERE`, `ORDER BY`, `count(*)`, paths, a keyword inside a string, `SKIP` and `LIMIT`, `EXPLAIN` |
| `test_optional_match_and_more_clauses` | `OPTIONAL MATCH` with `null`s where it finds nothing, `count(x)` leaving them out, `WHERE` on it, a second `MATCH` starting from the first's variable, `EXPLAIN` of several clauses |
| `test_what_it_refuses_says_why` | Writes, a syntax error with its offset, longer patterns, and what it can't do, each with its message |
| `test_generated_people_for_big_graphs` | `--people` adds that many, connected, the same every time |
| `test_the_server_serves_what_the_page_calls` | The page with its policy, `config.json`, the libraries and nothing else, `/schema`, pages and cursors (each read once), a refused write |
| `test_the_page_against_the_sample_server` (browser) | The title and totals; a type's query from the side panel; 2D with names; a syntax error marked in the box; no script errors |

The first two browser tests in `test_ui.py`, and the last in `test_sample.py`, also fail on any
uncaught script error in the page.

## In CI

[.github/workflows/ci.yml](../.github/workflows/ci.yml), on every push and pull request, on Ubuntu
24.04 with Python 3.12:

* the docs' menus and `mkdocs.yml`'s nav are up to date (`python tools/docs.py --check`);
* pinned pytest and Playwright, and Chromium with its system packages;
* `python -m pytest -ra` with `REQUIRE_BROWSER=1`.

[.github/workflows/mkdocs.yml](../.github/workflows/mkdocs.yml) publishes the docs
([Development](development.md#the-docs)).

Each project that serves the page also tests it against itself, and checks its copy is a release
([Installing into a project](installing.md)).

## What isn't tested

* **Other browsers.** Only Chromium runs in the tests; Firefox and Safari aren't tested.
* **Large graphs.** The size limits come from measurements by hand ([How big a graph](graph-size.md)),
  not from a test.
* **Paging, profiles, past loads and cancelling** beyond what is sent: the stand-in server doesn't
  answer with cursors or profiles. The projects' own tests cover them against the real servers.
* **The light and dark themes**, and the layout at phone width, by eye only.
