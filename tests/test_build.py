"""Build for FontLab: a single file with all package modules as is"""

import ast
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from tools.build_fontlab_script import MODULES_LIST, PACKAGE, build  # noqa: E402


def loaded_modules(file_path):
    ast_tree = ast.parse(open(file_path, encoding="utf-8").read())
    for ast_node in ast_tree.body:
        if isinstance(ast_node, ast.Assign) and getattr(ast_node.targets[0], "id", "") == "_MODULES":
            return ast.literal_eval(ast_node.value)
    return None


class BuildTest(unittest.TestCase):
    def test_modules_embedded_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as folder_path:
            mst = loaded_modules(build(os.path.join(folder_path, "Autokerner.py")))
            self.assertEqual(list(mst), MODULES_LIST)
            for gname, text_str in mst.items():
                self.assertEqual(text_str, open(os.path.join(PACKAGE, gname + ".py"), encoding="utf-8").read())
                compile(text_str, gname, "exec")

    def test_built_file_is_ascii_and_survives_ansi_reading(self):
        """FontLab reads a script with the Windows ANSI code page (cp1252 on an English
        system) and ignores the coding line. The built file must therefore be pure
        ASCII, and reading it as cp1252 must give the same text as reading it as UTF-8."""
        with tempfile.TemporaryDirectory() as folder_path:
            file_path = build(os.path.join(folder_path, "Autokerner.py"))
            raw = open(file_path, "rb").read()
            self.assertTrue(all(byte < 128 for byte in raw), "built script contains non-ASCII bytes")
            as_ansi = raw.decode("cp1252")
            self.assertEqual(as_ansi, raw.decode("utf-8"))
            compile(as_ansi, "<string>", "exec")
            for gname, text_str in loaded_modules(file_path).items():
                self.assertEqual(text_str, open(os.path.join(PACKAGE, gname + ".py"), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
