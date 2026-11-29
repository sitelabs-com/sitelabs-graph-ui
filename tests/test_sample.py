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

"""The sample graph server (sample/server.py, docs/sample-graph.md): its queries, its paths, and the page
against it in a browser (which needs Playwright, as tests/test_ui.py does)."""
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sample"))
sys.path.insert(0, str(ROOT / "tests"))
import server as S  # noqa: E402
from test_ui import browser, until  # noqa: E402,F401  (browser: the fixture, shared)

G = S.Graph.load(S.GRAPH)


def rows(query, **params):
    return S.run(G, query, params)["rows"]


def test_the_sample_graph_holds_together():
    s = G.schema()
    assert s["nodes"] == len(G.nodes) > 20 and s["relationships"] == len(G.rels) > 50
    assert {t["name"] for t in s["labels"]} >= {"Person", "Company", "City", "Project"}
    assert sum(t["count"] for t in s["relationship_types"]) == s["relationships"]


def test_the_pages_own_queries():
    html = (ROOT / "ui" / "console.html").read_text()
    starting = html.split('aria-label="Query">', 1)[1].split("</textarea>", 1)[0]    # the query the page starts with
    assert starting == "MATCH (n)\nOPTIONAL MATCH (n)-[r]->(m)\nRETURN n, r, m\nLIMIT 100"
    whole = rows(starting.replace("\nLIMIT 100", ""))                       # every relationship, and every node
    assert len(rows(starting)) == len(whole) < 100                          # the sample graph: all of it
    assert len(S.run(S.Graph.load(S.GRAPH, people=200), starting)["rows"]) == 100   # a bigger graph: 100 rows
    counts = rows("MATCH (n) RETURN labels(n)[0] AS type, count(n) AS n ORDER BY type")
    assert [r["type"] for r in counts] == sorted(r["type"] for r in counts) and sum(r["n"] for r in counts) == len(G.nodes)
    assert {"label": "Person"} in rows("CALL db.labels() YIELD label RETURN label")
    assert {"relationshipType": "KNOWS"} in rows("CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType")
    assert len(rows("MATCH (n:`Person`) RETURN n LIMIT 25")) == 14
    knows = rows("MATCH (a)-[r:`KNOWS`]->(b) RETURN a, r, b LIMIT 25")
    assert knows and all(r["r"]["type"] == "KNOWS" and r["r"]["start"] == r["a"]["id"] for r in knows)
    near = rows("MATCH (a)-[r]-(b) WHERE id(a) = $id RETURN a, r, b LIMIT 100", id="dev")
    assert near and all(r["a"]["id"] == "dev" and "dev" in (r["r"]["start"], r["r"]["end"]) for r in near)


def test_patterns_conditions_and_returns():
    assert rows("MATCH (p:Person {name: $name}) RETURN p.age", name="Ann Lee") == [{"p.age": 41}]
    acme = rows("MATCH (p:Person)-[w:WORKS_AT]->(c:Company) WHERE c.name = 'Acme Analytics' RETURN p.name AS who ORDER BY who")
    assert [r["who"] for r in acme] == ["Ann Lee", "Bob Ng", "Cara Diaz", "Fay Wong", "Jo Park"]
    assert rows("MATCH (p:Person) WHERE p.age >= 45 AND p:Manager RETURN p.name") == [{"p.name": "Gus Kim"}]
    by_city = rows("MATCH (c:City)<-[:LIVES_IN]-(p) RETURN c.name AS city, count(*) AS people ORDER BY people DESC")
    assert sum(r["people"] for r in by_city) == 14 and by_city[0]["people"] >= by_city[-1]["people"]
    path = rows("MATCH p = (a)-[:MANAGES]->(b) RETURN p LIMIT 1")[0]["p"]
    assert len(path["nodes"]) == 2 and path["relationships"][0]["type"] == "MANAGES"
    assert rows("MATCH (p:Person {name: 'MATCH x RETURN y'}) RETURN p // a keyword in a string") == []
    assert len(rows("MATCH (n) RETURN n SKIP 20 LIMIT 3")) == 3
    assert rows("EXPLAIN MATCH (n:Person) RETURN n")[0] == {"plan": "Match (n:Person)"}


