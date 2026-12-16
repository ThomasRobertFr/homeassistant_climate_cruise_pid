# PID UI

The Climate Cruise PID panel without Home Assistant, on a frozen week of data: for working on the panel, and for a
hosted demo.

```bash
uv run tools/pid_ui/serve.py              # http://127.0.0.1:4015
uv run tools/pid_ui/serve.py --out site/  # the same as static files
```

| File | What it is |
|---|---|
| `data/dump.json.gz` | The frozen data: a living room and a bedroom regulated from 28 November 17:00 to 5 December 17:00, 2026. It was recorded from a real house, then cleaned by hand (English names and generic entity ids, the cycles lost to restarts filled in) and is not generated again. It is kept gzipped (the page unpacks it with `DecompressionStream`); `gunzip -k` it to read it. |
| `serve.py` | The local server (`--out` writes static files). Reads `www/panel.html` at each load: edit it and reload. |
| `web/` | The demo page (light / dark switch), the fake Home Assistant (`fake_ha.js`: the rooms command, history, the stream), the demo clock (stopped at the end of the data: 5 December 17:00). |

The panel's Plotly is the copy bundled in `www/`. The buttons (reset integral, clear hold, force update) only show a toast.
A new websocket command or Home Assistant call in `panel.html` needs its answer in `web/fake_ha.js`.
