"""
test_art_libraries.py - installed `.art` libraries (site-packages style).

`~/.arturo/lib` and `ARTURO_PATH` hold both Arturo (`.art`, `info.art` package)
and Python (`.py`, package folder) libraries.  `import` finds the former,
`import.library` the latter.

Run with::

    python3 tests/test_art_libraries.py
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from arturo import ArturoError, Interpreter  # noqa: E402

GREET = '''\
问候: function [名字 :string][
    ;; description: « say hello
    ;; returns: :string
    ;; example: { print 问候 "Ada" }
    ~"你好, |名字|!"
]
常量: 42
'''

PKG_INFO = '''\
双倍: function [x :integer][
    ;; returns: :integer
    ;; example: { print 双倍 3 }
    x * 2
]
'''


class Site:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pyart-site-")
        self.root = Path(self.tmp.name)
        (self.root / "greet.art").write_text(GREET, encoding="utf-8")
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "info.art").write_text(PKG_INFO, encoding="utf-8")
        (self.root / "slug.py").write_text(
            'def slug(text: str) -> str:\n'
            '    """url slug\n'
            '    ;; returns: :string\n'
            '    ;; example: { print slug "A B" }\n'
            '    """\n'
            '    return text.lower().replace(" ", "-")\n', encoding="utf-8")
        self.previous = os.environ.get("ARTURO_PATH")
        os.environ["ARTURO_PATH"] = str(self.root)

    def close(self):
        if self.previous is None:
            os.environ.pop("ARTURO_PATH", None)
        else:
            os.environ["ARTURO_PATH"] = self.previous
        self.tmp.cleanup()


def run(source: str) -> tuple:
    out = io.StringIO()
    interp = Interpreter(out=out)
    interp.exec(source)
    return out.getvalue(), interp


def with_site(fn):
    def wrapper():
        site = Site()
        try:
            fn(site)
        finally:
            site.close()
    wrapper.__name__ = fn.__name__
    return wrapper


@with_site
def test_bare_name_finds_an_installed_art_file(s):
    out, interp = run('import \'greet!\nprint 问候 "Ada"\nprint 常量')
    assert out == "你好, Ada!\n42\n", out
    assert interp.get("问候") is not None


@with_site
def test_package_folder_with_info_art(s):
    out, _ = run("import 'pkg!\nprint 双倍 21")
    assert out == "42\n", out


@with_site
def test_lean_returns_dictionary_without_polluting_scope(s):
    out, interp = run('d: import.lean \'greet!\nprint d\\问候 "Ada"')
    assert out == "你好, Ada!\n", out
    assert interp.get("问候") is None


@with_site
def test_explicit_path_still_wins(s):
    path = s.root / "greet.art"
    out, _ = run(f'import "{path}"!\nprint 问候 "Bob"')
    assert out == "你好, Bob!\n", out


@with_site
def test_art_and_python_libraries_share_one_site(s):
    out, _ = run("import 'greet!\nimport.library 'slug!\n"
                 'print 问候 "Ada"\nprint slug "A B"')
    assert out == "你好, Ada!\na-b\n", out


@with_site
def test_multiple_arturo_path_entries(s):
    other = s.root / "other"
    other.mkdir()
    (other / "extra.art").write_text("答案: 42\n", encoding="utf-8")
    os.environ["ARTURO_PATH"] = os.pathsep.join([str(s.root), str(other)])
    out, _ = run("import 'extra!\nprint 答案")
    assert out == "42\n", out


@with_site
def test_missing_library_is_a_clear_error(s):
    try:
        run("import 'doesNotExist!")
    except ArturoError as exc:
        assert "cannot import" in exc.message, exc.message
    else:  # pragma: no cover
        raise AssertionError("expected an Import Error")


def test_shipped_art_library_example():
    path = os.path.join(ROOT, "examples", "lib", "mathwords.zh-Hans.art")
    out, _ = run(f'import "{path}"!\n平方根 16.0 | print')
    assert out == "4.0\n", out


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
    print(f"\n{len(tests) - failed}/{len(tests)} Arturo library checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
