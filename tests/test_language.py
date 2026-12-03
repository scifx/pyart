"""
test_language.py - behavioural test suite for the Python port of Arturo.

Every expectation in this file was cross-checked against the reference
implementation (Arturo ``0.10.1-dev``, see ``benchmarks/README.md``).

Run with::

    python3 -m pytest tests -q
    # or, without pytest
    python3 tests/test_language.py
"""
from __future__ import annotations

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from arturo import Interpreter, ArturoError  # noqa: E402


def run(source: str) -> str:
    """Execute ``source`` and return everything it printed."""
    buf = io.StringIO()
    Interpreter(out=buf).exec(source)
    return buf.getvalue()


def check(source: str, expected: str) -> None:
    try:
        actual = run(source)
    except ArturoError as exc:
        raise AssertionError(f"{source!r}\n  error: {exc}") from None
    assert actual == expected, f"{source!r}\n  expected {expected!r}\n  actual   {actual!r}"


# ---------------------------------------------------------------------------
# values, literals and printing
# ---------------------------------------------------------------------------
CASES = [
    ('print "Hello world!"', "Hello world!\n"),
    ("print 42", "42\n"),
    ("print 1.5", "1.5\n"),
    ("print 1.0", "1.0\n"),
    ("print true", "true\n"),
    ("print null", "null\n"),
    ("print ø", "null\n"),
    ("print 'a", "a\n"),
    ("print [1 2 3]", "1 2 3 \n"),
    ("print [1 [2 3]]", "1 [2 3] \n"),
    ("print #[]", "[]\n"),
    ("print #[a: 1 b: 2]", "[a:1 b:2]\n"),
    ("print pi", "3.141592653589793\n"),
    ("print epsilon", "2.718281828459045\n"),
    ("print infinite", "∞\n"),
    ("print type 1", ":integer\n"),
    ("print type \"a\"", ":string\n"),
    ("print @[1 2]", "1 2 \n"),
    ("print @[1 + 2]", "3 \n"),
    ("x: 3 print @[x x+1]", "3 4 \n"),
]

# ---------------------------------------------------------------------------
# right-to-left arithmetic, no operator precedence
# ---------------------------------------------------------------------------
ARITHMETIC = [
    ("print 1 + 2 * 3", "7\n"),
    ("print 2 * 3 + 4", "14\n"),
    ("print (2 * 3) + 4", "10\n"),
    ("print 1/2", "0\n"),
    ("print 7//2", "3.5\n"),
    ("print 1:2", "1/2\n"),
    ("print 2^10", "1024\n"),
    ("print abs neg 5", "5\n"),
]

# ---------------------------------------------------------------------------
# blocks, iterators and closures
# ---------------------------------------------------------------------------
ITERATORS = [
    ("print map 1..3 => [&*2]", "2 4 6 \n"),
    ("print map 1..3 'x -> x*2", "2 4 6 \n"),
    ("print select 1..10 => [even? &]", "2 4 6 8 10 \n"),
    ("print select.first 1..10 => even?", "2 \n"),
    ("print fold 1..5 [a b][a+b]", "15\n"),
    ("print fold 1..4 => add", "10\n"),
    ("loop 1..3 'x [print x]", "1\n2\n3\n"),
    ('do.times: 3 [print "repeat"]', "repeat\nrepeat\nrepeat\n"),
    ('do.times: 0 [print "never"] print "done"', "done\n"),
    ("print sum 1..10", "55\n"),
    ("print product 1..4", "24\n"),
    ("f: function [n][counter: 0 do.times:n [counter: counter + 1] counter] print map 1..3 'n -> f n", "1 2 3 \n"),
    ("print sum [1 2 3]", "6\n"),
    ("print average [1 2 3]", "2.0\n"),
    ("print max [3 1 4]", "4\n"),
]

