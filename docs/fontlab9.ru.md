**[FontLab 8](fontlab8.ru.md) | FontLab 9** · [Full manual](fontlab9.md)

# Autokerner 9 Hybrid · 0.1.0 beta

[Download ZIP](https://github.com/pavljenko/Autokerner/releases/download/fl9-v0.1.0-beta.1/autokerner-fontlab9-v0.1.0-beta.1.zip)
· [Validation](validation/README.md)

The full interface of the stable version is preserved. Added independent choice
of spacing and kerning engines, proposal comparison, path-preserving for
custom text `kern`, TT-masters/VF export and transfer of original
supported `avar` through regular VFJ save.

For the combination shown on the slide, select **Spacing: Autokerner**,
**Kerning: FL Neural**. The script does not choose the "best" option automatically:
after Calculate / Compare proposals the designer reviews and applies edits.
The new FontLab 9 engines are useful, and the hybrid allows combining approaches.

Installation: place `Autokerner9.py` in the FontLab 9 Scripts folder and update
the Scripts menu. For VF export import the included profile
`resources/Autokerner9-compatible-TT.fl_profile`. FontLab 8 version settings
are not overwritten. RU/EN/DE languages and Fine-tuning are preserved.

Custom text kern requires **Add to it**. In multi-master case Apply
applies spacing and prepares export plan; original kern remains. Buttons
Export VF / Export TT masters create files. Revert cancels spacing and plan,
but does not delete already exported files.

Classic preview does not reproduce effective shaping of text kern,
including simple pairs. Unsupported syntax is blocked. Accurate preservation of
avar verified on single-axis Nunito, avar v1; universal support for axes
and profiles is not claimed. Tested on macOS FontLab 9.0.9806; Windows not tested.

[Slides and methodology](fontlab9.md#spacing-examples): three original inputs without
corruption and one controlled. Yanone excluded from selection. Local examples
do not prove general superiority. The script does not replace designer's work.

[Author and support](https://pavljenko.ru/product/autokerner) ·
[issues](https://github.com/pavljenko/Autokerner/issues). MIT.
