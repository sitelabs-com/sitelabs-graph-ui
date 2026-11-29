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

"""tools/icons.py: SVG elements as path data, joined into one path per icon, and the icons in the page."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import icons as I  # noqa: E402


@pytest.mark.parametrize("d, want", [
    ("m12 5 7 7-7 7", "M12 5l7 7-7 7"),          # joined after another path, a relative move would start from its end
    ("m21 2-2 2", "M21 2l-2 2"),
    ("m-1.5.5h3", "M-1.5 .5h3"),
    (" m 3,4 5,6z", "M3 4l5,6z"),
    ("M5 12h14", "M5 12h14"),                    # already absolute: as it is
])
def test_a_path_starts_with_an_absolute_move(d, want):
    assert I.absolute_start(d) == want


def test_shapes_become_paths():
    assert I.element_path("circle", {"cx": "12", "cy": "7", "r": "4"}) == "M8 7a4 4 0 1 0 8 0a4 4 0 1 0 -8 0"
    assert I.element_path("line", {"x1": "3", "y1": "4", "x2": "5", "y2": "6"}) == "M3 4L5 6"
    assert I.element_path("polyline", {"points": "1 2 3 4"}) == "M1 2L3 4"
    assert I.element_path("rect", {"x": "2", "y": "2", "width": "4", "height": "4"}) == "M2 2h4v4h-4Z"
    assert I.element_path("rect", {"x": "0", "y": "0", "width": "10", "height": "6", "rx": "2"}).startswith("M2 0h6a2 2 0 0 1 2 2")


def test_the_page_has_every_icon_and_no_relative_join():
    page = (ROOT / "ui" / "console.html").read_text()
    block = page[page.index("// <icons>"):page.index("// </icons>")]
    icons = dict(re.findall(r'^  "([\w-]+)": "([^"]+)",$', block, re.M))
    assert list(icons) == I.NAMES
    for name, d in icons.items():
        assert d.startswith("M"), name
        # each path the tool joined starts with M, so a lowercase m can only follow a close (z), as SVG allows
        assert not re.search(r"[^zZ\s]\s*m", d), name