# ---------------------------------------------------------------------------
# reflection and runtime documentation
# ---------------------------------------------------------------------------
REFLECTION = [
    ("meta: info.get 'print print meta\\name print meta\\module print get meta\\example 0",
     'print\nIo\nprint "Hello world!"          ; Hello world!\n'),
    ("meta: info.get '++ print meta\\name", "append\n"),
    ("info.get 'map | get 'example | get 0 | print",
     "print map 1..5 [x][\n    2*x\n]\n; 2 4 6 8 10\n"),
    ("info 'print",
     "|" + "-" * 80 + "\n"
     "|          print  :function                                                   Io\n"
     "|" + "-" * 80 + "\n"
     "|                 print given value to screen with newline\n"
     "|" + "-" * 80 + "\n"
     "|          usage  print value :any\n|\n"
     "|        options  .lines -> print each value in block in a new line\n|\n"
     "|        returns  :nothing\n"
     "|" + "-" * 80 + "\n"),
    ("pause 0:s print \"awake\"", "awake\n"),
    ("print sys\\version > 0.9.0 print set? 'abs", "true\ntrue\n"),
    ("define :cat [init: method [name][null] meow: method [][null]]\n"
     "cat: to :cat #[] print methods cat", "init meow \n"),
    ("define :cat [meow: method [][null]] cat: to :cat #[]\n"
     "info.get 'cat\\meow | get 'name | print", "meow\n"),
    ('f: function [x :integer][x] print f 7', "7\n"),
    ("f: function [x :integer][x] m: info.get 'f print m\\args print m\\returns",
     "[x:[:integer]]\n:nothing \n"),
    ('''f: function [x :integer][\n    ;; description: « returns the input, with documented options\n    ;; options: [\n    ;;   multiplier: :integer « multiplier to apply\n    ;; ]\n    ;; returns: :integer\n    ;; example: {\n    ;;   f 3\n    ;; }\n    x\n]\nm: info.get 'f\nprint m\\description\nprint m\\args\nprint m\\attrs\nprint m\\returns\nprint get m\\example 0''',
     "returns the input, with documented options\n[x:[:integer]]\n"
     "[multiplier:[types:[:integer] description:multiplier to apply]]\n"
     ":integer \nf 3\n"),
]

# ---------------------------------------------------------------------------
# conditionals
# ---------------------------------------------------------------------------
CONDITIONALS = [
    ('print if 0 ["y"]', "y\n"),
    ('x: 2 if? x>3 [print "big"] else [print "small"]', "small\n"),
    ('x: 5 if? x>3 [print "big"] else [print "small"]', "big\n"),
    ('print when [false -> 1 true -> 2]', "2\n"),
    ('print any? @[false 3=4 2>1]', "true\n"),
    ('print all? @[true 1=1]', "true\n"),
    ('print not? 1 = 2', "true\n"),
]

# ---------------------------------------------------------------------------
# functions
# ---------------------------------------------------------------------------
FUNCTIONS = [
    ("f: function [x][x*2] print f 3", "6\n"),
    ("g: $[x y][x+y] print g 1 2", "3\n"),
    ("f: function [x]-> x + 1 print f 1", "2\n"),
    (
        "fib: function [n][if n<2 -> return n return (fib n-1) + (fib n-2)]\n"
        "print fib 10",
        "55\n",
    ),
    ("multiply: function [x y][x*y] print call 'multiply [3 5]", "15\n"),
]

# ---------------------------------------------------------------------------
# strings
# ---------------------------------------------------------------------------
STRINGS = [
    ('print upper "abc"', "ABC\n"),
    ('print split "abc"', "a b c \n"),
    ('print split.words "a b  c"', "a b c \n"),
    ('print split.every: 2 "abcd"', "ab cd \n"),
    ('print join.with: "," ["a" "b"]', "a,b\n"),
    ('print replace "hello" "l" "L"', "heLLo\n"),
    ('print "a" ++ "b"', "ab\n"),
    ('print match "x: 123, y: 456" {/[0-9]+/}', "123 456 \n"),
    ('print match.bounds "hELlo wORLd" {/[A-Z]+/}', "1..2 7..9 \n"),
    ('print pad "ab" 5', "   ab\n"),
    ('print size "hello"', "5\n"),
    ('print index "aback" "a"', "0\n"),
]

