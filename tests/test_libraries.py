"""
test_libraries.py - `import.library` resolution, namespace helpers and docs.

Run with::

    python3 -m pytest tests/test_libraries.py -q
    python3 tests/test_libraries.py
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
from arturo import reflection  # noqa: E402

SLUG = '''\
import re

def slug(text: str, *, sep: str = "-") -> str:
    """convert TEXT to a url-safe slug
    ;; options: [
    ;;     sep: :string « separator to use instead of a dash
    ;; ]
    ;; returns: :string
    ;; example: {
    ;;     print slug "Hello, World!"
    ;;     ....
    ;;     print slug.sep:"_" "Hello, World!"
    ;; }
    """
    return re.sub(r"[^a-z0-9]+", sep, text.lower()).strip(sep)

def double(n: int) -> int:
    """double given integer
    ;; returns: :integer
    ;; example: { print double 3 }
    """
    return n * 2
'''

PKG = '''\
def area(width: float, height: float) -> float:
    """rectangle area
    ;; returns: :floating
    ;; example: { print area 3.0 4.0 }
    """
    return width * height

def perimeter(width: float, height: float) -> float:
    """rectangle perimeter
    ;; returns: :floating
    ;; example: { print perimeter 3.0 4.0 }
    """
    return 2 * (width + height)
'''


class Sandbox:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pyart-lib-")
        self.root = Path(self.tmp.name)
        (self.root / "slug.py").write_text(SLUG, encoding="utf-8")
        (self.root / "geom").mkdir()
        (self.root / "geom" / "__init__.py").write_text(PKG, encoding="utf-8")
        self.previous = os.environ.get("ARTURO_PATH")
        os.environ["ARTURO_PATH"] = str(self.root)

    def close(self):
        if self.previous is None:
            os.environ.pop("ARTURO_PATH", None)
        else:
            os.environ["ARTURO_PATH"] = self.previous
        self.tmp.cleanup()

    def path(self, name):
        return str(self.root / name)


def run(source: str, sandbox: Sandbox) -> tuple:
    out = io.StringIO()
    interp = Interpreter(out=out)
    interp.exec(source)
    return out.getvalue(), interp


def with_sandbox(fn):
    def wrapper():
        sandbox = Sandbox()
        try:
            fn(sandbox)
        finally:
            sandbox.close()
    wrapper.__name__ = fn.__name__
    return wrapper


@with_sandbox
def test_bare_name_resolves_in_lib(s):
    out, interp = run('import.library \'slug!\nprint slug "Hello, World!"\n'
                      'print slug.sep:"_" "Hi There"\nprint double 3', s)
    assert out == "hello-world\nhi_there\n6\n", out
    assert interp.library.lookup("slug") is not None


@with_sandbox
def test_file_path_loads_exactly_that_file(s):
    out, _ = run(f'import.library "{s.path("slug.py")}"!\n'
                 'print slug "A B"', s)
    assert out == "a-b\n", out


@with_sandbox
def test_folder_path_loads_a_package(s):
    out, _ = run(f'import.library "{s.path("geom")}"!\n'
                 'print area 3.0 4.0\nprint perimeter 3.0 4.0', s)
    assert out == "12.0\n14.0\n", out


@with_sandbox
def test_lean_returns_a_dictionary(s):
    out, _ = run(f'd: import.lean.library \'geom!\n'
                 'print d\\area 3.0 4.0', s)
    assert out == "12.0\n", out


@with_sandbox
def test_only_as_and_force(s):
    out, interp = run("import.only:['double] .library 'slug!\nprint double 4", s)
    assert out == "8\n", out
    assert interp.library.lookup("slug") is None

    out, _ = run("import.as:#[slug: 'toSlug] .library 'slug!\n"
                 'print toSlug "A B"', s)
    assert out == "a-b\n", out


@with_sandbox
def test_conflict_is_reported_unless_forced(s):
    try:
        run('slug: 1\nimport.library \'slug!\nprint slug "A"', s)
    except ArturoError as exc:
        assert "already exists" in exc.message, exc.message
    else:  # pragma: no cover
        raise AssertionError("expected an Import Error on word conflict")
    out, _ = run('slug: 1\nimport.force.library \'slug!\n'
                 'print slug "A B"', s)
    assert out == "a-b\n", out


@with_sandbox
def test_doc_comments_become_info_metadata(s):
    _, interp = run("import.library 'slug!", s)
    fn = interp.library.lookup("slug")
    doc = reflection.metadata_for("slug", "slug", fn).data
    assert doc["description"].data == "convert TEXT to a url-safe slug"
    assert doc["args"].data["text"].data[0].data == "string"
    assert doc["returns"].data[0].data == "string"
    assert doc["attrs"].data["sep"].data["description"].data == \
        "separator to use instead of a dash"
    assert len(doc["example"].data) == 2


@with_sandbox
def test_library_is_plain_python_without_pyart_import(s):
    assert "arturo" not in (s.root / "slug.py").read_text()
    out, _ = run(f'import.library "{s.path("slug.py")}"!\n'
                 "d: info.get 'double\nprint d\\returns", s)
    assert "integer" in out, out


def test_stdlib_module_does_not_pollute_namespace():
    # A stdlib module only joins the `foreign` lookup table; it must not
    # inject dozens of Python functions into the Arturo namespace.
    interp = Interpreter(out=io.StringIO())
    before = set(interp.library.names())
    interp.exec('import.library "math"!')
    assert set(interp.library.names()) == before
    assert "math" in interp.context.native.loaded


@with_sandbox
def test_only_and_as_select_words_from_a_python_module(s):
    # The one-declaration form: no Arturo-side signature repetition.  The
    # arity and types come from `inspect.signature`, `.kwargs:` covers
    # optional Python parameters.
    out, interp = run(
        "import.only:['sqrt 'pow] .as:#[sqrt: '平方根 pow: '幂] "
        '.library "math"!\n'
        "print 平方根 16\nprint 幂 2 3\n"
        'r: foreign "builtins.round" [x :floating] :floating\n'
        "print r.kwargs:#[ndigits: 2] (平方根 2)", s)
    assert out == "4.0\n8.0\n1.41\n", out
    sqrt = interp.library.lookup("平方根")
    assert sqrt.arity == 1 and sqrt.param_types, sqrt.doc
    assert sqrt.doc["example"] and "import.only:" in sqrt.doc["example"][0]
    assert interp.library.lookup("math") is None  # no namespace pollution


@with_sandbox
def test_only_generated_example_is_runnable(s):
    _, interp = run("import.only:['sqrt] .as:#[sqrt: '平方根] "
                   '.library "math"!\nprint 平方根 16', s)
    example = interp.library.lookup("平方根").doc["example"][0]
    buf = io.StringIO()
    Interpreter(out=buf).exec(example)
    assert buf.getvalue() == "1.0\n", buf.getvalue()


@with_sandbox
def test_bang_is_the_execute_marker(s):
    # Without `!` the words are still installed at run time, but the rest of
    # the same compiled block has no arity for them (upstream behaviour).
    out, interp = run('import.library \'slug\nprint slug "Hello, World!"', s)
    assert interp.library.lookup("slug") is not None
    assert "hello-world" not in out, out


def test_shipped_examples_load():
    lib = os.path.join(ROOT, "examples", "lib")
    for source, expected in [
        (f'import.library "{lib}/slug.py"!\nprint slug "Hello, World!"',
         "hello-world\n"),
        (f'import.library "{lib}/geom"!\nprint area 3.0 4.0', "12.0\n"),
        (f'import "{lib}/mathwords.zh-Hans"!\n平方根 16.0 | print', "4.0\n"),
    ]:
        buf = io.StringIO()
        Interpreter(out=buf).exec(source)
        assert buf.getvalue() == expected, (source, buf.getvalue())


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
    print(f"\n{len(tests) - failed}/{len(tests)} library checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
