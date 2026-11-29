"""The page's script list, checked against what is on disk.

There is no build step: `web/index.html` names each file and the browser loads
it. So three things can go wrong that nothing else catches -

* a file exists but is never loaded, so a feature silently does nothing;
* the page loads a file that was renamed or deleted, so the console shows a 404
  and the UI stops halfway through boot;
* a file is not valid JavaScript, which is a blank page.

The last one is a `node --check` gate in CI; the first two are here.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
INDEX = (WEB / "index.html").read_text(encoding="utf-8")

#: `<script src="...">` in load order.
SCRIPTS = re.findall(r'<script[^>]+src="([^"]+)"', INDEX)

#: Files the server injects instead of the page naming them.
INJECTED = {"desktop-bridge.js"}


def test_the_page_loads_scripts_and_names_them_relative():
    assert SCRIPTS, "index.html loads no scripts at all"
    for src in SCRIPTS:
        assert not src.startswith(("/", "http://", "https://", "//")), src


def test_every_script_the_page_loads_exists():
    missing = [src for src in SCRIPTS if not (WEB / src).is_file()]
    assert not missing, f"index.html loads files that do not exist: {missing}"


def test_every_screen_and_lab_file_is_loaded_by_the_page():
    """A module nothing loads is dead weight, or a feature that quietly died."""
    unloaded = sorted(
        path.name
        for path in WEB.glob("*.js")
        if path.name not in SCRIPTS and path.name not in INJECTED
    )
    assert not unloaded, (
        "these files are in web/ but no script tag loads them: "
        f"{unloaded}"
    )


def test_the_demo_scripts_load_last_but_before_the_app():
    """The demo installs `window.GUZZI_DEMO`; app.js reads it at boot."""
    assert SCRIPTS.index("demo-api.js") < SCRIPTS.index("app.js")
    assert SCRIPTS.index("demo-lab.js") < SCRIPTS.index("app.js")
    # ...and demo-lab needs the helpers demo-api publishes, so it must follow.
    assert SCRIPTS.index("demo-api.js") < SCRIPTS.index("demo-lab.js")


def test_the_page_never_references_a_global_url():
    """Everything is relative: the page is served from loopback, a LAN host
    and a static site, and a baked-in origin breaks at least two of them."""
    for pattern in ("http://127.0.0.1", "http://localhost", "https://api."):
        assert pattern not in INDEX, pattern