# ---------------------------------------------------------------------------
# collections
# ---------------------------------------------------------------------------
COLLECTIONS = [
    ("print sort [3 1 2]", "1 2 3 \n"),
    ("print sort.descending [3 1 2]", "3 2 1 \n"),
    ("print reverse [1 2 3]", "3 2 1 \n"),
    ("print unique [1 1 2]", "1 2 \n"),
    ("print flatten [1 [2 [3]]]", "1 2 3 \n"),
    ("print couple [a b] [1 2]", "[a 1] [b 2] \n"),
    ("print repeat [1 2] 2", "1 2 1 2 \n"),
    ("a: [1 2 3] 'a ++ 4 print a", "1 2 3 4 \n"),
    ("a: [1 2 3] print pop 'a", "3\n"),
    ("print keys #[a: 1 b: 2]", "a b \n"),
    ("print values #[a: 1 b: 2]", "1 2 \n"),
    ("print size [1 2 3]", "3\n"),
]

# ---------------------------------------------------------------------------
# dates
# ---------------------------------------------------------------------------
DATES = [
    ('d: to :date.format:"dd-MM-yyyy" "25-12-2021" print d\\year', "2021\n"),
    ('print to :string .format:"yyyy" to :date "2019-07-04"', "2019\n"),
    ('print monday? to :date "2019-01-07"', "true\n"),
]

# ---------------------------------------------------------------------------
# objects: path-label stores must not leak into @[ ... ] collectors
# ---------------------------------------------------------------------------
DOG = 'define :dog [\n    init: method [name][ this\\name: name ]\n    hi: method [][ return ~"|this\\name| says hi" ]\n]\n'
OBJECTS = [
    (DOG + 'dogs: @[to :dog ["Dex"]! to :dog ["Rex"]!]\nprint size dogs', "2\n"),
    (DOG + 'rex: to :dog ["Rex"]!\nprint rex\\name', "Rex\n"),
]

# ---------------------------------------------------------------------------
# in-place semantics and scoping
# ---------------------------------------------------------------------------
SEMANTICS = [
    ("x: 1 inc 'x print x", "2\n"),
    ("x: 1 x: x + 1 print x", "2\n"),
    ("x: 0 while ø [ x: x+1 if x>2 -> break ] print x", "3\n"),
    ("i: 0 until [i: i+1][i = 3] print i", "3\n"),
    ("[a b]: [1 2] print a print b", "1\n2\n"),
    ("print 1+2", "3\n"),
    # in-place operations on ticked paths must work (built-ins collection import)
    ("d: #[a: 1 b: 2] 'd\\a: 42 print d\\a", "42\n"),
    ("xs: [1 2 3] 'xs\\0: 9 print xs", "9 2 3 \n"),
]

# ---------------------------------------------------------------------------
# pipes and labelled (`.attr:value`) attribute arguments
# ---------------------------------------------------------------------------
# Regression tests for the pipe + labelled-attribute fix: on a piped call a
# labelled attribute's value must not be bound as a positional argument.
# Cross-checked against the official Arturo binary (0.10.1-dev+43).
PIPE_F = "f: function [a b][ print [\"b =\" b \"| .x =\" attr 'x \"| .y =\" attr 'y \"| .flag =\" attr 'flag] ]\n"
PIPES = [
    (PIPE_F + 'f.x:99 "A" [1 2 3]', "b = [1 2 3] | .x = 99 | .y = null | .flag = null \n"),
    (PIPE_F + '"A" | f.x:99 [1 2 3]', "b = [1 2 3] | .x = 99 | .y = null | .flag = null \n"),
    (PIPE_F + '"A" | f.x:99.y:7 [1 2 3]', "b = [1 2 3] | .x = 99 | .y = 7 | .flag = null \n"),
    (PIPE_F + '"A" | f.flag [1 2 3]', "b = [1 2 3] | .x = null | .y = null | .flag = true \n"),
    (PIPE_F + '"A" | f.flag.x:42 [1 2 3]', "b = [1 2 3] | .x = 42 | .y = null | .flag = true \n"),
    (PIPE_F + '"A" | f.x: 1 + 2 [1 2 3]', "b = [1 2 3] | .x = 3 | .y = null | .flag = null \n"),
]

