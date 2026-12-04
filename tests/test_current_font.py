"""Which fgFont the FontLab bridge picks: workspace's active package first,
`CurrentFont()` as the fallback (FontLab 8.4.3 handed a stale one-glyph font)."""

import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


class _Package:
    def __init__(self, font):
        self.fgPackage = font


def _fake_fontlab(workspace_font, current_font, workspace_raises=False):
    module = types.ModuleType("fontlab")

    class _Workspace:
        currentPackage = None if workspace_font is None else _Package(workspace_font)

        @staticmethod
        def instance():
            if workspace_raises:
                raise AttributeError("no workspace")
            return _Workspace

    module.flWorkspace = _Workspace
    module.CurrentFont = lambda: current_font
    return module


class CurrentFontTest(unittest.TestCase):
    def _run(self, **kw):
        saved = {k: sys.modules.get(k) for k in ("fontlab", "fontgate")}
        sys.modules["fontlab"] = _fake_fontlab(**kw)
        sys.modules["fontgate"] = types.ModuleType("fontgate")
        try:
            from autokerner.fontlab_bridge import current_font
            return current_font()
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def test_workspace_font_wins(self):
        real, stale = object(), object()
        self.assertEqual(self._run(workspace_font=real, current_font=stale), (real, "workspace"))

    def test_fallback_when_workspace_has_no_package(self):
        stale = object()
        self.assertEqual(self._run(workspace_font=None, current_font=stale), (stale, "CurrentFont"))

    def test_fallback_when_workspace_api_missing(self):
        stale = object()
        self.assertEqual(self._run(workspace_font=None, current_font=stale, workspace_raises=True),
                         (stale, "CurrentFont"))

    def test_nothing_open(self):
        self.assertEqual(self._run(workspace_font=None, current_font=None), (None, "CurrentFont"))


if __name__ == "__main__":
    unittest.main()
