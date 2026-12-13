"""
native - pyart's Python-native FFI words (``foreign`` / ``callback``).

Upstream declares these in ``src/library/Native.nim``.  The pyart port keeps
the exact same shape - a symbol, a typed parameter block and a return type -
but "native" means Python here.  See ``arturo/native.py`` for the machinery
and ``docs/EXTENSION_PLAN.md`` for the design rationale.

Both words carry an inline signature and runnable examples (``@pymeta``), the
same contract ``;;`` doc comments give to user functions.
"""
from __future__ import annotations

from .. import native as N
from .. import values as V
from ..py import pymeta
from . import attr, attr_true, builtin
from ..evaluator import MISSING


@pymeta(
    args={
        "symbol": [":string", ":literal", ":python"],
        "params": [":block"],
        "returns": [":type"],
    },
    returns=":function",
    doc="create function calling given native (Python) function",
    attrs={
        "from": {"types": [":string", ":literal", ":block"],
                 "description": "look for the symbol only in the given library"},
        "free": {"types": [":logical"],
                 "description": "accepted for upstream compatibility; a no-op in pyart (Python owns object lifetime)"},
    },
    example=[
        'sqrt: foreign "math.sqrt" [x :floating] :floating\n'
        'print sqrt 16                                   ; 4.0',
        'import.library "math"!\n'
        "cosine: foreign 'cos [x :floating] :floating\n"
        'print cosine 0.5                                ; 0.8775825618903728',
        'Path: foreign "pathlib.Path" [p :string] :python\n'
        'f: Path "/tmp/report.txt"\n'
        'print f\\name                                    ; report.txt',
        'join: foreign.from: "os.path" \'join [a :string b :string] :string\n'
        'print join "a" "b"                             ; a/b',
    ],
)
@builtin("foreign", arity=3)
def _foreign(ev, args):
    from_spec = attr(ev, "from", MISSING)
    # `.free` is a C-lifetime hint; Python owns the object.  Consume it so
    # the attribute never leaks into the next call (attrs_audit contract).
    attr_true(ev, "free")
    return N.make_foreign(ev, args[0], args[1], args[2], from_spec)


@pymeta(
    args={
        "params": [":block"],
        "returns": [":type"],
        "action": [":block", ":function", ":literal"],
    },
    returns=":python",
    doc="create Python callable calling given Arturo function",
    attrs={},
    example=[
        "twice: function [x][2 * x]\n"
        "cb: callback [x :integer] :integer 'twice\n"
        "print type cb                                   ; python",
        "cb: callback [x :integer] :integer [x * 10]",
    ],
)
@builtin("callback", arity=3)
def _callback(ev, args):
    return N.make_callback(ev, args[0], args[1], args[2])