ARRANGE_CASES = [
    # ascending by the action's key, stable for ties (upstream lib.iterators.art)
    ("print arrange [3 1 4 1 5 9 2 6] 'x -> x", "1 1 2 3 4 5 6 9 \n"),
    ("print arrange.descending [1 2 3 4 5] 'x -> x", "5 4 3 2 1 \n"),
    ('print arrange ["the" "brown" "fox" "jumped" "over" "the" "lazy" "dog"] => size',
     "the fox the dog over lazy brown jumped \n"),
    ("print arrange.descending 1..5 'x -> size factors.prime x", "4 2 3 5 1 \n"),
    ("print arrange [] 'x -> x", "\n"),
    ("print arrange [42] 'x -> x", "42 \n"),
    ("print arrange.with:'i [10 20 30] 'x -> i", "10 20 30 \n"),
]

COLLECT_CASES = [
    # while-truthy collection; .after arms on the first truthy item, then collects everything
    ("print collect [1 3 5 4 6 7] => odd?", "1 3 5 \n"),
    ("print collect 1..5 'x -> x < 3", "1 2 \n"),
    ("print collect [1 3 5] => odd?", "1 3 5 \n"),
    ("print collect [2 4 6] => odd?", "\n"),
    ("print collect [] => odd?", "\n"),
    ("print collect.after [4 6 3 5 2 0 1] => odd?", "3 5 2 0 1 \n"),
    ("print collect.after 1..6 'x -> x > 3", "4 5 6 \n"),
    ("print collect.after [2 4 6] => odd?", "\n"),
    ("print collect.after [] => odd?", "\n"),
]

EXTREMA_CASES = [
    # maximum/minimum compare the action's key, not the raw items;
    # .value returns [item key]; empty input yields null
    ("print maximum 1..5 'x -> 0 - x", "1\n"),
    ("print minimum [1 2 3 4 5] 'x -> 10 - x", "5\n"),
    ("print maximum 1..10 'x -> size factors.prime x", "8\n"),
    ("print maximum [\"foo\" \"barbaz\" \"qux\"] 'x -> size x", "barbaz\n"),
    ("print maximum.value 1..5 'x -> x * x", "5 25 \n"),
    ("print minimum.value 1..5 'x -> x * x", "1 1 \n"),
    ("print maximum [] 'x -> x", "null\n"),
    ("print minimum [] 'x -> x", "null\n"),
]

ATTR_LEAK_CASES = [
    # a declared-but-unimplemented iterator attribute must be consumed by the
    # call that declares it, not leak into the next one that reads attributes
    # `.first`/`.last` on filter only drop the leading/trailing matches
    # (upstream Iterators.nim: `filter.first:2 1..10 => odd?` keeps 5 6 7 8 9 10)
    ("print filter.first:2 1..10 => odd?\nprint select 1..5 'x -> true", "2 4 5 6 7 8 9 10 \n1 2 3 4 5 \n"),
    ("print filter.last:2 1..10 => odd?\nprint select 1..5 'x -> true", "1 2 3 4 5 6 8 10 \n1 2 3 4 5 \n"),
    ("print map.parallel 1..3 'x -> x\nprint select 1..5 'x -> true", "1 2 3 \n1 2 3 4 5 \n"),
    ("print select.first:2.with:'i 1..10 'x -> odd? x", "1 3 \n"),
]

