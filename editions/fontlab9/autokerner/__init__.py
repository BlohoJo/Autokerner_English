"""Autokerner: calculates glyph sidebearings, word space and kerning
(classes and pairs) for all masters of a font.

Calculation is in pure Python, without FontLab: `model` describes the font,
`auto.run` calculates. The wrapper for FontLab 8 is `fontlab_bridge`.
"""

__version__ = "0.1.0-beta.1"
__copyright__ = "Copyright © 2026 Sasha Pavljenko"
__license__ = "MIT"

# Author: email for bug reports, website, voluntary support page
# (script page on the website: Support and Download buttons)
EMAIL = "pavljenko@ya.ru"
SITE_URL = "https://pavljenko.ru"
SUPPORT_URL = "https://pavljenko.ru/product/autokerner"
