#FLM: Autokerner test (FontLab 8)
# -*- coding: utf-8 -*-
"""Autokerner - FontLab 8 smoke test for the built script(s).

Run this file from FontLab 8 (Scripts panel or Scripts > Run Script) with a font
open. It loads one or more built `Autokerner.py` files WITHOUT opening their
window, runs the same pipeline the Calculate button runs (read the font ->
calculate spacing, word space and kerning -> build the report -> export
.csv/.fea/.html), and writes everything into a results folder:

    <output folder>/<timestamp>/autokerner-test-log.txt   - the log to send back
    <output folder>/<timestamp>/<script name>/...         - exported report files

When two scripts are given (for example the translated build and the original
Russian build), it also compares their exported files line by line, so you can
see whether the translation changed any number.

Nothing is written into the font unless APPLY_AND_REVERT is set to True.

Settings are the UPPERCASE variables just below; edit them if the defaults do not
suit you. See README.md in this folder for step-by-step instructions.
"""

import ast
import hashlib
import io
import os
import platform
import re
import sys
import time
import traceback

# --- settings ---------------------------------------------------------------

# Built Autokerner scripts to test. Empty list = find them automatically
# (next to this file, then in the FontLab 8 Scripts folder, then ../../dist/).
# Example: SCRIPTS = [r"C:\Users\me\Downloads\Autokerner.py",
#                     r"C:\Users\me\Downloads\Autokerner-original.py"]
SCRIPTS = []

# Where the results go. Empty = <your home folder>/Autokerner-test
OUTPUT_DIR = ""

# Also write the result into the open font and immediately revert it (tests the
# FontLab bridge: Apply, read-back check and Revert). SAVE YOUR FONT FIRST.
APPLY_AND_REVERT = False

# Open the normal Autokerner window of the first script after the tests finish.
OPEN_WINDOW = False

# Force the UI language of the scripts: "" = as in FontLab, or "en", "ru", "de".
LANGUAGE = ""

# --- helpers ----------------------------------------------------------------

CYRILLIC = re.compile(u"[\u0400-\u04FF]")
_log_file = None
_counts = {"pass": 0, "fail": 0, "warn": 0}


def log(text=""):
    line = time.strftime("%H:%M:%S ") + text if text else ""
    try:
        print(line)
    except Exception:
        pass
    if _log_file is not None:
        _log_file.write(line + "\n")
        _log_file.flush()


def ok(text):
    _counts["pass"] += 1
    log("PASS  " + text)


def fail(text):
    _counts["fail"] += 1
    log("FAIL  " + text)


def warn(text):
    _counts["warn"] += 1
    log("WARN  " + text)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def home():
    return os.path.expanduser("~")


def find_scripts():
    """Candidate built scripts, most likely first."""
    found = []
    here = None
    try:
        here = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        pass
    folders = []
    if here:
        folders.append(here)
    if sys.platform.startswith("win"):
        folders.append(os.path.join(os.environ.get("APPDATA", ""), "FontLab", "FontLab 8", "Scripts"))
    else:
        folders.append(os.path.join(home(), "Library", "Application Support", "FontLab", "FontLab 8", "Scripts"))
    if here:
        folders.append(os.path.normpath(os.path.join(here, "..", "..", "dist")))
    for folder in folders:
        if not folder or not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            low = name.lower()
            if low.startswith("autokerner") and low.endswith(".py") and "test" not in low \
                    and not low.startswith("autokerner9"):
                path = os.path.join(folder, name)
                if path not in found:
                    found.append(path)
    return found