ERROR_KIND_CASES = [
    # :errorkind constants, labels and error-value fields (upstream
    # Exceptions.nim + conversion.nim)
    ("print type runtimeError\nprint runtimeError\nprint runtimeError\\label",
     ":errorkind\nRuntime Error\nRuntime Error\n"),
    ("print to :errorKind \"Runtime Error\"\nprint errorKind? runtimeError\nprint errorKind? \"hi\"",
     "Runtime Error\ntrue\nfalse\n"),
    ('cust: to :errorKind "Custom"\nerr: try -> throw.as: cust "boom"\n'
     "print [err\\kind = cust]\nprint [err\\kind\\label]\nprint [err\\message]",
     "true \nCustom \nboom \n"),
    ('err: try -> throw "plain"\nprint [err\\kind]\nprint [type err\\kind]\n'
     "print [to :string err]",
     "Runtime Error \n:errorkind \nRuntime Error \n"),
    # type names are case-insensitive for builtin types only
    ("print [:STRING = type \"x\"]\nprint :sTring\nprint :Custom",
     "true \n:string\n:Custom\n"),
    # complex/rational block conversions need exactly two numeric elements
    # (upstream conversion.nim requireBlockSize / requireValue)
    ("print every? @[-> to :complex [neg 1 2] -> to :complex [1 neg 2] "
     "-> to :complex [] -> to :complex [1 2 3]] => throws?",
     "true\n"),
    ("print every? @[-> to :rational [neg 1 2] -> to :rational [1 neg 2] "
     "-> to :rational [] -> to :rational [1 2 3]] => throws?",
     "true\n"),
    ("print to :complex [1.5 2]\nprint to :rational [1 2]",
     "1.5+2.0i\n1/2\n"),
    # locale-aware sorting compares positions in the language index
    # (upstream unisort.nim + charsets.nim), ngraphs included
    ('a: ["alpha" "bók" "Bob" "bor" "móðir" "mother" "mode" "það"]\n'
     "print join.with:\" \" sort.as:'is a",
     "alpha Bob bor bók mode mother móðir það\n"),
    ('a: ["köszönöm" "Örvendek" "szia" "csardas" "cúgos" "cárnő" "cárné" "czink"]\n'
     "print join.with:\" \" sort.as:'hu a",
     "cárné cárnő cúgos czink csardas köszönöm Örvendek szia\n"),
    ("print join.with:\" \" sort.sensitive [\"c\" \"C\" \"CoffeeScript\" \"nim\" "
     "\"Arturo\" \"coffeescript\" \"arturo\" \"Nim\"]",
     "Arturo C CoffeeScript Nim arturo c coffeescript nim\n"),
    # filter.first / filter.last drop the leading/trailing matches (their own
    # condition), a bare flag dropping exactly one
    ("print join.with:\" \" filter.first 1..10 => odd?\n"
     "print join.with:\" \" filter.first:3 1..10 => odd?\n"
     "print join.with:\" \" filter.last 1..10 => odd?\n"
     "print join.with:\" \" filter.last:3 1..10 => odd?",
     "2 3 4 5 6 7 8 9 10\n2 4 6 7 8 9 10\n1 2 3 4 5 6 7 8 10\n1 2 3 4 6 8 10\n"),
    # stores: persistent dictionaries, autosaved after every assignment
    ("if exists? \"/tmp/__pyart_store\" -> delete \"/tmp/__pyart_store\"\n"
     "d: store \"/tmp/__pyart_store\"\n"
     "d\\name: \"John\"\n"
     "d\\inner: #[k: 1]\n"
     "d\\inner\\k: 2\n"
     "d\\z: 1\n"
     "print d\n"
     "print read \"/tmp/__pyart_store\"\n"
     "print store? d\n"
     "delete \"/tmp/__pyart_store\"",
     "[name:John inner:[k:2] z:1]\n"
     'name: "John"\ninner: #[\n    k: 2\n]\nz: 1\ntrue\n'),
    # bitwise builtins write back to a literal/path-literal operand and work
    # on :binary values byte by byte
    ("b: new 2\nnand 'b 3\nprint b\nc: 2\nnot 'c\nprint c\n"
     "d: new 2\nnor 'd 3\nprint d",
     "-3\n-3\n-4\n"),
    ("ba: to :binary [255 15]\nbb: to :binary [15 255]\n"
     "print and ba bb\nprint or ba bb\nprint xor ba bb\n"
     "print nand ba bb\nprint nor ba bb\nprint xnor ba bb\nprint not ba\n"
     "print and (to :binary [1 2 3]) (to :binary [3 3 3])\n"
     "print and ba 15",
     "0F 0F\nFF FF\nF0 F0\nF0 F0\n00 00\n0F 0F\n00 F0\n01 02 03\n0F\n"),
    # events: handlers queued by `emit` run on the next tick (or at exit)
    ('E: event \'data\n'
     "print type E\n"
     "print E\n"
     "on.with:'p E [print p]\n"
     "emit.with: 42 E\n"
     "print \"end\"",
     ":event\n<event>(data)\nend\n42\n"),
    # iterator parameters shadow builtins of the same name, including the
    # `.with` counter (`loop.with:'size ... [print size]`)
    ("loop [1 2] 'size [ print size ]\n"
     "h: function [a b][ a + b ]\n"
     "loop [7 8] 'h [ print h ]\n"
     "print h 1 2\n"
     "loop.with:'size [\"a\" \"b\"] 'x [ print size ]\n"
     "print size [1 2 3]",
     "1\n2\n7\n8\n3\n0\n1\n3\n"),
    # an even-sized block always yields a Floating median (upstream divides
    # with `//`), even when the two middle values average to a whole number
    ("print median @[1 2 3 4]\n"
     "print median @[6 8 10 12 14 16 18 20]\n"
     "print median @[2 4 5 6 7 2 3]\n"
     "print type median @[1 2 3 4]",
     "2.5\n13.0\n4\n:floating\n"),
    # `;;` doc comments: quoted values are strings (no quotes kept), an option
    # described with a plain string is a :logical flag unless it declares types
    ("h: function [z][\n"
     "    ;; description: \"a thing\"\n"
     "    ;; options: [\n"
     "    ;;      doIt: :integer \"does it\"\n"
     "    ;;      flagIt: \"just a flag\"\n"
     "    ;; ]\n"
     "    ;; returns: :integer :floating\n"
     "    z\n"
     "]\n"
     "inf: info.get 'h\n"
     "print inf\\description\n"
     "print inf\\attrs\n"
     "print inf\\returns",
     "a thing\n[doIt:[types:[:integer] description:does it] "
     "flagIt:[types:[:logical] description:just a flag]]\n:integer :floating \n"),
    # doc-comment keys, option names and type names are Unicode identifiers:
    # `\w` under re.UNICODE, not ASCII-only runs (a neighbouring project hit
    # this with a Chinese vocabulary: every option was silently dropped)
    ("摩擦: function [质量 :floating][\n"
     "    ;; description: «设置摩擦»\n"
     "    ;; options: [\n"
     "    ;;      系数: :floating «摩擦力系数»\n"
     "    ;; ]\n"
     "    ;; returns: :floating\n"
     "    质量\n"
     "]\n"
     "c: info.get '摩擦\n"
     "print c\\description\n"
     "print c\\args\n"
     "print c\\attrs\n"
     "print c\\returns",
     "设置摩擦»\n[质量:[:floating]]\n"
     "[系数:[types:[:floating] description:摩擦力系数»]]\n:floating \n"),
    # `ensure` reports the action it tried, as upstream's Assertion Error does
    ("e: try [ensure [0 = 1]]\n"
     "print e\\kind\\label\n"
     "print e\\message",
     "Assertion Error\nTried:\n    [0 = 1]\n"),
    # error messages carry the reference wording: the required arity, and the
    # suggestions computed from jaro distance over the known symbols
    ("e: try [map 1..2]\n"
     "print e\\message\n"
     "d: #[a: 1]\n"
     "f: try [d\\nope]\n"
     "print f\\message",
     "Not enough parameters\n\nCannot perform:\n    map\n\nRequired: \n    3\n"
     "Key not found: \n    nope\n\nFor value:\n    [ :dictionary\n"
     "        a : 1 :integer\n    ]\n"),
]

