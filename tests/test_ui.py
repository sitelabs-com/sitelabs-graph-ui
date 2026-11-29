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

"""The UI against a stand-in server, for each set of features a backend can have, and the install.
The browser tests need Playwright, and skip without it:

    pip install playwright pytest && playwright install chromium
    python -m pytest
"""
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install as I  # noqa: E402

CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'")
FULL = {"title": "Full", "schema": True, "pages": True, "profile": True, "past": True, "cancel": True}
PLAIN = {"title": "Plain", "schema": False, "pages": False, "profile": False, "past": False, "cancel": False}
NODE = {"id": "a", "labels": ["Person"], "properties": {"name": "Ann"}}
REL = {"id": "r", "type": "KNOWS", "start": "a", "end": "b", "properties": {}}


class Backend(http.server.BaseHTTPRequestHandler):
    config, seen = FULL, []

    def log_message(self, *a):
        pass

    def answer(self, body, status=200, kind="application/json", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/console":
            return self.answer((I.UI / "console.html").read_bytes(), kind="text/html",
                               headers={"Content-Security-Policy": CSP})
        if self.path == "/console/config.json":
            return self.answer(type(self).config)
        if self.path.startswith("/console/vendor/"):
            return self.answer((I.UI / "vendor" / self.path.rsplit("/", 1)[1]).read_bytes(), kind="text/javascript")
        if self.path == "/session":
            if "pg=1" in (self.headers.get("Cookie") or ""):
                return self.answer({"signed_in": True, "name": "ann", "role": "read"})
            return self.answer({"signed_in": False})
        if self.path == "/schema":
            return self.answer({"load": 1, "nodes": 2, "relationships": 1, "labels": [{"name": "Person", "count": 2}],
                                "node_types": [], "relationship_types": [{"name": "KNOWS", "count": 1}]})
        self.answer({"error": "not here"}, 404)

    def do_POST(self):
        if self.path == "/session":
            type(self).seen.append({"session": self.headers.get("X-API-Key")})
            return self.answer({"name": "ann", "role": "read"}, headers={"Set-Cookie": "pg=1; Path=/; HttpOnly; SameSite=Strict"})
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append(body)
        q = body["query"]
        if "db.labels" in q:
            return self.answer({"columns": ["label"], "rows": [{"label": "Person"}], "stats": {}})
        if "db.relationshipTypes" in q:
            return self.answer({"columns": ["relationshipType"], "rows": [{"relationshipType": "KNOWS"}], "stats": {}})
        if q.startswith("CREATE"):
            return self.answer({"error": "read-only"}, 400)
        if "$id" in q:
            near = {"id": "b", "labels": ["Person"], "properties": {"name": "Bob"}}
            return self.answer({"columns": ["a", "r", "b"], "rows": [{"a": NODE, "r": REL, "b": near}], "stats": {}})
        if q.startswith("ONE"):
            return self.answer({"columns": ["a"], "rows": [{"a": NODE}], "stats": {}})
        if q.startswith("BAD"):
            return self.answer({"error": "OpenCypherSyntaxError: expected ')' (near 'x', offset 4)"}, 400)
        self.answer({"columns": ["a", "r"], "rows": [{"a": NODE, "r": REL}], "stats": {}})


    def do_DELETE(self):
        if self.path == "/session":
            return self.answer({"signed_out": True}, headers={"Set-Cookie": "pg=; Path=/; Max-Age=0"})
        self.answer({"error": "not here"}, 404)


def serve(config):
    handler = type("H", (Backend,), {"config": config, "seen": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, handler


def test_install_copies_and_checks(tmp_path):
    target = tmp_path / "graph-ui"
    manifest = I.install(target)
    assert manifest["version"] == I.version() and I.check(target) == []
    assert set(manifest["files"]) >= {"console.html", "vendor/3d-force-graph.min.js", "vendor/force-graph.min.js",
                                      "vendor/LICENSE-force-graph", "vendor/LICENSE-3d-force-graph"}
    (target / "console.html").write_text("edited")
    assert I.check(target) == ["console.html differs"]
    (target / "extra").write_text("x")
    assert "extra differs" in I.check(target)
    I.install(target)                                                    # its own copy: replaced
    assert I.check(target) == [] and not (target / "extra").exists()
    other = tmp_path / "other"
    other.mkdir()
    (other / "mine").write_text("x")
    with pytest.raises(SystemExit, match="not replacing"):
        I.install(other)
    assert (other / "mine").exists()


def until(page, expression, seconds=60):
    end = time.time() + seconds
    while not page.evaluate(expression):
        assert time.time() < end, expression
        page.wait_for_timeout(50)


def no_browser(reason: str):
    """Skip, unless CI asked for the browser (REQUIRE_BROWSER=1), where a skip would hide a broken setup."""
    if os.environ.get("REQUIRE_BROWSER") == "1":
        pytest.fail(f"{reason} (and REQUIRE_BROWSER=1)", pytrace=False)
    pytest.skip(reason)


@pytest.fixture(scope="module")
def browser():
    try:
        from playwright import sync_api as api
    except ImportError:
        no_browser("Playwright is not installed")
    with api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except api.Error as ex:
            no_browser(f"no browser: {str(ex)[:80]}")
        yield b
        b.close()


@pytest.mark.parametrize("config", [FULL, PLAIN])
def test_the_page_shows_what_the_server_has(browser, config):
    server, handler = serve(config)
    page = browser.new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    try:
        page.goto(f"http://127.0.0.1:{server.server_address[1]}/console")
        until(page, "document.querySelector('#labels li')")
        assert page.title() == config["title"]
        assert page.is_visible("#profile") == config["profile"] and page.is_visible("#cancel") == config["cancel"]
        assert page.is_visible("#atload") == config["past"]
        assert page.is_visible(".tabs button[data-pane=prof]") == config["profile"]
        assert page.is_visible("#labels li small") == config["schema"]
        page.click("#run")
        until(page, "document.querySelector('#table td')")
        sent = next(x for x in reversed(handler.seen) if "db." not in x["query"])
        assert sent["read_only"] is True and ("page_size" in sent) == config["pages"] and "profile" not in sent
        for kind in ("g2d", "g3d"):
            page.click(f".tabs button[data-pane={kind}]")
            until(page, "document.getElementById('stage').dataset.laidOut")
            assert "ends not in the answer" in page.inner_text("#graphnote")
        page.fill("#query", "CREATE (:Item)")
        page.click("#run")
        until(page, "document.getElementById('error').textContent")
        assert "read-only" in page.inner_text("#error") and problems == []
    finally:
        page.close()
        server.shutdown()


@pytest.fixture
def page(browser):
    server, handler = serve(FULL)
    p = browser.new_page(viewport={"width": 1200, "height": 900})
    p.problems = []
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    p.handler = handler
    p.goto(f"http://127.0.0.1:{server.server_address[1]}/console")
    until(p, "document.querySelector('#labels li')")
    yield p
    p.close()
    server.shutdown()


def run(p, query):
    p.fill("#query", query)
    p.click("#run")
    until(p, "document.getElementById('cancel').disabled")


@pytest.mark.parametrize("kind", ["g2d", "g3d"])
def test_expanding_a_node_adds_its_neighbours(page, kind):
    run(page, "ONE")
    page.click(f".tabs button[data-pane={kind}]")
    until(page, "document.getElementById('stage').dataset.laidOut")
    assert "1 of 1 nodes" in page.inner_text("#graphnote")
    page.wait_for_timeout(700)
    box = page.locator("#stage").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_timeout(400)                                           # picking happens on a drawn frame
    page.mouse.down()
    page.mouse.up()
    until(page, "!document.getElementById('inspect').hidden", 20)
    assert page.inner_text("#iname") == "Ann" and "Person" in page.inner_text("#ikinds")
    page.click("#expand")
    until(page, "document.getElementById('graphnote').textContent.includes('2 of 2 nodes')")
    sent = page.handler.seen[-1]
    assert sent["read_only"] is True and sent["params"] == {"id": "a"} and "1 expanded" in page.inner_text("#graphnote")
    assert page.is_disabled("#expand") and page.is_visible("#resetgraph")
    other = "g3d" if kind == "g2d" else "g2d"
    page.click(f".tabs button[data-pane={other}]")                       # it carries over to the other view
    until(page, "document.getElementById('stage').dataset.laidOut")
    assert "2 of 2 nodes" in page.inner_text("#graphnote")
    page.click("#resetgraph")
    until(page, "document.getElementById('stage').dataset.laidOut")
    assert "1 of 1 nodes" in page.inner_text("#graphnote") and not page.is_visible("#resetgraph")
    assert page.problems == []


@pytest.mark.parametrize("kind", ["g2d", "g3d"])
def test_a_dragged_node_stays_where_it_is_dropped(page, kind):
    run(page, "ONE")
    page.click(f".tabs button[data-pane={kind}]")
    until(page, "document.getElementById('stage').dataset.laidOut")
    page.wait_for_timeout(700)
    box = page.locator("#stage").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.wait_for_timeout(400)                                           # picking happens on a drawn frame
    page.mouse.down()
    for step in range(1, 11):
        page.mouse.move(x + 8 * step, y + 4 * step)
        page.wait_for_timeout(30)
    page.mouse.up()
    until(page, "drawn.get('a').fx !== undefined", 20)
    pinned = page.evaluate("[drawn.get('a').fx, drawn.get('a').fy, drawn.get('a').fz]")
    assert (pinned[2] is not None) == (kind == "g3d")                    # 3D pins its depth too
    until(page, "document.getElementById('graphnote').textContent.includes('1 pinned')")
    page.wait_for_timeout(1500)                                          # the layout goes on: the node stays put
    assert page.evaluate("[drawn.get('a').x, drawn.get('a').y]") == pinned[:2]
    page.mouse.move(x + 80, y + 40)
    page.wait_for_timeout(400)
    page.mouse.click(x + 80, y + 40, button="right")                     # lets it go
    until(page, "drawn.get('a').fx === undefined", 20)
    assert page.problems == []


@pytest.mark.parametrize("kind", ["g2d", "g3d"])
def test_hovering_highlights_a_node_its_neighbours_and_their_links(page, kind):
    run(page, "MATCH (a)-[r]->(b) RETURN a, r")                         # Ann, and a KNOWS to a placeholder
    page.click(f".tabs button[data-pane={kind}]")
    until(page, "document.getElementById('stage').dataset.laidOut")
    page.wait_for_timeout(700)
    box = page.locator("#stage").bounding_box()

    def screen(expr):                                                    # a point in the graph, on the page
        at = page.evaluate(f"(() => {{ const o = {expr}; const s = view.graph2ScreenCoords(o.x, o.y, o.z); return [s.x, s.y]; }})()")
        return box["x"] + 1 + at[0], box["y"] + 1 + at[1]
    page.mouse.move(*screen("drawn.get('a')"))
    until(page, "document.getElementById('stage').dataset.highlighted === '2'", 20)   # Ann and her neighbour
    assert page.evaluate("hl.links.size") == 1 and page.evaluate("faded(drawn.get('a'))") is False
    assert page.evaluate("view.linkDirectionalParticles()(view.graphData().links[0])") == 3
    mid = "(() => { const l = view.graphData().links[0]; return {x: (l.source.x + l.target.x) / 2, y: (l.source.y + l.target.y) / 2, z: ((l.source.z || 0) + (l.target.z || 0)) / 2}; })()"
    page.mouse.move(box["x"] + 5, box["y"] + 5)                          # away: nothing highlighted
    until(page, "document.getElementById('stage').dataset.highlighted === '0'", 20)
    if kind == "g2d":                                                    # a relationship: it and its ends (3D lines are too thin to hit)
        page.mouse.move(*screen(mid))
        until(page, "hl.links.size === 1 && hl.nodes.size === 2", 20)
    assert page.problems == []


def test_a_new_answer_forgets_what_was_expanded(page):
    run(page, "ONE")
    page.evaluate("extra.done.add('a'); extra.nodes.set('z', {id: 'z', labels: ['X'], properties: {}})")
    run(page, "ONE")
    assert page.evaluate("extra.nodes.size") == 0 and page.evaluate("extra.done.size") == 0


@pytest.mark.parametrize("kind", ["g2d", "g3d"])
def test_names_are_drawn_on_the_graph_and_can_be_switched_off(page, kind):
    run(page, "MATCH (a)-[r]->(b) RETURN a, r")                         # Ann, and a KNOWS to a placeholder
    page.click(f".tabs button[data-pane={kind}]")
    until(page, "document.getElementById('stage').dataset.laidOut")
    until(page, "document.getElementById('stage').dataset.names === '1'")   # Ann's; a placeholder has none
    assert page.is_visible("#overlay") == (kind == "g3d")
    page.uncheck("#names")
    until(page, "document.getElementById('stage').dataset.names === '0'")
    page.reload()                                                       # the choice is remembered
    until(page, "document.querySelector('#labels li')")
    assert page.evaluate("document.getElementById('names').checked") is False
    assert page.problems == []


def test_nodes_get_icons_by_label(page):
    icon = lambda labels: page.evaluate(f"iconFor({{labels: {labels!r}}})")  # noqa: E731
    assert icon(["Person"]) == "user" and icon(["Company"]) == "building" and icon(["City"]) == "map-pin"
    assert icon(["Companies"]) == "building" and icon(["BankAccount"]) == "landmark" and icon(["home_address"]) == "map-pin"
    assert icon(["Widget"]) == "box" and icon([]) == "box" and page.evaluate("iconFor(null)") == "circle-question-mark"
    page.evaluate("features.icons = {Widget: 'cpu', Person: 'no-such-icon'}")   # the server's choice, if the page has it
    assert icon(["Widget"]) == "cpu" and icon(["Person"]) == "user"
    used = page.evaluate("[...ICON_RULES.map(([i]) => i), 'box', 'circle-question-mark']")
    assert all(page.evaluate(f"!!ICONS[{name!r}]") for name in used)         # every icon the rules use is in the page
    run(page, "MATCH (a)-[r]->(b) RETURN a, r")
    for kind in ("g2d", "g3d"):
        page.click(f".tabs button[data-pane={kind}]")
        until(page, "document.getElementById('stage').dataset.laidOut")
        until(page, "document.getElementById('stage').dataset.icons === 'on'")
    assert page.locator("#legend svg path").count() == 1 and page.problems == []   # Person's icon, in the legend


def test_colours_match_and_details_read_as_text(page):
    run(page, "MATCH (a)-[r]->(b) RETURN a, r")
    page.click(".tabs button[data-pane=g2d]")
    until(page, "document.getElementById('stage').dataset.laidOut")
    i = page.evaluate("colourIndex('Person')")
    # the side panel's disc, the graph's node and the legend's disc: one colour
    assert page.evaluate("document.querySelector('#labels li svg circle').style.fill") == f"var({page.evaluate('PALETTE')[i]})"
    assert page.evaluate("drawn.get('a').color") == page.evaluate(f"tokens().nodes[{i}]")
    assert page.evaluate("document.querySelector('#legend svg circle').style.fill") == f"var({page.evaluate('PALETTE')[i]})"
    # a node: its name, its labels, its properties as a table, the JSON folded away
    page.evaluate("showDetails(drawn.get('a')); 0")
    assert page.inner_text("#iname") == "Ann" and page.inner_text("#ikinds") == "Person"
    assert page.locator("#iprops th").all_inner_texts() == ["id", "name"] and not page.evaluate("document.querySelector('#inspect .raw').open")
    assert '"name": "Ann"' in page.evaluate("document.getElementById('details').textContent") and page.is_visible("#expand")
    # a relationship: its type, its ends, and no expanding
    page.evaluate("showLink(view.graphData().links[0]); 0")
    assert page.inner_text("#iname") == "KNOWS" and page.locator("#iprops th").all_inner_texts()[:3] == ["from", "to", "id"]
    assert page.locator("#iprops td").first.inner_text() == "Ann" and not page.is_visible("#expand")
    # a placeholder, and markup from the graph: shown as text, never run
    page.evaluate("showDetails(drawn.get('b')); 0")
    assert page.inner_text("#iname") == "Not in the answer"
    page.evaluate("showDetails({id: 'x', data: {labels: ['<b>L</b>'], properties: {name: '<img src=x onerror=window.__x=1>', tags: ['a', 'b'], none: null}}}); 0")
    assert page.inner_text("#iname") == "<img src=x onerror=window.__x=1>" and page.locator("#inspect img, #inspect b").count() == 0
    assert page.locator("#iprops td").all_inner_texts()[2:] == ["a, b", "null"] and page.evaluate("window.__x") is None
    page.click("#closeinspect")
    assert not page.is_visible("#inspect") and page.problems == []


def test_the_box_highlights_and_shows_where_a_syntax_error_is(page):
    run(page, "MATCH (p:Person {name: $n}) RETURN p.name // who\nLIMIT 3")
    html = page.inner_html("#highlight")
    for mark in ('t-key">MATCH', 't-lab">:Person', 't-par">$n', 't-com">// who', 't-num">3'):
        assert mark in html, mark
    assert page.evaluate("document.getElementById('highlight').textContent.trimEnd()") == page.input_value("#query")
    page.fill("#query", "<img src=x onerror=window.__xss=1>")
    assert page.locator("#highlight img").count() == 0 and page.evaluate("window.__xss") is None
    run(page, "BAD x y")
    assert 't-err">' in page.inner_html("#highlight") and "offset 4" in page.inner_text("#error")
    page.locator("#query").press("End")
    page.locator("#query").type("z")
    assert "t-err" not in page.inner_html("#highlight")                  # typing clears it


def test_completing_labels_and_keywords(page):
    q = page.locator("#query")
    page.fill("#query", "")
    q.type("MATCH (n:Per")
    assert page.inner_text("#complete").strip() == "Person"
    q.press("Tab")
    assert page.input_value("#query") == "MATCH (n:Person" and not page.is_visible("#complete")
    q.type(") RET")
    assert "RETURN" in page.inner_text("#complete")
    q.press("Enter")
    assert page.input_value("#query") == "MATCH (n:Person) RETURN"
    q.type(" LI")
    assert page.is_visible("#complete")
    q.press("Escape")
    assert not page.is_visible("#complete")
    page.fill("#query", "")
    q.press("Tab")
    assert page.input_value("#query") == "  "                            # Tab indents...
    q.press("Escape")
    q.press("Tab")
    assert page.evaluate("document.activeElement.id") != "query"         # ...and Escape, Tab leaves the box


def test_history_keeps_the_last_queries_not_their_parameters(page):
    page.fill("#params", '{"secret": "hunter2"}')
    for q in ("ONE", "ONE two", "ONE"):
        run(page, q)
    items = page.locator("#history li").all_inner_texts()
    assert items == ["ONE", "ONE two"]                                   # newest first, no repeats
    assert "hunter2" not in page.evaluate("localStorage.getItem('graph-ui.history')")
    page.locator("#history li").nth(1).click()
    assert page.input_value("#query") == "ONE two"
    page.reload()
    until(page, "document.querySelector('#labels li')")
    assert page.locator("#history li").count() == 2                      # it survives a reload
    page.click("#clearhistory")
    assert page.locator("#history li").count() == 0 and not page.is_visible("#clearhistory")


def test_signing_in_with_the_key_and_out(browser):
    """login (docs/server-contract.md#login): the key goes once, for a session cookie, and is then
    forgotten; the page sends the cookie, not the key; signing out drops it."""
    server, handler = serve({**FULL, "login": {"sso": True, "keys": True}})
    page = browser.new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    try:
        page.goto(f"http://127.0.0.1:{server.server_address[1]}/console")
        until(page, "!document.getElementById('signin').hidden")
        assert page.is_visible("#keysession") and not page.is_visible("#signout") and not page.is_visible("#who")
        page.fill("#key", "the-key")
        page.click("#keysession")
        until(page, "!document.getElementById('who').hidden")
        assert page.inner_text("#who") == "Signed in as ann (read)" and page.input_value("#key") == ""
        assert {"session": "the-key"} in handler.seen and page.evaluate("localStorage.getItem('graph-ui.key')") == ""
        assert not page.is_visible("#signin") and page.is_visible("#signout")
        page.click("#signout")
        until(page, "document.getElementById('who').hidden")
        assert page.is_visible("#signin") and problems == []
    finally:
        page.close()
        server.shutdown()


def test_without_login_there_is_no_sign_in(browser):
    server, _ = serve(FULL)
    page = browser.new_page()
    try:
        page.goto(f"http://127.0.0.1:{server.server_address[1]}/console")
        until(page, "document.querySelector('#labels li')")
        assert not page.is_visible("#signin") and not page.is_visible("#keysession") and not page.is_visible("#who")
    finally:
        page.close()
        server.shutdown()
