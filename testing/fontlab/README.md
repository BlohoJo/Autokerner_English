# FontLab 8 test for the built Autokerner script

The FontLab scripts cannot run outside FontLab, so this folder holds a small
test you run yourself in FontLab 8 (Windows or macOS). It checks the translated
`Autokerner.py` end to end and, if you also give it the original Russian build,
proves that both produce the same numbers on your font.

Nothing here is included in the release archives (`tools/package_release.py`
lists the shipped files explicitly).

## What the test does

`fl8_autokerner_test.py`

1. Loads each built `Autokerner.py` the same way FontLab would, but **without
   opening its window**.
2. Checks the UI text tables (all keys resolve in RU/EN/DE slots, progress
   message translation works).
3. Runs the Calculate pipeline on the font that is open in FontLab: read the
   font → spacing, word space and kerning → summary report → export of
   `… — spacing.csv`, `… — kern.fea` and `… — report.html`, plus a compact
   `numbers.tsv`.
4. If two scripts were given, compares their exported files line by line
   (`.csv`, `.fea`, `numbers.tsv`; the `.html` summary is in the UI language and
   is skipped).
5. Writes everything to `<home>\Autokerner-test\<date_time>\` — on Windows
   usually `C:\Users\<you>\Autokerner-test\…` — including
   `autokerner-test-log.txt`, and shows a message box with the result.

By default the font is **not modified**. Set `APPLY_AND_REVERT = True` at the
top of the script to also test Apply → read-back check → Revert through the
FontLab bridge (save your font first).

## How to run (Windows 10, FontLab 8)

1. Download the repository ZIP and unpack it, or download just these files:
   `testing/fontlab/fl8_autokerner_test.py` and `dist/Autokerner.py`.
2. Put `Autokerner.py` (the translated build from `dist/`) in the same folder
   as `fl8_autokerner_test.py`.
   Optional, for the original-vs-translated comparison: download the original
   release `autokerner-v1.0.1.zip` from
   <https://github.com/pavljenko/Autokerner/releases/tag/v1.0.1>, take its
   `Autokerner.py`, rename it to `Autokerner-original.py` and put it in the same
   folder. (Any file named `Autokerner*.py` in that folder is picked up
   automatically; `Autokerner9*.py` and files with `test` in the name are
   ignored.)
3. Open a font in FontLab 8 (a static or multi-master font; any test font is
   fine). Save it first.
4. FontLab 8: **Scripts → Run Script…** (or open the Scripts panel, **Window →
   Panels → Scripts**, and use its *Open* button) and choose
   `fl8_autokerner_test.py`. The log also appears in the Output panel
   (**Window → Panels → Output**).
5. Wait for the message box ("Done: N passed, 0 failed…"). A 500-glyph font
   takes a few seconds per script; large fonts a few minutes.
6. Send back the whole results folder shown in the message box, e.g.
   `C:\Users\<you>\Autokerner-test\2026-11-28_12-00-00\` (zip it). The
   important file is `autokerner-test-log.txt`.

If the script cannot find a built `Autokerner.py`, fill in the `SCRIPTS` list at
the top of `fl8_autokerner_test.py` with full paths, e.g.

```python
SCRIPTS = [r"C:\Users\me\Downloads\Autokerner.py",
           r"C:\Users\me\Downloads\Autokerner-original.py"]
```

Other switches at the top of the script: `OUTPUT_DIR` (results folder),
`LANGUAGE` (`"en"`, `"ru"` or `"de"` to force the UI language),
`OPEN_WINDOW` (open the normal Autokerner window after the tests, to check the
translated interface by eye).

## What a good result looks like

- `=== done: N passed, 0 failed` in the log and in the message box.
- With two scripts: `PASS identical: … — kern.fea`, `PASS identical: … —
  spacing.csv`, `PASS identical: numbers.tsv`.
- The translated script reports `UI texts: English (translated)` and
  `_TEXT: … keys with Cyrillic in slot 0 (RU/default): 0`; the original reports
  `Russian (original)` and a non-zero count.

A `FAIL DIFFERENT:` line means the two builds disagree on some number — please
send the folder back so the difference can be investigated.

## Manual check of the window (optional)

Run `dist/Autokerner.py` itself from FontLab (**Scripts → Run Script…**) and
check that every tab, button, tooltip and status message is in English (or
German if your system language is German), then press **Calculate**, review the
**Summary**, **Preview** and **Edits** tabs, press **Apply**, then **Revert**.

## If `dist/Autokerner.py` fails with `SyntaxError: invalid character` at start-up

FontLab reads a script file with the Windows ANSI code page (cp1252 on an
English system) and ignores the `# -*- coding: utf-8 -*-` line. A script that
contains raw UTF-8 text then turns into mojibake, and the first non-ASCII
identifier (for example the Greek `τ` in `kerning.py`) stops it from compiling.

Since this repository's build, `dist/Autokerner.py` and `dist/Autokerner9.py`
are pure ASCII (every non-ASCII character is a `\uXXXX` escape inside the
embedded sources), so they no longer depend on how FontLab decodes the file.
The test script `fl8_autokerner_test.py` loads the modules as UTF-8 itself,
which is why it passes even when FontLab's own loader does not.

`fl8_encoding_check.py` prints how FontLab's Python decodes files on your
machine (ANSI code page, UTF-8 mode, environment variables). Note that an
ANSI code page of 65001 means the Windows option "Beta: Use Unicode UTF-8 for
worldwide language support" is on; with it on, even scripts with raw UTF-8
work, which is one way a script can "work before and fail now".

## If the window says `masters: 1 · glyphs: 1` for a font with many glyphs

`fl.CurrentFont()` can lag behind the font window in FontLab 8.4.3: right
after a font is opened it handed the script a font with no name and one glyph,
and only after Font Info was opened and closed did it return the real font
(seen 2026-12-03, 233-glyph font). Autokerner now asks the workspace for its
active package first (`flWorkspace.instance().currentPackage.fgPackage`) and
uses `CurrentFont()` only as a fallback; the test log shows which one was used
(`found via workspace` / `found via CurrentFont`).

`fl8_current_font_check.py` prints what every API returns (name, glyph count,
package id). Run it once right after opening the font and once after the Font
Info trick to see which API is out of date.