ALL_CASES = (CASES + ARITHMETIC + ITERATORS + REFLECTION + CONDITIONALS + FUNCTIONS
             + STRINGS + COLLECTIONS + DATES + SEMANTICS + PIPES + OBJECTS + ARRANGE_CASES + COLLECT_CASES + EXTREMA_CASES + ATTR_LEAK_CASES + ERROR_KIND_CASES)


def test_language() -> None:
    failures = []
    for source, expected in ALL_CASES:
        try:
            check(source, expected)
        except AssertionError as exc:  # pragma: no cover - reported below
            failures.append(str(exc))
    assert not failures, "failed cases:\n\n" + "\n\n".join(failures)


def test_typed_function_rejects_wrong_argument_type() -> None:
    interp = Interpreter(out=io.StringIO())
    try:
        interp.exec('f: function [x :integer][x] f "not an integer"')
    except ArturoError as exc:
        assert exc.kind == "Assertion Failed", str(exc)
    else:  # pragma: no cover - regression guard
        raise AssertionError("typed function accepted a string for :integer")


def test_arg_returns_runtime_argv() -> None:
    output = io.StringIO()
    Interpreter(out=output, argv=["one", "two"]).exec("print arg")
    assert output.getvalue() == "one two \n"


def test_reflection_module_examples() -> None:
    output = io.StringIO()
    interp = Interpreter(out=output)
    interp.exec('1 2 3 "done" print stack')
    assert output.getvalue() == "1 2 3 done \n"

    output = io.StringIO()
    Interpreter(out=output).exec(
        'f: function [x][print attr? "with" print attr "with" x] f.with: 7 1'
    )
    assert output.getvalue() == "true\n7\n"

    output = io.StringIO()
    interp = Interpreter(out=output)
    interp.exec('benchmark [1 + 2]')
    assert re.fullmatch(r"\[benchmark\] time: \d+\.\d{3}ms\n", output.getvalue())

    interp = Interpreter(out=io.StringIO())
    interp.exec("elapsed: benchmark.get [1 + 2]")
    elapsed = interp.get("elapsed")
    assert elapsed.kind == "quantity" and elapsed.unit == "ms"
    assert elapsed.value.kind == "floating" and elapsed.value.data >= 0

    # Exercise the inline examples of every builtin implemented by the
    # Reflection module (arturo/builtins/reflection.py).
    interp = Interpreter(out=io.StringIO())
    for name in interp.library.names():
        fn = interp.library.lookup(name)
        if fn is None or fn.impl is None:
            continue
        if fn.impl.__module__ != "arturo.builtins.reflection":
            continue
        doc = getattr(fn, "doc", None) or {}
        for index, example in enumerate(doc.get("example", [])):
            try:
                Interpreter(out=io.StringIO()).exec(example)
            except Exception as exc:  # pragma: no cover - reported below
                raise AssertionError(f"inline Reflection example {name}[{index}]: {exc}") from None


