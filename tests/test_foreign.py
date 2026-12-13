"""
test_foreign.py - pyart's Python-native FFI.

Covers `foreign`, `callback`, the `:python` value type, path access,
`.from:` / `.kwargs:`, reflection metadata, host dispatch and the
"stdlib by default, third-party by opt-in" boundary.

Run with::

    python3 -m pytest tests/test_foreign.py -q
    python3 tests/test_foreign.py
"""
from __future__ import annotations

import io
import math
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from arturo import ArturoError, Interpreter  # noqa: E402
from arturo import values as V


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def run(source: str, **kwargs) -> tuple:
    out = io.StringIO()
    interp = Interpreter(out=out, **kwargs)
    interp.exec(source)
    return out.getvalue(), interp


def probe_module() -> None:
    """A private third-party-ish module for the opt-in/dispatch tests."""
    name = "_pyart_foreign_probe"
    if name in sys.modules:
        return
    mod = types.ModuleType(name)

    class Box:
        def __init__(self, n: int):
            self.n = n

        def scale(self, factor: int) -> int:
            return self.n * factor

    def apply_twice(f, xs):
        return [f(x) for x in xs]

    mod.Box = Box
    mod.apply_twice = apply_twice
    sys.modules[name] = mod


# ---------------------------------------------------------------------------
# foreign
# ---------------------------------------------------------------------------
def test_foreign_returns_a_callable_function_value():
    out, interp = run(
        'sqrt: foreign "math.sqrt" [x :floating] :floating\n'
        'print sqrt 16\n'
        'print call \'sqrt [9]')
    assert out == "4.0\n3.0\n", out
    assert interp.get("sqrt").kind == "function"
    assert interp.library.user_arities.get("sqrt") == 1


def test_foreign_reflection_has_signature_and_examples():
    _, interp = run("sqrt: foreign \"math.sqrt\" [x :floating] :floating")
    from arturo import reflection

    info = reflection.metadata_for("sqrt", "sqrt", interp.get("sqrt"))
    doc = info.data
    assert doc["args"].data["x"].data[0].data == "floating"
    assert doc["returns"].data[0].data == "floating"
    assert doc["example"].data, "generated word needs a runnable example"
    assert "foreign" in doc["example"].data[0].data
    assert "kwargs" in doc["attrs"].data


def test_builtin_words_declare_signature_and_examples():
    from arturo import reflection

    _, interp = run("")
    for word in ("foreign", "callback", "import"):
        info = reflection.metadata_for(word, word, interp.library.lookup(word)).data
        assert info["description"].data, word
        assert info["args"].data, word
        assert info["returns"].data, word
        assert info["example"].data, word
    assert "library" in interp.library.lookup("import").attrs


def test_import_library_stdlib_then_bare_symbol():
    out, _ = run(
        'import.library "math"!\n'
        "cosine: foreign 'cos [x :floating] :floating\n"
        'print cosine 0.5')
    assert out == f"{math.cos(0.5)}\n", out


def test_foreign_from_attribute():
    out, _ = run(
        'join: foreign.from: "os.path" \'join [a :string b :string] :string\n'
        'print join "a" "b"')
    assert out == "a/b\n", out


def test_foreign_kwargs_attribute():
    out, _ = run(
        'round: foreign "builtins.round" [x :floating] :floating\n'
        'print round.kwargs:#[ndigits: 2] 3.14159')
    assert out == "3.14\n", out


def test_foreign_constant_and_value_roundtrip():
    out, _ = run("pi: foreign \"math.pi\" [] :floating\nprint call 'pi []")
    assert out.startswith("3.141592653589793"), out


def test_foreign_type_error_is_an_arturo_error():
    try:
        run('sqrt: foreign "math.sqrt" [x :floating] :floating\nprint sqrt "nope"')
    except ArturoError as exc:
        assert exc.kind == "Type Error", exc.kind
    else:  # pragma: no cover
        raise AssertionError("expected a Type Error")


def test_unknown_python_result_stays_a_python_object():
    out, interp = run(
        'Path: foreign "pathlib.Path" [p :string] :python\n'
        'f: Path "/tmp/report.txt"\n'
        'print type f\n'
        'print f\\name')
    assert out == ":python\nreport.txt\n", out
    assert isinstance(interp.get("f"), V.PythonObject)


def test_python_attribute_read_and_write():
    probe_module()
    out, interp = run(
        'import.library "_pyart_foreign_probe"!\n'
        'Box: foreign "_pyart_foreign_probe.Box" [n :integer] :python\n'
        'b: Box 3\n'
        'print b\\n\n'
        'b\\n: 7\n'
        'print b\\n', python_libs=["_pyart_foreign_probe"])
    assert out == "3\n7\n", out
    assert interp.get("b").data.n == 7


def test_foreign_accepts_a_python_object_as_symbol():
    probe_module()
    out, _ = run(
        'import.library "_pyart_foreign_probe"!\n'
        'Box: foreign "_pyart_foreign_probe.Box" [n :integer] :python\n'
        'b: Box 5\n'
        'scale: foreign b\\scale [factor :integer] :integer\n'
        'print scale 4', python_libs=["_pyart_foreign_probe"])
    assert out == "20\n", out


# ---------------------------------------------------------------------------
# callback
# ---------------------------------------------------------------------------
def test_callback_from_named_function_and_inline_block():
    probe_module()
    out, _ = run(
        'import.library "_pyart_foreign_probe"!\n'
        'apply: foreign "_pyart_foreign_probe.apply_twice" '
        '[f :python xs :block] :block\n'
        "twice: function [x][2 * x]\n"
        "cb: callback [x :integer] :integer 'twice\n"
        'print apply cb [1 2 3]\n'
        'cb2: callback [x :integer] :integer [x * 10]\n'
        'print apply cb2 [1 2]', python_libs=["_pyart_foreign_probe"])
    assert out == "2 4 6 \n10 20 \n", out


def test_callback_is_a_python_value():
    out, _ = run("cb: callback [x :integer] :integer [x * 10]\nprint type cb")
    assert out == ":python\n", out


# ---------------------------------------------------------------------------
# host boundary
# ---------------------------------------------------------------------------
def test_arbitrary_stdlib_modules_are_allowed_by_default():
    out, _ = run(
        'j: foreign "json.dumps" [x :dictionary] :string\n'
        'print j #[a: 1]')
    assert '"a": 1' in out, out


def test_third_party_module_needs_opt_in():
    probe_module()
    try:
        Interpreter().exec('f: foreign "_pyart_foreign_probe.apply_twice" '
                           '[f :python xs :block] :block')
    except ArturoError as exc:
        assert "python_libs" in exc.message, exc.message
    else:  # pragma: no cover
        raise AssertionError("third-party module should need python_libs")
    out, interp = run(
        'f: foreign "_pyart_foreign_probe.apply_twice" [f :python xs :block] :block',
        python_libs=["_pyart_foreign_probe"])
    assert interp.get("f").kind == "function", out


def test_host_dispatch_is_used_for_python_calls():
    calls = []

    def dispatch(fn, args, kwargs):
        calls.append((getattr(fn, "__name__", str(fn)), args))
        return fn(*args, **kwargs)

    out, _ = run('sqrt: foreign "math.sqrt" [x :floating] :floating\nprint sqrt 16',
                 dispatch=dispatch)
    assert out == "4.0\n" and calls == [("sqrt", (16,))], (out, calls)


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
    print(f"\n{len(tests) - failed}/{len(tests)} native FFI checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
