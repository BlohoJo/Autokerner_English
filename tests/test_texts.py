"""Window texts: the German dictionary is complete and uses the same numbers as
Russian and English"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from autokerner import fontlab_ui as ui  # noqa: E402
from autokerner.options import PRESET_NOTES, PRESET_TITLES  # noqa: E402

_PLACE = re.compile(r"%[-+ 0#]*\d*(?:\.\d+)?[dsf]")


def placements(text_str):
    return _PLACE.findall(text_str)


class GermanTextTest(unittest.TestCase):
    def test_same_keys(self):
        self.assertEqual(set(ui._TEXT_DE), set(ui._TEXT))
        self.assertEqual(set(ui._PRESET_DE), set(PRESET_TITLES))
        self.assertEqual(set(ui._PRESET_DE), set(PRESET_NOTES))

    def test_same_placeholders(self):
        for pair_key, (ru, en) in ui._TEXT.items():
            de = ui._TEXT_DE[pair_key]
            self.assertEqual(placements(de), placements(en), pair_key)
            self.assertEqual(placements(ru), placements(en), pair_key)
            self.assertEqual(de.count("|"), en.count("|"), pair_key)

    def test_progress_messages(self):
        self.assertEqual([sixteenth.pattern for sixteenth, _ in ui._TR_DE], [sixteenth.pattern for sixteenth, _ in ui._TR_EN])

    def test_switch(self):
        prev_val = ui.LANG
        try:
            ui.LANG = 2
            self.assertEqual(ui.t("apply"), "Anwenden")
            self.assertEqual(ui.preset_title("light"), ui._PRESET_DE["light"][0])
            self.assertTrue(ui.support_url().endswith("?lang=en"))
            self.assertEqual(ui._tr("spacing: master 1 of 2"), "Zurichtung: Master 1 von 2")
            self.assertEqual(ui._n(12000), "12\xa0000")
            ui.LANG = 0
            self.assertEqual(ui.t("apply"), "Apply")
            self.assertFalse(ui.support_url().endswith("?lang=en"))
            ui.LANG = 1
            self.assertEqual(ui.t("apply"), "Apply")
            self.assertEqual(ui._n(12000), "12,000")
        finally:
            ui.LANG = prev_val

    def test_lang_env(self):
        prev_val = os.environ.get("AUTOKERNER_LANG")
        try:
            for codepoint, seq_no in (("de", 2), ("ru", 0), ("en", 1)):
                os.environ["AUTOKERNER_LANG"] = codepoint
                self.assertEqual(ui._lang(), seq_no)
        finally:
            if prev_val is None:
                os.environ.pop("AUTOKERNER_LANG", None)
            else:
                os.environ["AUTOKERNER_LANG"] = prev_val


if __name__ == "__main__":
    unittest.main()
