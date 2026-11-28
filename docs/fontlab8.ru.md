**[FontLab 8](fontlab8.ru.md) · [FontLab 9](fontlab9.ru.md)**

# Autokerner 1.0.1 · FontLab 8

[Download ZIP](https://github.com/pavljenko/Autokerner/releases/download/v1.0.1/autokerner-v1.0.1.zip) · [Changes](../CHANGELOG.md) · [Main manual](fontlab8.md)

Fixed skipping independently changed sidebearings of composite letters, e.g. i/j. Components are preserved; interface, calculation and protection areas unchanged. Kerning settings unchanged. [Validation and limits](validation/README.md). [Hybrid for FontLab 9](fontlab9.ru.md) adds engine choice, proposal comparison and export preserving text kern.

Spacing and kerning for FontLab 8 — all masters in one run.

[Main manual](fontlab8.md)

![Autokerner](images/00-cover.png)

Autokerner is a free open-source script for FontLab 8. It
adjusts glyph sidebearings, word space and kerning (classes and exception pairs)
for the entire font at once on all masters, with classes shared across all masters, as
required for a variable font. Until you see the result and press **Apply**,
the font is not changed; the last edit can be reverted.

## What it does

![Spacing, space and kerning — by outline](images/01-what-it-does.png)

- **Spacing.** For each glyph the white area at the left and right edge
  is measured in the height band of its group (lowercase, capitals, small caps) and compared to
  the median of the same font. White at the very edge weighs fully, deeper —
  less and less, white sheltered by a crossbar or overhang weighs almost nothing, and
  white between the end of a short serif and the stem weighs three quarters —
  roughly as the eye sees it. Italic is measured along the slant angle. If
  lowercase starts with an entry — a hook or arc at top left, and there's no
  serif at bottom, as in italic and script, — white beyond the entry and beyond
  the exit at bottom right also weighs three quarters and is measured from the letter body, not
  from the entry tip. The font keeps its density: only
  glyphs that deviate from their family are adjusted. Looseness makes the entire font denser or
  looser: all glyphs in the group shift equally, punctuation and space
  follow them. Proportional figures are set by the lowercase or
  capital norm — depending on their height; tabular are not touched. Accented letters follow the
  base, composite glyphs follow the base component, punctuation is set against
  the stem of an upright letter. Space, much wider than the rule, is narrowed to the tolerance edge
  or, if chosen, to the norm itself.
- **Font without spacing.** If sidebearings are zero or identical
  for all letters (as left by an editor or generator), there's nothing to
  preserve — the font is spaced from scratch. If you spaced by eye a few sample letters
  (e.g. n and o or H and O), the rest align to them. Otherwise density
  is guessed from letter shapes: by H counter, by four reference letters and by
  all letters with weight and set width. It can also be set by number
  (Fine-tuning → "From scratch: H sidebearing"). With multiple masters the samples define
  the master where they are spaced (number — average weight), and the rest follow
  it with the same correction: light styles remain looser, bold —
  denser. Punctuation and symbols
  (+ = < > © ° ½ and others) are set by norms taken from well-spaced
  fonts; box drawing, fraction slash and separate accents are not touched.
- **Kerning.** For each pair the "pocket" is measured — how much the nearest gap
  between outlines (with shadow of overhangs) is wider than the gap between their bounding boxes. A share
  of the pocket is closed; the share is specific to letters and to low, high and middle marks.
  Pockets no deeper than usual for the font (median of sample pairs like HO, no) are not
  kerned. In a pair of two lowercase any part of either letter higher than its neighbor — f tail
  above o — does not form a pocket. In the line body — from baseline to
  x-height or cap height — outlines do not come closer than 2.5% em;
  ascenders/descenders and swashes may overlap, as designers themselves do. Figures through `, . :` do not
  collide (7,4 · 3.5 · 12:30), proportional figures are kerned
  among themselves, and marks at different heights — quote and comma — do not tuck under
  each other. An ascender/descender hook that went far under its neighbor, as with j, does not form
  a pocket: nj and Pj remain as the j sidebearing already makes them. A glyph is not squeezed by neighbor ink from above and below in the line body,
  like a hyphen pushed into a k or x fork: such a pair is kerned only to
  this boundary. Combining marks,
  separate accents and underscores are not kerned: they do not stand
  next to letters in text. No pair is expanded by more than 15% em. Pairs
  are compressed into classes with values by master; pairs that deviate from the class are
  written by name.
- **Was / will be.** First calculation: result in numbers, live line "now /
  will be", all edits in tables, where excess is unchecked. After
  **Apply** the result is read back from the font and checked against the calculation.
  **Revert** undoes the edit.

The spacing and kerning rules are ported to Python from another program by the author;
without adjustments the window numbers match it to the unit on test fonts,
including a variable font with nine masters.

## Results

Before and after on real fonts: text, slab display, text
serif and display art deco. Red marks what was wrong before running.
Slides made with version 0.3, at the font's own density (as by default).

![Text font before and after](images/08-drafting-forum.png)

![Slab display before and after](images/09-drafting-kelly-slab.png)

![Text serif before and after](images/10-drafting-ledger.png)

![Display art deco before and after](images/11-drafting-poiret-one.png)

Each pair against tolerance and all frequent pairs of the font at once:

![Each pair against tolerance](images/12-tolerance-forum.png)

![All frequent pairs at once](images/13-swarm-forum.png)

Author's fonts: pangram before and after, poster and display font —
kerning by hand next to kerning by script from scratch:

![Pangram before and after](images/14-tsvik.png)

![Poster before and after](images/15-razluka-poster.png)

![Kerning by hand and by script](images/16-razluka-hand-and-script.png)

![No kerning, by hand, by script](images/17-razluka-motion.gif)

Captions on slides are in English.

## Web version

The same calculation runs in the browser, on the author's site:
[pavljenko.ru/blogs/tools/autokerner](https://pavljenko.ru/blogs/tools/autokerner).
Drag a static TTF, OTF, WOFF or WOFF2 file, choose settings and
download the font with new spacing and kerning. Everything is calculated on your
computer (Python in WebAssembly via Pyodide), the font is not
uploaded anywhere. The web version writes glyph sidebearings, space and a new
`kern` lookup to the file, moves accent anchors with the glyphs, reads the new file back and
checks against the calculation; other tables remain as they were. Variable
fonts and fonts with multiple masters need the script for FontLab.

![Web version](images/18-web-version.png)

## Requirements

FontLab 8. The script was made and tested in FontLab 8.4.3 on macOS; on Windows it
should work, but has not been tested yet. Additional Python packages are not needed.

## Installation

1. Download [`dist/Autokerner.py`](../dist/Autokerner.py) (button **Download raw file**)
   or the archive from the [latest release](https://github.com/pavljenko/Autokerner/releases/tag/v1.0.1) or from
   [pavljenko.ru](https://pavljenko.ru/product/autokerner).
2. Place the file in the FontLab 8 scripts folder:
   - macOS: `~/Library/Application Support/FontLab/FontLab 8/Scripts`
   - Windows: `%APPDATA%\FontLab\FontLab 8\Scripts`
3. **Scripts → Refresh Scripts** — **Autokerner** will appear in the Scripts menu.

![Installation and use in five steps](images/03-how-to-use.png)

## Usage

![Autokerner window](images/02-window.png)

1. Open a font and choose **Scripts → Autokerner**. The window speaks
   Russian or German if the system language is Russian or German, and
   English for any other.
   It floats next to the font like FontLab panels: you can select glyphs in
   the font window and recalculate. Two formats — wide window and narrow panel at
   full height: toggle with the button in the top right corner, or drag the
   window by its header to the edge of the font window, FontLab panel columns, or screen — it will
   snap as a panel. Format and position are remembered.
2. On the left, top to bottom:
   - **What to do** — spacing, space, kerning. Kerning can be **replaced
     entirely** or **added to yours** (your pairs and classes remain,
     missing pairs are added — as glyph pairs).
   - **Which glyphs** — all or only selected in the font window. Glyphs with
     FontLab metrics formulas (`=H`) can keep their sidebearings. Glyphs with a color
     flag (Glyph → Flag) can be left untouched: their sidebearings and kerning
     remain as they were, along with the kerning of accented glyphs based on them.
     No-break space can follow space.
   - **Masters** (for multi-master fonts) — which to calculate and write.
   - **Rule** — preset ("Text", "Display", "Light kerning") and collapsed
     settings behind it: looseness, sensitivity, space and how much to tighten
     overly wide space (to the tolerance edge or to the norm itself — tighter,
     good for condensed and display fonts); kerning strength,
     threshold, clearance, figures with `, . :`, class precision, glyph pair limit,
     rounding, strongest and most spaced pair.
3. **"Calculate"**. On the right: **"Result"** (what will change — in numbers — and what to
   check), **"String"** (your text now and after; glyphs with new sidebearings in
   blue; `/name` inserts a glyph by name) and **"Edits"** (all edited glyphs and
   largest kerning changes; search by character or name shows all
   pairs of a glyph).
4. **"Apply"**. The line at the bottom will say what was written and the check result.
   **"Revert"** undoes the last write while the window is open.
   Saving the font before applying is still the most reliable revert.
5. **"Save report…"** — result (HTML), sidebearing edits (CSV) and kerning of each
   master in feature syntax (`.fea`).

Settings are remembered between runs. **"Stop"** interrupts a long calculation; the font
is not changed.

![What to choose: presets, glyphs, space, fine-tuning](images/04-what-to-choose.png)

![Preview: your text now and after](images/05-preview.png)

![Edits: every change, and any can be reverted](images/06-edits.png)

![Window or panel, "Apply" and "Revert"](images/07-panel-apply-revert.png)

## When it's useful and when it's not

Autokerner is most useful where spacing or kerning is uneven: early versions of
fonts, fonts with incomplete or missing kerning, a script added to finished
Latin (a common case—Cyrillic without kerning), or a quick first pass before
manual work.

- For fonts where spacing is already carefully set, the rule still moves some
  glyphs: for ten well-spaced fonts—about a third of Latin and Cyrillic glyphs,
  on average by 2.5% of the em (both sides together). For such fonts, calculate
  only selected glyphs or add kerning to your own.
- By default the font keeps its density. Negative looseness and the "Display"
  preset make it tighter.
- A font without spacing is spaced from scratch. Shape-based density for text
  fonts is close to the designer's, but a display font may be intended tighter
  or looser than the shape suggests: space n and o by eye—the rest will follow
  them.
- Connecting script fonts are not suitable: changing sidebearings breaks
  connections.
- Only horizontal metrics are changed. Outlines are not redrawn: a glyph shifts
  as a whole when the left sidebearing changes, together with anchors and
  components.

## Limitations

- FontLab's **Kerning**, **Classes** and **Features** panels do not update
  themselves after a script writes—close and reopen them (**Window → Panels**).
- A font opened from OTF or TTF stores old kerning as text in the `kern`
  feature, and FontLab exports that text instead of kerning. Autokerner removes
  the `kern` feature when it writes kerning, and FontLab builds it from kerning
  on export. Manual code in this feature is removed too; "Revert" restores it.
- Kerning classes in FontLab 8 are separate for each master. Autokerner writes
  the same classes to all selected masters; if only some masters of a variable
  font are calculated, their classes will diverge from the rest. Calculate all
  masters of a variable font at once.
- "Add to yours" writes glyph pairs, not classes: for a font with its own
  kerning this can be thousands of pairs (on one test font—7,923 added to the
  previous 1,539).
- Pairs are measured one by one, so a pair can collide with a third glyph.
  Digits with `, . :` are protected by default; other combinations should be
  checked in the "String" tab.
- Very sharp display shapes get less kerning than a designer would give them by
  eye: the pocket is measured between extreme points.
- The script panel cannot be docked into FontLab's own panel columns: there is
  no API for this, and a panel inserted there crashes FontLab when dragged
  (FontLab 8.4.3). So the panel snaps next to FontLab windows.
- A variable OTF opened with **Keep fractional** gives masters with fractional
  coordinates, and kerning from them comes out noticeably different (on a test
  font—11,792 exception pairs instead of 3,948). Open such fonts with **Round**.
- Speed: pure Python, no numpy in FontLab. A 500-glyph font—a few seconds per
  master, a 2000-glyph font—about a minute per master.

### Why the glyph pair limit

All pairs are always calculated (n × n on each master). The limit only decides
how many exception pairs that don't fit into their class to write. For fonts up to
a few hundred glyphs it changes nothing: on test fonts of 182 and 312
glyphs the result with and without a limit is the same. For large fonts it does: a font of 1820
glyphs with a limit of 12,000 gets 16,138 pairs (GPOS ≈ 68 KB), without a limit —
178,525 (≈ 602 KB); for 2762 glyphs — 59,538 (≈ 147 KB) versus 499,702
(≈ 1.5 MB). The difference is mostly rare pairs of accented glyphs and glyphs without
a codepoint. If file size doesn't matter, choose "no limit".

## Support and bugs

- Report bugs in [Issues](https://github.com/pavljenko/Autokerner/issues) or by email to pavljenko@ya.ru
  (the **"Report a bug"** button in the window copies the address). Specify the font, what you
  clicked and what you saw; a screenshot of the window helps a lot.
- Autokerner is free and will remain so. Supporting the author is optional
  (**"Support the author ♥"** in the window or at [pavljenko.ru](https://pavljenko.ru));
  nothing is unlocked for it.
- Updates are released when possible and are not guaranteed.

## Development

- `autokerner/` — calculation in pure Python (`auto.run` over `model.Master`;
  `options.Options` — settings and window edits, `Options.classic()` — the original
  rule), bridge to FontLab (`fontlab_bridge.py`) and window (`fontlab_ui.py`).
- `python3 tools/build_fontlab_script.py` builds `dist/Autokerner.py` — a single
  file with all modules inside. It is stored in the repository and downloaded:
  after editing the package it needs to be rebuilt.
- `python3 tools/build_web.py` builds the web version:
  `dist/web/autokerner-article.html` is inserted into the article on the site as is,
  `dist/web/preview.html` — the same on a separate page
  (`preview.html?font=url` opens a font immediately). Sources: `web/`
  (page and calculation worker), `autokerner/web.py` (what the page calls),
  `autokerner/fontfile.py` (reading and writing font files).
- `python3 -m unittest discover tests` — tests (fontTools needed outside FontLab).
  `tools/verify_export.py` checks a font exported from FontLab after
  "Apply" against the calculation.

## License

MIT, see [LICENSE](../LICENSE). Copyright © 2026 Sasha Pavljenko.
The license applies to the script; fonts processed by it belong to their
authors.