def load_modules(path):
    """`_MODULES` of a built script, read with `ast` so that `main()` is not run."""
    with io.open(path, "r", encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "_MODULES":
            return ast.literal_eval(node.value), source
    raise RuntimeError("no _MODULES dictionary in %s - is this a built Autokerner.py?" % path)


ORDER = ["__init__", "unicode_props", "geometry", "model", "zero_model", "zero", "spacing",
         "kerning", "options", "auto", "report", "outcome", "export", "fontlab_bridge", "fontlab_ui"]


def install(modules, label):
    """Install the script's modules as the `autokerner` package (same as the
    script's own `_install`, without calling `main`). Returns the saved
    previous `autokerner*` modules so they can be restored."""
    import types
    saved = {}
    for name in list(sys.modules):
        if name == "autokerner" or name.startswith("autokerner."):
            saved[name] = sys.modules.pop(name)
    names = [n for n in ORDER if n in modules] + [n for n in modules if n not in ORDER]
    for name in names:
        full = "autokerner" if name == "__init__" else "autokerner." + name
        module = types.ModuleType(full)
        module.__file__ = "<%s>" % label
        if name == "__init__":
            module.__path__ = []
        module.__package__ = "autokerner"
        sys.modules[full] = module
        exec(compile(modules[name], "autokerner/" + name + ".py", "exec"), module.__dict__)
        if name != "__init__":
            setattr(sys.modules["autokerner"], name, module)
    return saved


def uninstall(saved):
    for name in list(sys.modules):
        if name == "autokerner" or name.startswith("autokerner."):
            del sys.modules[name]
    sys.modules.update(saved)


def fontlab_version():
    try:
        from PythonQt import QtCore
        app = QtCore.QCoreApplication.instance()
        return "%s %s" % (app.applicationName, app.applicationVersion)
    except Exception:
        pass
    try:
        import fontlab
        return "fontlab module %s" % getattr(fontlab, "__version__", "(version unknown)")
    except Exception as e:
        return "unknown (%s)" % e


# --- the test itself --------------------------------------------------------

def test_texts(ui):
    """UI text tables: every key resolves, report which language slots still
    contain Cyrillic (the original has Russian in slot 0, the translation none)."""
    text = ui._TEXT
    cyr0 = sum(1 for v in text.values() if CYRILLIC.search(v[0]))
    cyr1 = sum(1 for v in text.values() if CYRILLIC.search(v[1]))
    log("      _TEXT: %d keys; keys with Cyrillic in slot 0 (RU/default): %d, slot 1 (EN): %d"
        % (len(text), cyr0, cyr1))
    missing = [k for k in text if k not in ui._TEXT_DE]
    if missing:
        warn("German table lacks %d keys: %s" % (len(missing), ", ".join(missing[:10])))
    else:
        ok("German text table covers all %d keys" % len(text))
    for lang in (0, 1, 2):
        old = ui.LANG
        ui.LANG = lang
        try:
            sample = [ui.t(k) for k in ("title", "calc", "apply", "revert", "progress", "done_calc")]
            bad = [k for k in text if not isinstance(ui.t(k), str)]
            if bad:
                fail("LANG=%d: non-string texts for %s" % (lang, bad[:5]))
            else:
                ok("LANG=%d: all %d UI texts resolve; sample: %s" % (lang, len(text), " | ".join(sample)))
            for key in ("default", "display", "light"):
                ui.preset_title(key)
                ui.preset_note(key)
            # progress messages pass through the translation table
            for msg in ("reading master 1 of 2: glyph 100 of 500", "spacing: master 1 of 2",
                        "kerning: master 1 of 2, glyph 40 of 500", "kerning: classes, precision 10 \u2014 glyph 1 of 500",
                        "kerning: glyph pairs \u2014 glyph 1 of 500", "writing", "checking"):
                shown = ui._tr(msg)
                log("      LANG=%d progress %-50s -> %s" % (lang, msg, shown))
        finally:
            ui.LANG = old


def test_pipeline(label, out_dir, apply_and_revert):
    """Read the open font, calculate, build the report, export files."""
    import autokerner.fontlab_ui as ui
    from autokerner import export
    from autokerner.auto import run
    from autokerner.fontlab_bridge import FontSource, OldKerning
    from autokerner.options import Options
    from autokerner.outcome import write_mode, kern_after, pair_writes, size_estimate, WHOLE
    from autokerner.report import build

    try:
        source = FontSource()
    except Exception as e:
        fail("no font is open in FontLab (%s) - open a font and run again" % e)
        return None
    names = list(source.master_names)
    log("      font: %r, masters: %s, UPM %d, glyphs %d (found via %s)" % (
        source.name, names, source.upm, len(list(source.font.glyphs)), getattr(source, "origin", "?")))

    progress = []

    def say(text):
        progress.append(text)
        if len(progress) <= 3 or len(progress) % 25 == 0:
            log("      progress: " + text)

    o = Options()
    log("      options: " + o.to_json())
    t0 = time.time()
    protected = source.protected(o, names, None)
    fingerprint = source.fingerprint(names)
    masters = source.read(progress=say, masters=names)
    ok("font read: %d masters, %d glyphs, %.1f s" % (len(masters), len(masters[0].glyphs), time.time() - t0))
    t1 = time.time()
    result = run(masters, options=o, fixed=set(protected), progress=say)
    old = [OldKerning(*source.kerning_now(m)) for m in names]
    only = None
    mode = write_mode(o, old, only) if result.kern is not None else None
    writes = None
    if result.kern is not None and mode != WHOLE:
        writes = pair_writes(result.kern, [g.name for g in masters[0].glyphs],
                             dict((g.name, bool(g.codes)) for g in masters[0].glyphs),
                             old, mode, o.kern_limit or None, only)
    ok("calculated in %.1f s; %d progress messages" % (time.time() - t1, len(progress)))

    def after(w):
        if result.kern is None:
            return old[w].value
        return kern_after(result.kern, old[w], w, mode, only, (), writes[0] if writes else None)

    report = build(masters, result, old, after=after)
    log("      report: %d glyphs with new sidebearings of %d; word space %s; kerning before %s; after %s"
        % (report.spacing_glyphs, report.glyphs, report.space, report.kern_before, report.kern_after))
    log("      control pairs (first 8): %s" % report.control[:8])
    info = {
        "spacing": o.spacing, "space": o.space, "mode": mode,
        "protected": dict((reason, list(protected.values()).count(reason)) for reason in set(protected.values())),
        "kept": None, "writes": len(writes[0]) if writes else 0,
        "truncated": writes[1] if writes else (result.kern.truncated if result.kern else 0),
        "size": size_estimate(result.kern, mode, writes[0] if writes else None) if result.kern else 0,
        "kern_feature": result.kern is not None and source.has_kern_feature(),
        "subset": None, "collisions": None, "from_zero": [],
    }
    html = ui.report_html(report, info)
    plain = re.sub("<[^>]+>", " ", html)
    log("      summary HTML: %d characters, LANG=%d, Cyrillic characters in text: %d "
        "(the control-pair table contains Cyrillic sample pairs such as '\u0413\u0430' \u2014 expected)"
        % (len(html), ui.LANG, len(CYRILLIC.findall(plain))))
    ok("summary report built")

    folder = os.path.join(out_dir, label)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    files = export.save(folder, source.name or "font", html, report, result, names,
                        writes[0] if writes else None)
    for path in files:
        log("      wrote %s  (%d bytes, sha256 %s)" % (os.path.basename(path), os.path.getsize(path), sha256(path)[:16]))
    ok("exported %d files to %s" % (len(files), folder))

    # a compact, language-independent digest of the numbers
    digest = []
    for change in report.spacing:
        digest.append("%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s" % (change.name, change.master, change.lsb, change.rsb,
                                                          change.advance, change.new_lsb, change.new_rsb, change.new_advance))
    digest.append("space\t%r" % (report.space,))
    digest.append("kern_before\t%r" % (report.kern_before,))
    digest.append("kern_after\t%r" % (sorted(report.kern_after.items()),))
    digest.append("control\t%r" % (report.control,))
    path = os.path.join(folder, "numbers.tsv")
    with io.open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(digest) + "\n")
    log("      wrote numbers.tsv (%d lines, sha256 %s)" % (len(digest), sha256(path)[:16]))

    if apply_and_revert:
        log("      APPLY_AND_REVERT: writing into the font and reverting")
        if source.fingerprint(names) != fingerprint:
            fail("font changed during the test - Apply skipped")
        else:
            afters = [after(w) for w in range(len(names))]
            written, snapshot = source.apply(result, o, say, masters=names, only=only,
                                             rejected=set(), old=old, writes=writes)
            log("      written: %r" % (written,))
            bad = ui.check(FontSource(source.font), result, masters, names, afters)
            if bad:
                fail("read-back check after Apply found %d differences: %s" % (len(bad), "; ".join(bad[:3])))
            else:
                ok("Apply: read-back check matches the calculation")
            source.restore(snapshot, say)
            bad = ui.check_restored(FontSource(source.font), snapshot, masters, names)
            if bad:
                fail("check after Revert found %d differences: %s" % (len(bad), "; ".join(bad[:3])))
            else:
                ok("Revert: font restored (widths, outlines, kerning)")
            if snapshot.lost_zero_pairs:
                warn("%d class pairs with value 0 cannot be restored by FontLab (known limit)" % snapshot.lost_zero_pairs)
    return folder