def test_system_library_examples() -> None:
    output = io.StringIO()
    Interpreter(out=output, argv=["-c", "-b", "1", "two", "3"]).exec("print args")
    assert output.getvalue() == "[c:true b:true values:[1 two 3]]\n"

    interp = Interpreter(out=io.StringIO())
    interp.exec('result: execute.code "printf hello"')
    result = interp.get("result")
    assert result.data["output"].data == "hello"
    assert result.data["code"].data == 0
    interp.exec('execute.directly.code "exit 7"')

    proc = Interpreter(out=io.StringIO())
    proc.exec("details: process")
    details = proc.get("details")
    assert details.data["id"].data == os.getpid()
    assert details.data["memory"].data["occupied"].unit == "B"


def main() -> int:
    failed = 0
    for source, expected in ALL_CASES:
        try:
            check(source, expected)
            print(f"✓ {source}")
        except AssertionError as exc:
            failed += 1
            print(f"✗ {exc}")
    try:
        test_typed_function_rejects_wrong_argument_type()
        print("✓ typed function rejects an invalid argument type")
        test_arg_returns_runtime_argv()
        print("✓ arg returns runtime argv")
        test_reflection_module_examples()
        print("✓ reflection stack, non-consuming attr?, and benchmark")
        test_system_library_examples()
        print("✓ command-line parsing and system process APIs")
        total = len(ALL_CASES) + 4
    except AssertionError as exc:
        failed += 1
        total = len(ALL_CASES) + 4
        print(f"✗ {exc}")
    print(f"\n{total - failed}/{total} language checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
