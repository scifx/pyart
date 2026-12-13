"""
test_wrappers.py - wrapping real Python libraries with `foreign`.

numpy and tkinter are optional here (numpy lives in a throw-away venv for the
capability run, tkinter needs a graphical host).  A tiny stand-in module is
used for tk so the *word list itself* is still exercised.  `statistics` is
pure stdlib and always runs.

Run with::

    python3 tests/test_wrappers.py
"""
from __future__ import annotations

import importlib.util
import io
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from arturo import Interpreter  # noqa: E402

WRAPPERS = os.path.join(ROOT, "examples", "wrappers")


def run(source: str, **kwargs) -> tuple:
    out = io.StringIO()
    interp = Interpreter(out=out, **kwargs)
    interp.exec(source)
    return out.getvalue(), interp


def test_statistics_wrapper_is_plain_stdlib():
    out, interp = run(
        f'import "{WRAPPERS}/statistics.art"!\n'
        'xs: [2 4 4 4 5 5 7 9]\n'
        'print 平均 xs\nprint 中位数 xs\nprint 标准差 xs\nprint 众数 xs')
    assert out == "5.0\n4.5\n2.0\n4\n", out
    for word in ("平均", "中位数", "标准差", "众数"):
        fn = interp.library.lookup(word) or interp.get(word)
        assert fn is not None and (fn.doc or {}).get("example"), word


def test_numpy_wrapper_when_available():
    if importlib.util.find_spec("numpy") is None:
        print("  (numpy not installed here - run with the venv to exercise it)")
        return
    out, interp = run(
        f'import "{WRAPPERS}/numpy.art"!\n'
        'a: 数组 [1 2 3 4]\n'
        'print 均值 a\nprint 求和 a\n'
        '点积 a a | 转整数 | print\n'
        '改形 a [2 2] | 转文本 | print',
        python_libs=["numpy"])
    assert out.startswith("2.5\n10.0\n30\n"), out
    assert "[[1 2]" in out, out


def test_numpy_one_declaration_form_when_available():
    """The `.only:`/`.as:` form needs no Arturo-side signature at all."""
    if importlib.util.find_spec("numpy") is None:
        print("  (one-declaration numpy check skipped - numpy missing)")
        return
    out, interp = run(
        f'import "{WRAPPERS}/numpy-words.art"!\n'
        'a: 数组 [1 2 3 4]\n'
        'print 均值 a\nprint 求和 a\n'
        'd: 点积 a a\nprint 转整数 d\n'
        'xs: 等差.kwargs:#[num: 5] 0.0 1.0\n'
        'print 转文本 xs',
        python_libs=["numpy"])
    assert out.startswith("2.5\n10\n30\n"), out
    assert "[0.   0.25 0.5  0.75 1.  ]" in out, out
    for word in ("数组", "均值", "等差", "改形"):
        fn = interp.library.lookup(word)
        assert fn is not None and fn.doc["example"], word
        assert "import.only:" in fn.doc["example"][0], word


def test_arturo_python_libs_environment_variable():
    if importlib.util.find_spec("numpy") is None:
        print("  (ARTURO_PYTHON_LIBS check skipped - numpy missing)")
        return
    previous = os.environ.get("ARTURO_PYTHON_LIBS")
    os.environ["ARTURO_PYTHON_LIBS"] = "numpy"
    try:
        out, _ = run(f'import "{WRAPPERS}/numpy.art"!\n'
                     '数组 [1 2 3] | 均值 | print')
        assert out.strip() == "2.0", out
    finally:
        if previous is None:
            os.environ.pop("ARTURO_PYTHON_LIBS", None)
        else:
            os.environ["ARTURO_PYTHON_LIBS"] = previous


def test_tk_word_list_with_a_stand_in():
    """No `_tkinter` in this sandbox: verify the word list, not the GUI."""

    class Widget:
        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs
            self.title_text = ""
            self.packed = False

        def title(self, text):
            self.title_text = text

        def pack(self, **kwargs):
            self.packed = True

        def mainloop(self):
            return None

    fake = types.ModuleType("tkinter")
    fake.Tk = fake.Label = fake.Button = Widget
    old = sys.modules.get("tkinter")
    sys.modules["tkinter"] = fake
    try:
        source = open(os.path.join(WRAPPERS, "tk.art"), encoding="utf-8").read()
        out, interp = run(
            source + '\n'
            'w: 窗口\n'
            '设标题 w "pyart"\n'
            'l: 标签.kwargs:#[text: "hello"] w\n'
            '摆放 l\n'
            '主循环 w\n'
            'print w\\title_text\n'
            'print l\\packed',
            python_libs=["tkinter"])
        assert out == "pyart\ntrue\n", out
        widget = interp.get("w").data
        assert isinstance(widget, Widget) and widget.title_text == "pyart"
    finally:
        if old is None:
            sys.modules.pop("tkinter", None)
        else:
            sys.modules["tkinter"] = old


# ---------------------------------------------------------------------------
def main() -> int:
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"✓ {test.__name__}")
        except Exception as exc:  # pragma: no cover - reported below
            failed += 1
            print(f"✗ {test.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} wrapper checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
