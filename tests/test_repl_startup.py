"""
test_repl_startup.py - the two REPL startup files and live introspection.

``~/.arturo/repl.art`` keeps upstream ``console.art`` semantics; pyart adds
``~/.arturo/repl.py`` for Python preset functions.  Both load before the first
prompt, in that order, and neither may break the session.

Run with::

    python3 -m pytest tests/test_repl_startup.py -q
    python3 tests/test_repl_startup.py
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

from arturo import repl as repl_module  # noqa: E402

REPL_PY = '''\
import os

def pwd() -> str:
    """current working directory
    ;; returns: :string
    ;; example: { print pwd }
    """
    return os.getcwd()
'''

REPL_ART = '''\
平方: function [x][
    ;; description: « 返回 x 的平方
    ;; returns: :integer
    ;; example: { print 平方 7 }
    x * x
]
'''


class Startup:
    """Point the REPL's startup/config paths at a throw-away directory."""

    def __init__(self, py=REPL_PY, art=REPL_ART, disabled=False):
        self.tmp = tempfile.TemporaryDirectory(prefix="pyart-repl-")
        root = Path(self.tmp.name)
        self.py = root / "repl.py"
        self.art = root / "repl.art"
        self.py.write_text(py, encoding="utf-8")
        self.art.write_text(art, encoding="utf-8")
        self.old = {
            "config": os.environ.get("ARTURO_REPL_CONFIG"),
            "py_path": repl_module._PYTHON_STARTUP_PATH,
            "art_path": repl_module._STARTUP_PATH,
            "disabled": repl_module._STARTUP_DISABLED,
        }
        os.environ["ARTURO_REPL_CONFIG"] = str(root / "config.json")
        repl_module._PYTHON_STARTUP_PATH = str(self.py)
        repl_module._STARTUP_PATH = str(self.art)
        repl_module._STARTUP_DISABLED = disabled

    def close(self):
        if self.old["config"] is None:
            os.environ.pop("ARTURO_REPL_CONFIG", None)
        else:
            os.environ["ARTURO_REPL_CONFIG"] = self.old["config"]
        repl_module._PYTHON_STARTUP_PATH = self.old["py_path"]
        repl_module._STARTUP_PATH = self.old["art_path"]
        repl_module._STARTUP_DISABLED = self.old["disabled"]
        self.tmp.cleanup()


def make_repl(startup: Startup):
    out = io.StringIO()
    session = repl_module.Repl(out=out, inp=io.StringIO(""))
    return session, out


def test_repl_py_words_are_available_on_the_first_line():
    with_startup = Startup()
    try:
        session, out = make_repl(with_startup)
        session.interp.exec("print pwd")
        assert out.getvalue().endswith(os.getcwd() + "\n"), out.getvalue()
    finally:
        with_startup.close()


def test_both_startup_files_load_in_order():
    startup = Startup()
    try:
        session, out = make_repl(startup)
        session.interp.exec("print pwd\nprint 平方 7")
        assert out.getvalue().endswith(os.getcwd() + "\n49\n"), out.getvalue()
    finally:
        startup.close()


def test_broken_repl_py_does_not_break_the_session():
    startup = Startup(py="raise RuntimeError('boom')\n")
    try:
        session, out = make_repl(startup)
        text = out.getvalue()
        assert "Error loading" in text and "repl.py" in text, text
        # the Arturo startup file still ran
        session.interp.exec("print 平方 3")
        assert out.getvalue().endswith("9\n"), out.getvalue()
    finally:
        startup.close()


def test_disabled_startup_skips_both_files():
    startup = Startup(disabled=True)
    try:
        session, out = make_repl(startup)
        assert session.interp.library.lookup("pwd") is None
        assert session.interp.get("平方") is None
    finally:
        startup.close()


def test_help_lookup_and_completion_use_the_live_library():
    startup = Startup()
    try:
        session, _ = make_repl(startup)
        names = {name for name, _ in session._iter_builtins()}
        assert {"foreign", "callback", "pwd"} <= names, names
        completions = session._completion_words()  # candidates carry a trailing space
        for word in ("pwd", "foreign", "callback", "平方"):
            assert word + " " in completions, (word, completions[:5])
    finally:
        startup.close()


def test_repl_art_is_upstream_semantics():
    # `Repl\intro?` set in the startup file applies to the session but is
    # not persisted to config.json (console.art's __loading behaviour).
    startup = Startup(art=REPL_ART + "Repl\\intro?: false\n")
    try:
        session, _ = make_repl(startup)
        assert session.settings["intro?"] is False
        assert not Path(os.environ["ARTURO_REPL_CONFIG"]).exists()
    finally:
        startup.close()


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
    print(f"\n{len(tests) - failed}/{len(tests)} REPL startup checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
