<!-- menu -->
[Features](features.md) · **Using the page** · [Serving it](serving.md) · [Development](development.md) · [Security](security.md) · [References](index.md)

**Using the page:** [Overview](using.md) · **Graph views**
<!-- /menu -->

# Graph views

> **For:** anyone drawing an answer. **You'll find:** what the 3D and 2D views draw and how, moving
> round them, the size limit, and expanding a node to explore.

## What is drawn

The **3D** tab uses [3d-force-graph](https://github.com/vasturiano/3d-force-graph) (three.js, WebGL),
the **2D** tab [force-graph](https://github.com/vasturiano/force-graph) (a canvas). Each is loaded from
`/console/vendor/` the first time its tab opens, so a page that only shows tables never loads them.

The page looks through every value of every row, including lists and maps inside them, for:

| Value | Recognised by | Drawn as |
|---|---|---|
| A node | `id`, `labels` and `properties` | An icon on a disc, both by its first label ([Icons](#icons)) |
| A relationship | `id`, `type`, `start` and `end` | A line with an arrow, start to end |
| A path | `nodes` and `relationships` | Its nodes and relationships |

So `RETURN n`, `RETURN a, r, b`, `RETURN p` and `RETURN collect(n)` all draw. A query that returns only
properties (`RETURN n.name`) has nothing to draw, and the view says so.

**A relationship whose ends the answer didn't return** is drawn with grey placeholders for them, and
the line above the graph counts them ("ends not in the answer"). Return the nodes too
(`RETURN a, r, b`) to see them properly.

**Each label keeps one colour** everywhere: in the graph, the legend below it, the side panel and the
details of a node. Six colours go round the labels in the schema's order (or the order of
`db.labels()`), then any others in the order they are met, so a label has the same colour from one
answer to the next. The legend shows the labels drawn.

## Icons

Each node is a disc in its first label's colour, with an icon for that label on it, and its name under
it. The legend below the graph shows each label's icon and colour.

The icon comes from the label's name: its words (`BankAccount` is "bank" and "account",
`home_address` is "home" and "address", plurals too) are looked up in a list of words for each icon,
and the first icon with a match is the one:

| Icon | For labels with words such as |
|---|---|
| A person (`user`) | person, user, member, employee, customer, author, actor, student, contact, manager |
| People (`users`) | group, team, community |
| A building (`building`) | company, organisation, business, employer, supplier, vendor, office |
| A bank (`landmark`) | bank, institution, government, agency |
| A map pin (`map-pin`) | city, place, location, address, region, site, venue |
| A globe (`globe`) | country, nation, world |
| A folder (`folder`) | project, repository, workspace |
| A document (`file-text`) | document, file, paper, article, report, page, note |
| Others | book, product, order, transaction, account, event, movie, tag/topic/skill, server, device, database, email, phone, link, job, school, vehicle, flight, policy, key, branch/version, id |
| A box (`box`) | anything else |
| A question mark (`circle-question-mark`) | a placeholder: a relationship's end the answer didn't return |

The full list is `ICON_RULES` in [ui/console.html](../ui/console.html). **A server can choose** a
label's icon in its `config.json` ([Server contract](server-contract.md#consoleconfigjson)), by
the icon's Lucide name, from those the page has:

```json
{"icons": {"Customer": "user", "Shipment": "package"}}
```

* **Up to 1,000 nodes.** Past that, nodes are plain dots, which draw faster (as before icons).
* The icon's colour is the background's, on the label's colour, so it reads in light and dark.
* In **3D** the icons are drawn on the layer over the view, like the names, sized by each node's
  distance, the nearest on top. Far away, where a node is only a few pixels wide, the disc is drawn
  without its icon. The library's spheres are still there, unseen, so hovering and clicking work as
  before.

## Names on the graph

Each node has its name written under it, and each relationship its type, at its middle:

| On | Written | |
|---|---|---|
| A node | Its `name`, else its `title`, else its first label | Cut at 24 characters, with "…" |
| A relationship | Its type | Smaller, in the muted colour |
| A placeholder | Nothing | Hover for its id |

* **Up to 300 nodes.** Past that the names would cover the graph, so they aren't drawn, and the line
  above the graph says so. Hover still shows a node's name.
* **Names** (beside **Draw up to**) switches them off and on, and the choice is remembered in this
  browser.
* The text stays the same size on screen however far you zoom, and is outlined in the background
  colour so it reads over lines.
* In **2D** the 2D library draws it with the graph. In **3D** it is drawn on a layer over the 3D
  view, placed at each node's position on screen every frame. It is drawn on top of everything, so a
  name can show over a node in front of it; names behind the camera aren't drawn.

## Moving round

| | 3D | 2D |
|---|---|---|
| Drag the background | Turn | Pan |
| Scroll | Zoom | Zoom |
| Drag a node | Move it, and pin it where you drop it | The same |
| Right-click a pinned node | Let it go, back into the layout | The same |
| Hover a node | Its labels and its `name` or `title`, and it, its neighbours and the relationships between them highlighted | The same |
| Hover a relationship | Its type, and it and its two ends highlighted | The same (3D's thin lines are harder to hit) |
| Click a node | Its details, in a box ([below](#details)) | The same |
| Click a relationship | Its details | The same (3D's thin lines are harder to hit) |

**Highlighting:** while the pointer is on a node, it, its neighbours and the relationships between them
stay as they are and everything else fades back; on a relationship, it and its two ends do. Highlighted
relationships are thicker, in the accent colour, with particles moving along them from start to end. It
works up to 1,000 nodes; past that, the 3D library would rebuild every line on each hover.

**Pinning:** a node you drag stays where you drop it while the rest of the layout moves around it,
so you can pull a graph into the shape you want. A pinned node has a second, outer ring in the text colour, and the
line above the graph counts them ("2 pinned"). Right-click one to let it go. Pins last until the graph
is drawn again (a new query, another tab, the theme, **Draw up to**); expanding keeps them.

When a graph is first drawn, and after expanding, the view zooms to fit when the layout settles; not
after dragging, so the view stays where you left it. Switching tab or theme draws it again. Leaving a graph
tab stops the drawing, so it doesn't keep the GPU busy. 3D needs WebGL; without it the tab says to use
2D.

## The size limit

**Draw up to** sets the most nodes drawn: 100, 500, **1,000** (the default), 2,000, 5,000 or 10,000.
The line above the graph says how many of how many nodes and relationships are drawn, and gives advice
past the sizes that stop being readable:

* over **500** nodes: narrow the query (labels, properties, `LIMIT`);
* over **2,000** in 3D: 3D is slow at this size, try 2D.

Past 1,000 nodes the views draw less to keep up: no arrows, a shorter layout, and in 3D coarser dots
and fainter lines. The numbers behind these limits are in [How big a graph](graph-size.md).

With `pages`, an answer may have more rows than were fetched. **Fetch more rows to draw** fetches pages
of 5,000 until there are ten times the limit (enough for the nodes and most of their relationships), or
none are left.

## Details

Clicking a node opens a box at the top right with:

* its **icon** on its label's colour, its **name** (its `name`, else its `title`, else its first label),
  and its **labels** as chips;
* a table of its **id** and its **properties**, as text: values as stored, lists joined with commas,
  `null` in italics;
* **Expand neighbours** ([below](#expanding-a-node));
* the node as the server sent it, under **JSON**, folded away.

Clicking a relationship shows its **type**, the names of the nodes it goes **from** and **to**, its id and
its properties. A placeholder says it isn't in the answer. Everything in the box is set as text, never
HTML. The cross closes it.

## Expanding a node

To explore a graph too big to draw, start small and grow it:

1. Run a query for one node or a few, for example
   `MATCH (p:Person {name: $name}) RETURN p`.
2. Open **3D** or **2D**, and click a node.
3. Click **Expand neighbours**. The page sends:

    ```cypher
    MATCH (a)-[r]-(b) WHERE id(a) = $id RETURN a, r, b LIMIT 100
    ```

    with the node's id, read-only, and adds what comes back beside it. The node is drawn larger, and
    the button says **Expanded**.
4. Click a new node and expand it, and so on.

What was expanded:

* **is always drawn**, whatever the size limit: it was asked for by hand;
* **stays** when you switch between 3D and 2D;
* **goes** with the next query, or with **Back to the answer**.

A node with more than 100 relationships shows its first 100, and says so.
