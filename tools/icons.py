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

"""The node icons in ui/console.html, from Lucide (https://lucide.dev, ISC; ui/vendor/LICENSE-lucide):

    python tools/icons.py PATH/TO/lucide-static/package           # write them into ui/console.html
    python tools/icons.py PATH/TO/lucide-static/package --check   # change nothing; fail if they differ

PATH is an unpacked lucide-static tarball from registry.npmjs.org (its icon-nodes.json). Each icon in
NAMES becomes one SVG path string (circles, rectangles, lines and polylines written as paths), so the
page draws it with canvas Path2D in both graph views. They go between the `// <icons>` and
`// </icons>` lines of console.html, as `const ICONS = {...}`. To add an icon: add its Lucide name
here, run this, and use it in console.html's ICON_RULES. The standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "ui" / "console.html"
NAMES = ["user", "users", "building", "landmark", "map-pin", "globe", "folder", "file-text", "book", "package",
         "shopping-cart", "receipt", "wallet", "calendar", "film", "tag", "server", "cpu", "database", "mail", "phone",
         "link", "briefcase", "graduation-cap", "car", "plane", "shield", "key", "git-branch", "hash", "box", "circle-question-mark",
         "search", "chevron-right", "clock-3", "waypoints", "shapes", "arrow-right", "x"]        # the side panel's
START, END = "// <icons>", "// </icons>"


NUM = r"-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?"


def absolute_start(d: str) -> str:
    """A path that starts with a relative move (m) made to start with an absolute one (M): joined after another
    path, an m would move from where that one ended. Pairs after the first are relative line-tos, so they get an l."""
    m = re.match(rf"\s*m\s*({NUM})[\s,]*({NUM})(.*)", d, re.S)
    if not m:
        return d
    rest = m.group(3)
    return f"M{m.group(1)} {m.group(2)}" + ("l" + rest.lstrip(" ,") if re.match(rf"[\s,]*{NUM}", rest) else rest)


def num(v) -> str:
    return f"{float(v):g}"


def arc_circle(cx, cy, rx, ry) -> str:
    cx, cy, rx, ry = map(float, (cx, cy, rx, ry))
    return (f"M{num(cx - rx)} {num(cy)}a{num(rx)} {num(ry)} 0 1 0 {num(2 * rx)} 0"
            f"a{num(rx)} {num(ry)} 0 1 0 {num(-2 * rx)} 0")


def element_path(tag: str, a: dict) -> str:
    """One SVG element as path data."""
    if tag == "path":
        return absolute_start(a["d"])
    if tag == "circle":
        return arc_circle(a["cx"], a["cy"], a["r"], a["r"])
    if tag == "ellipse":
        return arc_circle(a["cx"], a["cy"], a["rx"], a["ry"])
    if tag == "line":
        return f"M{num(a['x1'])} {num(a['y1'])}L{num(a['x2'])} {num(a['y2'])}"
    if tag in ("polyline", "polygon"):
        pts = [float(p) for p in re.split(r"[\s,]+", a["points"].strip())]
        d = "M" + "L".join(f"{num(x)} {num(y)}" for x, y in zip(pts[::2], pts[1::2]))
        return d + ("Z" if tag == "polygon" else "")
    if tag == "rect":
        x, y, w, h = (float(a.get(k, 0)) for k in ("x", "y", "width", "height"))
        rx = float(a.get("rx", a.get("ry", 0)))
        ry = float(a.get("ry", rx))
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if not rx:
            return f"M{num(x)} {num(y)}h{num(w)}v{num(h)}h{num(-w)}Z"
        return (f"M{num(x + rx)} {num(y)}h{num(w - 2 * rx)}a{num(rx)} {num(ry)} 0 0 1 {num(rx)} {num(ry)}"
                f"v{num(h - 2 * ry)}a{num(rx)} {num(ry)} 0 0 1 {num(-rx)} {num(ry)}h{num(-(w - 2 * rx))}"
                f"a{num(rx)} {num(ry)} 0 0 1 {num(-rx)} {num(-ry)}v{num(-(h - 2 * ry))}"
                f"a{num(rx)} {num(ry)} 0 0 1 {num(rx)} {num(-ry)}Z")
    raise SystemExit(f"an SVG element this doesn't convert: {tag}")


def block(package: Path) -> str:
    nodes = json.loads((package / "icon-nodes.json").read_text())
    version = json.loads((package / "package.json").read_text())["version"]
    missing = [n for n in NAMES if n not in nodes]
    if missing:
        raise SystemExit(f"not in this Lucide: {', '.join(missing)}")
    lines = [f"// Lucide {version} (https://lucide.dev, ISC: vendor/LICENSE-lucide), written by tools/icons.py: edit that, not these.",
             "const ICONS = {"]
    for name in NAMES:
        d = "".join(element_path(tag, attrs) for tag, attrs in nodes[name])
        lines.append(f'  "{name}": "{d}",')
    return START + "\n" + "\n".join(lines) + "\n};\n" + END


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("package", type=Path, help="an unpacked lucide-static package (holding icon-nodes.json)")
    ap.add_argument("--check", action="store_true", help="change nothing; fail if console.html's icons differ")
    a = ap.parse_args()
    page = PAGE.read_text()
    if START not in page or END not in page:
        raise SystemExit(f"console.html needs a {START} line and a {END} line")
    new = page[:page.index(START)] + block(a.package) + page[page.index(END) + len(END):]
    if a.check:
        raise SystemExit(0 if new == page else "console.html's icons differ: run python tools/icons.py")
    PAGE.write_text(new)
    print(f"wrote {len(NAMES)} icons into {PAGE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