def test_optional_match_and_more_clauses():
    every = rows("MATCH (n)\nOPTIONAL MATCH (n)-[r]->(m)\nRETURN n, r, m")
    alone = [x["n"]["id"] for x in every if x["r"] is None]                 # no relationship out: r and m are null
    assert len(every) == len(G.rels) + len(alone) and all(x["m"] is None for x in every if x["r"] is None)
    assert set(alone) == {i for i in G.nodes if not any(r["start"] == i for r in G.rels)}
    reports = rows("MATCH (p:Person) OPTIONAL MATCH (p)-[:MANAGES]->(m) RETURN p.name AS who, count(m) AS n ORDER BY n DESC")
    assert reports[0] == {"who": "Ann Lee", "n": 4} and reports[-1]["n"] == 0 and len(reports) == 14
    assert rows("MATCH (p {name: 'Mia Chen'}) OPTIONAL MATCH (p)-[w:WORKS_AT]->(c) RETURN c.name, type(w), id(c)") == \
        [{"c.name": None, "type(w)": None, "id(c)": None}]
    done = rows("MATCH (p:Person) OPTIONAL MATCH (p)-[:WORKS_ON]->(x) WHERE x.status = 'done' RETURN p.name, x.name")
    assert len(done) == 14 and {r["x.name"] for r in done} == {None, "Delta"}  # WHERE on OPTIONAL MATCH keeps the rows
    paused = rows("MATCH (a:Person)-[:WORKS_AT]->(c) MATCH (c)-[:OWNS]->(x) WHERE x.status = 'paused' RETURN a.name")
    assert len(paused) == 5                                                 # the second clause starts from c
    assert rows("OPTIONAL MATCH (n:Nobody) RETURN n, count(*)") == [{"n": None, "count(*)": 1}]
    assert [r["plan"] for r in rows("EXPLAIN MATCH (n) OPTIONAL MATCH (n)-[r]->(m) RETURN n")] == \
        ["Match (n)", "Optional match (n)-[r]->(m)", "Return n"]


@pytest.mark.parametrize("query, says", [
    ("CREATE (:Person {name: 'x'})", "read-only"),
    ("MATCH (n) DETACH DELETE n", "read-only"),
    ("MATCH (n:Person RETURN n", "offset 6"),
    ("MATCH (a)-[r]->(b)-[s]->(c) RETURN a", "one node or one relationship"),
    ("RETURN 1", "doesn't understand"),
    ("MATCH (n) WHERE n.age + 1 > 3 RETURN n", "can't test this in WHERE"),
    ("MATCH (n) RETURN n ORDER BY n.age", "orders by a returned column"),
    ("MATCH (n {name: $who}) RETURN n", "missing parameter $who"),
])
def test_what_it_refuses_says_why(query, says):
    with pytest.raises(S.QueryError, match=says.replace("$", r"\$")):
        S.run(G, query, {})


def test_generated_people_for_big_graphs():
    big = S.Graph.load(S.GRAPH, people=500)
    assert len(big.nodes) == len(G.nodes) + 500 and len(big.rels) > len(G.rels) + 1000
    assert S.Graph.load(S.GRAPH, people=500).rels == big.rels                 # the same every time


@pytest.fixture(scope="module")
def url():
    server = S.serve(G, port=0, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def fetch(url, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as ex:
        return ex.code, dict(ex.headers), ex.read()


def test_the_server_serves_what_the_page_calls(url):
    status, headers, html = fetch(url + "/console")
    assert status == 200 and b"<title>" in html and "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert json.loads(fetch(url + "/console/config.json")[2])["schema"] is True
    assert fetch(url + "/console/vendor/force-graph.min.js")[0] == 200
    assert fetch(url + "/console/vendor/../../install.py")[0] == 404
    assert json.loads(fetch(url + "/schema")[2])["nodes"] == len(G.nodes)
    status, _, body = fetch(url + "/opencypher", {"query": "MATCH (n) RETURN n", "params": {}, "read_only": True, "page_size": 10})
    first = json.loads(body)
    assert status == 200 and len(first["rows"]) == 10 and first["cursor"]
    rest = json.loads(fetch(f"{url}/opencypher/cursors/{first['cursor']}?page_size=100")[2])
    assert len(first["rows"]) + len(rest["rows"]) == len(G.nodes) and "cursor" not in rest
    assert fetch(f"{url}/opencypher/cursors/{first['cursor']}")[0] == 404                # each is read once
    status, _, body = fetch(url + "/opencypher", {"query": "CREATE (n)", "params": {}, "read_only": True})
    assert status == 400 and "read-only" in json.loads(body)["error"]


def test_the_page_against_the_sample_server(browser, url):  # noqa: F811
    page = browser.new_page(viewport={"width": 1200, "height": 900})
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    try:
        page.goto(url + "/console")
        until(page, "document.querySelectorAll('#labels li').length >= 4")
        assert page.title() == "Sample graph"
        assert page.locator("#totals .stat strong").all_inner_texts() == ["25", "72", "1"]   # nodes, relationships, load
        page.click("#rtypes li >> text=KNOWS")                              # the side panel's query for a type
        until(page, "document.querySelector('#table td')")
        page.click(".tabs button[data-pane=g2d]")
        until(page, "document.getElementById('stage').dataset.laidOut")
        until(page, "Number(document.getElementById('stage').dataset.names) > 5")
        page.fill("#query", "MATCH (n:Person RETURN n")
        page.click("#run")
        until(page, "document.getElementById('error').textContent")
        assert "offset 6" in page.inner_text("#error") and 't-err">' in page.inner_html("#highlight")
        assert problems == []
    finally:
        page.close()
