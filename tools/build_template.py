#!/usr/bin/env python3
"""Build template/wrapped.html: one self-contained file, fonts and logos inlined.

    python3 tools/build_template.py

Agents never touch the template. They only fill wrapped.json.
"""
import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "template" / "src"


def data_url(path, mime):
    return "data:%s;base64,%s" % (mime, base64.b64encode(path.read_bytes()).decode())


html = (SRC / "index.html").read_text()
app = (SRC / "app.js").read_text()
html = html.replace("/*%%APP%%*/", app)
html = html.replace("%%FONT%%", data_url(ROOT / "assets" / "fonts" / "Geist.woff2", "font/woff2"))
html = html.replace("%%LOGO%%", data_url(ROOT / "assets" / "qvac-wordmark.svg", "image/svg+xml"))
html = html.replace("%%BADGE%%", data_url(ROOT / "assets" / "built-with-qvac-dark-mode-landscape-transparent.svg", "image/svg+xml"))
assert "%%" not in html.replace("'%%'", ""), "unreplaced placeholder"
out = ROOT / "template" / "wrapped.html"
out.write_text(html)
print("Wrote %s (%d KB)" % (out, len(html) // 1024))
