# Autokerner

## [FontLab 8](docs/fontlab8.ru.md) | [FontLab 9](docs/fontlab9.ru.md)

Free spacing and kerning suggestions. The script calculates, the designer reviews
and chooses what to apply.

| [FontLab 8 — Classic 1.0.1](docs/fontlab8.ru.md) | [FontLab 9 — Hybrid 0.1.0 beta](docs/fontlab9.ru.md) |
|---|---|
| Own spacing and kerning engines. | Independent choice of Autokerner or FontLab 9 engines for spacing and kerning. |
| Previous full interface, Fine-tuning, RU/EN/DE, selected glyphs and masters, classes, reports and revert. | Same interface plus comparison of suggestions, path-preserving text `kern`, MM/VF export and original `avar` in VFJ. |
| Fixed independently changed sidebearings of composite glyphs. | Same fix. Public beta, not a promise of compatibility with all fonts. |
| **[Download for FontLab 8](https://github.com/pavljenko/Autokerner/releases/download/v1.0.1/autokerner-v1.0.1.zip)** | **[Download for FontLab 9](https://github.com/pavljenko/Autokerner/releases/download/fl9-v0.1.0-beta.1/autokerner-fontlab9-v0.1.0-beta.1.zip)** |

[Main README](README.md) · [Changes](CHANGELOG.md) · [Checks and limitations](docs/validation/README.md)

![Autokerner](docs/images/00-cover.png)

New FontLab 9 tools allow combining approaches: for example, Autokerner's own
spacing and built-in kerning. Suggestions can be compared before
applying. We do not promise universal improvement of any finished font:
the final decision remains with the designer. Tails and overhangs under standard
kerning policy may overlap.

[Approved FontLab 9 slides](docs/slides/fontlab9.html) · [PNG](docs/images/fontlab9).
Three examples use original sidebearings without damage, one — controlled
changes. These are selected cases, not an engine ranking.

![FontLab 9 additions](docs/images/fontlab9/01.png)

## In browser

[Web version](https://pavljenko.ru/blogs/tools/autokerner) ·
[Build 1.0.1](https://github.com/pavljenko/Autokerner/releases/download/v1.0.1/autokerner-web-v1.0.1.zip).
Archive contains a fix; GitHub update by itself does not change the separate
site. Static TTF/OTF/WOFF/WOFF2 are processed on the user's computer.

## Author and support

Sasha Pavljenko · [pavljenko.ru](https://pavljenko.ru) ·
[Voluntary support](https://pavljenko.ru/product/autokerner) ·
[Report a bug](https://github.com/pavljenko/Autokerner/issues) · pavljenko@ya.ru.
[MIT](LICENSE). Font rights remain with their authors.

Developed with Claude and OpenAI Codex.

FontLab 8.4.3/macOS checks are historical. Calculation 1.0.1 verified against source
1.0.0 on six real fonts; fix also checked in FontLab 9.
Fresh run in FontLab 8 unavailable. Windows not tested.
