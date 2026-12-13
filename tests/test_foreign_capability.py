"""
test_foreign_capability.py - can `foreign` express the whole standard library?

This suite is an *audit*, not a feature list: it binds real Python stdlib
shapes through `foreign` and records which ones work and where the boundary
is.  See docs/FOREIGN_CAPABILITY.md for the conclusion.

Run with::

    python3 tests/test_foreign_capability.py
"""
from __future__ import annotations

import io
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from arturo import ArturoError, Interpreter  # noqa: E402
from arturo import values as V  # noqa: E402

PROBE = "_pyart_capability_probe"


def probe_module() -> None:
    if PROBE in sys.modules:
        return
    mod = types.ModuleType(PROBE)

    class Box:
        def __init__(self, n: int):
            self.n = n

        def scale(self, factor: int) -> int:
            return self.n * factor

    seen: list = []

    def record(value):
        """record the value actually received by Python"""
        seen.append(value)
        return value

    def nothing() -> None:
        return None

    def identity(value):
        return value

    def explode():
        raise ValueError("boom")

    def two(a: int, b: int) -> int:
        return a * 10 + b

    mod.Box, mod.seen = Box, seen
    mod.record, mod.nothing, mod.identity, mod.explode, mod.two = (
        record, nothing, identity, explode, two)
    sys.modules[PROBE] = mod


def run(source: str, **kwargs) -> tuple:
    probe_module()
    out = io.StringIO()
    interp = Interpreter(out=out, python_libs=[PROBE], **kwargs)
    interp.exec(source)
    return out.getvalue(), interp


def load_probe() -> str:
    return f'import.library "{PROBE}"!\n'


# ---------------------------------------------------------------------------
# 1. Ordinary function shapes
# ---------------------------------------------------------------------------
def test_unary_and_multi_argument_functions():
    out, _ = run(
        'sqrt: foreign "math.sqrt" [x :floating] :floating\n'
        'print sqrt 16\n'
        'f: foreign "_pyart_capability_probe.two" [a :integer b :integer] :integer\n'
        'print f 3 4')
    assert out == "4.0\n34\n", out


def test_optional_and_keyword_arguments_via_kwargs():
    out, _ = run(
        'round: foreign "builtins.round" [x :floating] :floating\n'
        'print round 3.7\n'
        'print round.kwargs:#[ndigits: 2] 3.14159')
    assert out == "4.0\n3.14\n", out


def test_module_constant_as_zero_arity_function():
    out, _ = run("pi: foreign \"math.pi\" [] :floating\nprint call 'pi []")
    assert out.startswith("3.14159"), out


def test_return_type_polymorphism():
    out, _ = run(
        'loads: foreign "json.loads" [text :string] :any\n'
        'print loads "{\\"a\\": 1}"\n'
        'print type loads "1"')
    assert "a" in out and "integer" in out, out


def test_none_becomes_null():
    out, _ = run(
        load_probe() +
        'f: foreign "_pyart_capability_probe.nothing" [] :any\n'
        'print f')
    assert out == "null\n", out


# ---------------------------------------------------------------------------
# 2. Objects, methods, containers
# ---------------------------------------------------------------------------
def test_class_constructor_bound_method_and_attributes():
    out, interp = run(
        load_probe() +
        'Box: foreign "_pyart_capability_probe.Box" [n :integer] :python\n'
        'b: Box 5\n'
        'print b\\n\n'
        'b\\n: 9\n'
        'scale: foreign b\\scale [factor :integer] :integer\n'
        'print scale 3')
    assert out == "5\n27\n", out
    assert interp.get("b").data.n == 9


def test_python_sequence_and_mapping_subscript_protocol():
    out, _ = run(
        'L: foreign "builtins.list" [x :block] :python\n'
        'xs: L [10 20 30]\n'
        'print xs\\0\n'
        'xs\\0: 99\n'
        'print xs\\0\n'
        'D: foreign "builtins.dict" [] :python\n'
        'd: D\n'
        'd\\name: "Ada"\n'
        'print d\\name\n'
        'len: foreign "builtins.len" [x :python] :integer\n'
        'print len xs')
    assert out == "10\n99\nAda\n3\n", out


def test_iterators_and_generators_stay_live_python_objects():
    out, _ = run(
        'iter: foreign "builtins.iter" [x :block] :python\n'
        'next: foreign "builtins.next" [it :python] :any\n'
        'it: iter [1 2 3]\n'
        'print next it\n'
        'print next it')
    assert out == "1\n2\n", out


# ---------------------------------------------------------------------------
# 3. Higher order / callbacks / errors
# ---------------------------------------------------------------------------
def test_higher_order_python_function_with_arturo_callback():
    out, _ = run(
        'map: foreign "builtins.map" [f :python xs :block] :python\n'
        'list: foreign "builtins.list" [x :python] :block\n'
        'cb: callback [x :integer] :integer [x * 10]\n'
        'print list map cb [1 2 3]')
    assert out == "10 20 30 \n", out


def test_python_exceptions_become_arturo_errors():
    try:
        run(load_probe() +
            'f: foreign "_pyart_capability_probe.explode" [] :any\nf')
    except ArturoError as exc:
        assert exc.kind == "Python Error" and "boom" in exc.message, exc
    else:  # pragma: no cover
        raise AssertionError("expected an ArturoError")


def test_declared_types_are_checked():
    try:
        run('sqrt: foreign "math.sqrt" [x :floating] :floating\nprint sqrt "x"')
    except ArturoError as exc:
        assert exc.kind == "Type Error", exc.kind
    else:  # pragma: no cover
        raise AssertionError("expected a Type Error")


# ---------------------------------------------------------------------------
# 4. The boundary: arguments are VALUES, not unevaluated syntax
# ---------------------------------------------------------------------------
def test_arguments_are_eagerly_evaluated():
    """Why `if`/`loop`/`map`/`function` cannot be rewritten with `foreign`.

    Control-flow words must decide *whether* to evaluate a block.  A
    `foreign` call receives already-evaluated Arturo values, so the side
    effect below has happened before Python ever sees the argument.
    """
    out, interp = run(
        load_probe() +
        'record: foreign "_pyart_capability_probe.record" [x :any] :any\n'
        'mark: function [][print "evaluated" 42]\n'
        'print record mark')
    probe = sys.modules[PROBE]
    assert out == "evaluated\n42\n", out
    # Python received the *result* (42), not an unevaluated block/AST node
    assert probe.seen[-1] == 42 and isinstance(probe.seen[-1], int), \
        type(probe.seen[-1])


def test_foreign_cannot_reach_the_evaluator_stack():
    """`foreign` binds a Python callable, never an Arturo AST hook."""
    _, interp = run('f: foreign "builtins.abs" [x :integer] :integer')
    fn = interp.get("f")
    assert isinstance(fn, V.Function) and fn.is_builtin
    assert fn.body is None and fn.impl is not None
    assert "do_block" not in (fn.doc.get("description") or "")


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
    print(f"\n{len(tests) - failed}/{len(tests)} capability checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
