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


if __name__ == "__main__":
    unittest.main()
