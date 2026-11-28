"""Building the web version: a single piece of code for the website article.

    python3 tools/build_web.py

`dist/web/autokerner-article.html` — insert into the article body as is
(styles, markup, script; calculation — autokerner package in Pyodide, strings —
from the FontLab window, so labels match). `dist/web/preview.html` — the
same insert on a separate page for testing: `preview.html?font=url`
opens a font immediately.
"""

import ast
import json
import os
import sys

TEST_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, TEST_ROOT)

from autokerner import __version__, fontlab_ui, outcome  # noqa: E402
from autokerner.options import FIGURES, PRESET_NOTES, PRESET_TITLES, PRESETS, Options  # noqa: E402

PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/"
MODULES = ["__init__", "unicode_props", "geometry", "model", "zero_model", "zero", "spacing", "kerning", "options", "auto",
           "report", "outcome", "export", "otf", "fontfile", "web"]
# what is configurable on the page (no selection, masters, formulas or marks in the file)
FIELDS = ["spacing", "space", "kerning", "kern_mode", "nbsp_follows_space", "looseness", "spacing_threshold",
          "word_gap", "space_edge", "kern_strength", "kern_threshold", "kern_clearance", "kern_figures",
          "kern_precision", "kern_limit", "kern_round", "kern_max_tight", "kern_max_loose"]


def compact(source):
    """Module without comments and docstrings — lighter page"""
    ast_tree = ast.parse(source)
    for ast_node in ast.walk(ast_tree):
        body_commands = getattr(ast_node, "body", None)
        if isinstance(body_commands, list) and body_commands and isinstance(body_commands[0], ast.Expr) \
                and isinstance(getattr(body_commands[0], "value", None), ast.Constant) and isinstance(body_commands[0].value.value, str):
            ast_node.body = body_commands[1:] or [ast.Pass()]
    return ast.unparse(ast_tree) + "\n"


def data():
    source_files = {}
    for gname in MODULES:
        with open(os.path.join(TEST_ROOT, "autokerner", gname + ".py"), encoding="utf-8") as f:
            source_files[gname + ".py"] = compact(f.read())
    with open(os.path.join(TEST_ROOT, "web", "worker.js"), encoding="utf-8") as f:
        worker_stream = f.read()
    default_values = Options().to_dict()
    return {
        "version": __version__,
        "pyodide": PYODIDE,
        "sources": source_files,
        "worker": worker_stream,
        "texts": {k: list(v) for k, v in fontlab_ui._TEXT.items()},
        "titles": {k: list(v) for k, v in PRESET_TITLES.items()},
        "notes": {k: list(v) for k, v in PRESET_NOTES.items()},
        "presets": PRESETS,
        "preset_keys": fontlab_ui._PRESET_KEYS,
        "defaults": {k: default_values[k] for k in FIELDS},
        "precision": fontlab_ui._PRECISION,
        "limits": fontlab_ui._LIMITS,
        "rounds": fontlab_ui._ROUNDS,
        "figures": list(FIGURES),
        "tr": [[sixteenth.pattern, rec] for sixteenth, rec in fontlab_ui._TR_EN],
        "sample": outcome.DEFAULT_TEXT,
    }


def article():
    with open(os.path.join(TEST_ROOT, "web", "app.css"), encoding="utf-8") as f:
        styles_css = f.read()
    with open(os.path.join(TEST_ROOT, "web", "app.js"), encoding="utf-8") as f:
        script_code = f.read()
    # inside <script> there must be no "</" or "<!--" — otherwise HTML will close the tag early
    pair_data = json.dumps(data(), ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
    script_code = script_code.replace("__AK_DATA__", pair_data)
    return ("<!-- Autokerner %s — web version. Insert into the article as is, do not change anything. Everything lives "
            "inside #ak-app and does not touch the site page. -->\n<div id=\"ak-app\" "
            "class=\"ak\"></div>\n<style>\n%s</style>\n<script>\n%s</script>\n" % (__version__, styles_css, script_code))


PREVIEW = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Autokerner — web</title>
<style>
  body { margin: 0; background: #fff; color: #20241F; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .page { max-width: 1280px; margin: 0 auto; padding: 24px 16px 0; }
  h1 { font-size: 40px; margin: 8px 0 24px; }
</style>
</head>
<body>
<div class="page">
<h1>Autokerner</h1>
%s
</div>
<script>
  // test page: preview.html?font=URL — open the font right away
  (function () {
    var m = /[?&]font=([^&]+)/.exec(location.search);
    if (!m) return;
    var url = decodeURIComponent(m[1]);
    fetch(url).then(function (r) { return r.arrayBuffer(); }).then(function (buf) {
      return window.AutokernerApp.open(url.split('/').pop(), buf);
    });
  })();
</script>
</body>
</html>
"""


def main():
    folder_path = os.path.join(TEST_ROOT, "dist", "web")
    os.makedirs(folder_path, exist_ok=True)
    article_html = article()
    with open(os.path.join(folder_path, "autokerner-article.html"), "w", encoding="utf-8") as f:
        f.write(article_html)
    with open(os.path.join(folder_path, "preview.html"), "w", encoding="utf-8") as f:
        f.write(PREVIEW % article_html)
    print("%s — %d KB" % (os.path.join(folder_path, "autokerner-article.html"), len(article_html.encode("utf-8")) // 1024))


if __name__ == "__main__":
    main()