def compare_folders(a, b):
    """Line-by-line comparison of exported files of two scripts."""
    names = sorted(set(os.listdir(a)) & set(os.listdir(b)))
    missing = sorted(set(os.listdir(a)) ^ set(os.listdir(b)))
    if missing:
        warn("files present in only one folder: %s" % missing)
    for name in names:
        if name.endswith(".html"):
            continue  # the HTML report is in the UI language - expected to differ
        with io.open(os.path.join(a, name), "r", encoding="utf-8") as f:
            la = f.read().split("\n")
        with io.open(os.path.join(b, name), "r", encoding="utf-8") as f:
            lb = f.read().split("\n")
        if la == lb:
            ok("identical: %s (%d lines)" % (name, len(la)))
        else:
            diffs = [(i + 1, x, y) for i, (x, y) in enumerate(zip(la, lb)) if x != y]
            fail("DIFFERENT: %s - %d differing lines (and %d/%d total); first: line %s: %r vs %r"
                 % (name, len(diffs), len(la), len(lb), diffs[0][0] if diffs else "-",
                    diffs[0][1][:80] if diffs else "", diffs[0][2][:80] if diffs else ""))


def main():
    global _log_file
    out_root = OUTPUT_DIR or os.path.join(home(), "Autokerner-test")
    out_dir = os.path.join(out_root, time.strftime("%Y-%m-%d_%H-%M-%S"))
    os.makedirs(out_dir)
    _log_file = io.open(os.path.join(out_dir, "autokerner-test-log.txt"), "w", encoding="utf-8")
    log("Autokerner FontLab 8 test")
    log("results folder: " + out_dir)
    log("platform: %s; python %s" % (platform.platform(), sys.version.replace("\n", " ")))
    log("FontLab: " + fontlab_version())
    if LANGUAGE:
        os.environ["AUTOKERNER_LANG"] = LANGUAGE
        log("AUTOKERNER_LANG forced to %r" % LANGUAGE)

    scripts = [os.path.abspath(p) for p in SCRIPTS] or find_scripts()
    if not scripts:
        fail("no built Autokerner.py found - put it next to this file or fill in SCRIPTS")
    folders = []
    first_modules = None
    for path in scripts:
        log("")
        log("=== script: " + path)
        if not os.path.isfile(path):
            fail("file not found")
            continue
        try:
            modules, source = load_modules(path)
        except Exception as e:
            fail("cannot load: %s" % e)
            continue
        # "\u041f\u0440\u0438\u043c\u0435\u043d\u0438\u0442\u044c" is "Apply" in Russian; escaped so the check
        # survives FontLab reading this file in a non-UTF-8 encoding
        russian_ui = u"\u041f\u0440\u0438\u043c\u0435\u043d\u0438\u0442\u044c" in modules.get("fontlab_ui", "")
        label = os.path.splitext(os.path.basename(path))[0] + ("-RU" if russian_ui else "-EN")
        log("      sha256 %s, %d bytes, %d modules, UI texts: %s"
            % (sha256(path), len(source.encode("utf-8")), len(modules), "Russian (original)" if russian_ui else "English (translated)"))
        header = source.split("\n", 3)
        log("      header: %s" % " / ".join(h.strip() for h in header[:3]))
        saved = None
        try:
            saved = install(modules, label)
            import autokerner
            import autokerner.fontlab_ui as ui
            log("      version %s, LANG=%d" % (getattr(autokerner, "__version__", "?"), ui.LANG))
            if first_modules is None:
                first_modules = modules
            test_texts(ui)
            folder = test_pipeline(label, out_dir, APPLY_AND_REVERT)
            if folder:
                folders.append(folder)
        except Exception:
            fail("exception:\n" + traceback.format_exc())
        finally:
            if saved is not None:
                uninstall(saved)
    if len(folders) >= 2:
        log("")
        log("=== comparing exported files: %s vs %s" % tuple(os.path.basename(f) for f in folders[:2]))
        compare_folders(folders[0], folders[1])
    log("")
    log("=== done: %d passed, %d failed, %d warnings" % (_counts["pass"], _counts["fail"], _counts["warn"]))
    log("send back the whole folder: " + out_dir)
    _log_file.close()
    _log_file = None
    try:
        from PythonQt import QtGui
        QtGui.QMessageBox.information(
            None, "Autokerner test",
            "Done: %d passed, %d failed, %d warnings.\n\nResults folder:\n%s"
            % (_counts["pass"], _counts["fail"], _counts["warn"], out_dir))
    except Exception:
        pass
    if OPEN_WINDOW and first_modules is not None:
        install(first_modules, "window")
        import autokerner.fontlab_ui as ui
        ui.main()


main()
