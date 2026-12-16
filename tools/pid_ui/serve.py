# /// script
# requires-python = ">=3.11"
# ///
"""The PID panel without Home Assistant: the real page (custom_components/climate_cruise_pid/www/panel.html) in a
fake Home Assistant (web/fake_ha.js) answering from a one-off dump of the real house (data/dump.json.gz).

    uv run tools/pid_ui/serve.py              # http://127.0.0.1:4015
    uv run tools/pid_ui/serve.py --out site/  # the same as static files (a hosted demo)

The page is read again at each load: edit www/panel.html and reload. Plotly is the integration's bundled copy (www/).
"""

from __future__ import annotations

import argparse
import re
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
WWW = HERE.parents[1] / "custom_components" / "climate_cruise_pid" / "www"
PANEL = WWW / "panel.html"
WEB, DUMP = HERE / "web", HERE / "data" / "dump.json.gz"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".json": "application/json", ".gz": "application/gzip"}


def panel_html() -> str:
    """The panel page, with the demo clock before any of its own scripts (the same Date in both windows)."""
    clock = (WEB / "clock.js").read_text()
    html = PANEL.read_text()
    # The panel is dark by the visitor's system (prefers-color-scheme); here by the switch on the page around it:
    # the dark variables apply under `html.dark`, which web/index.html sets (and the panel's render() reads again).
    html, n = re.subn(r"@media \(prefers-color-scheme: dark\) \{\s*:root \{(.*?)\}\s*\}", r":root.dark {\1}", html, flags=re.S)
    assert n == 1, "panel.html's dark theme changed: adapt panel_html()"
    sync = 'try { document.documentElement.classList.toggle("dark", parent.document.documentElement.classList.contains("dark")); } catch (_) {}'
    return html.replace("<head>", f"<head>\n<script>\n{clock}{sync}</script>", 1)


def files() -> dict[str, tuple[bytes, str]]:
    out = {"/panel.html": panel_html().encode(), "/dump.json.gz": DUMP.read_bytes()}
    for f in WWW.glob("plotly-*.min.js"):  # the name the page asks for, as panel.py serves it
        out["/climate_cruise_pid_" + f.name] = f.read_bytes()
    for f in WEB.iterdir():
        out["/" + ("" if f.name == "index.html" else f.name)] = f.read_bytes()
    return {path: (body, TYPES.get(Path(path).suffix, TYPES[".html"])) for path, body in out.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=4015)
    ap.add_argument("--out", type=Path, help="write static files there instead of serving")
    args = ap.parse_args()
    if args.out:
        shutil.rmtree(args.out, ignore_errors=True)
        args.out.mkdir(parents=True)
        for path, (body, _) in files().items():
            (args.out / (path.lstrip("/") or "index.html")).write_bytes(body)
        print(f"wrote {args.out}")
        return

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            hit = files().get(self.path.split("?")[0])
            if not hit:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", hit[1])
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(hit[0])

        def log_message(self, *a) -> None:
            pass

    print(f"http://127.0.0.1:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
