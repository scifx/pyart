#!/usr/bin/env python3
"""Audit `.attribute` handling in the builtin library.

An attribute is pushed onto a *global* table by the compiler and popped by the
builtin that reads it (upstream: `hadAttr`/`checkAttr` -> `popAttr`).  The
table is never cleared between statements, so a builtin that declares an
attribute in its `@pymeta(attrs=...)` metadata but never pops it leaves the
value behind for the *next* call:

    rename.directory "d" "d2"     ; .directory never popped
    write "hi" "f.txt"            ; sees .directory, creates a folder

That is a silent semantic bug which no example-level gate notices (the value
just happens to be ignored, or the following call happens to accept the
attribute too).  This audit compares, per builtin:

  * the attributes declared in `@pymeta(attrs=...)`, and
  * the attributes actually popped by the function body
    (`attr`, `attr_true`, `attr_present`, `attr_of`, `attr_int`, `attr_str`,
    `pop_attr`, `has_attr`, `peek_attr` with a literal name).

Usage:
    python3 tools/attrs_audit.py            # summary + offenders
    python3 tools/attrs_audit.py --fix-hint # print the exact lines to add
"""
from __future__ import annotations

import ast
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# helpers that consume an attribute (all of them pop it out of the table)
CONSUMERS = {
    "attr", "attr_true", "attr_present", "attr_of", "attr_int", "attr_str",
    "attr_float", "attr_list", "pop_attr",
}
# helpers that only *peek*: they do not clear the entry, so they do not count
# as consuming it
PEEKERS = {"has_attr", "peek_attr"}


def _decorator_name(node):
    """`builtin(...)` -> "builtin", `@pymeta` -> "pymeta"."""
    if isinstance(node, ast.Call):
        node = node.func
    return getattr(node, "id", None) or getattr(node, "attr", None)


def _literal_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def declared_attrs(dec):
    """Attribute names from a `@pymeta(attrs={...})` decorator, or None."""
    for node in ast.walk(dec):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = getattr(fn, "id", None) or getattr(fn, "attr", None)
        if name != "pymeta":
            continue
        for kw in node.keywords:
            if kw.arg != "attrs":
                continue
            if not isinstance(kw.value, ast.Dict):
                return None  # non-literal: cannot audit statically
            out = []
            for key in kw.value.keys:
                lit = _literal_str(key)
                if lit is not None:
                    out.append(lit)
            return out
    return None


def consumed_attrs(fn):
    """Attribute names the body pops, plus names it only peeks."""
    popped, peeked = set(), set()
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        if name not in CONSUMERS and name not in PEEKERS:
            continue
        lit = None
        # attr_true(ev, "name") / ev.ctx.pop_attr("name") / attr(ev, "name", d)
        if name == "pop_attr":
            lit = _literal_str(node.args[0]) if node.args else None
        else:
            lit = _literal_str(node.args[1]) if len(node.args) > 1 else None
        if lit is None:
            continue
        (popped if name in CONSUMERS else peeked).add(lit)
    return popped, peeked


def iter_module_functions(path):
    """Every top-level function of a module, keyed by name."""
    return _module_cache(path)


_MODULE_CACHE = {}


def _module_cache(path):
    if path in _MODULE_CACHE:
        return _MODULE_CACHE[path]
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    out = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            out[node.name] = node
    _MODULE_CACHE[path] = out
    _MODULE_CACHE[path + "::tree"] = tree
    return out


def called_helpers(fn, known):
    """Names of same-module helpers the function calls."""
    out = set()
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", None)
        if name in known and name != fn.name:
            out.add(name)
    return out


def reachable_attrs(fn, known, _seen=None):
    """Attributes popped by `fn` itself or by helpers it calls (one module)."""
    seen = set() if _seen is None else _seen
    popped, peeked = consumed_attrs(fn)
    popped |= loops_over_attrs(fn)
    for helper in called_helpers(fn, known):
        if helper in seen:
            continue
        seen.add(helper)
        p2, k2 = reachable_attrs(known[helper], known, seen)
        popped |= p2
        peeked |= k2
    return popped, peeked


def _load_all_modules():
    for path in glob.glob(os.path.join(ROOT, "arturo", "builtins", "*.py")):
        _module_cache(path)


def _global_sequence(name):
    """Elements of a module-level `NAME = ("a", "b", ...)` constant."""
    _load_all_modules()
    for path in glob.glob(os.path.join(ROOT, "arturo", "builtins", "*.py")):
        if path not in _MODULE_CACHE:
            continue
        tree = _MODULE_CACHE.get(path + "::tree")
        if tree is None:
            continue
        for node in tree.body:
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == name
                    and isinstance(node.value, (ast.Tuple, ast.List))):
                names = {_literal_str(e) for e in node.value.elts}
                if names and None not in names:
                    return names
    return set()


def loops_over_attrs(fn):
    """Attributes read from inside a `for name in (...)` loop.

    ``_shift`` does `for name in ("years", ...): value = attr(ev, name, None)`
    - the name is a loop variable, so the literal-argument scan above cannot
    see it.  Pick the tuple literals up explicitly.
    """
    out = set()
    for node in ast.walk(fn):
        if not isinstance(node, ast.For):
            continue
        it = node.iter
        if isinstance(it, ast.Name):
            # `for name in _SHIFT_ATTRS:` - resolve a module-level tuple/list
            names = _global_sequence(it.id)
            if not names:
                continue
        elif isinstance(it, (ast.Tuple, ast.List)):
            names = {_literal_str(e) for e in it.elts}
            if not names or None in names:
                continue
        else:
            continue
        # the loop body must consume an attribute by the loop variable
        for call in ast.walk(node):
            if not isinstance(call, ast.Call):
                continue
            fname = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
            if fname not in CONSUMERS or len(call.args) < 2:
                continue
            arg = call.args[1]
            if isinstance(arg, ast.Name) and arg.id == node.target.id if isinstance(node.target, ast.Name) else False:
                out |= names
    return out


def _all_module_functions():
    """Every top-level function of every builtin module, by name.

    Attributes are frequently consumed one hop away (``parse_csv_text`` pops
    ``.delimiter``/``.withHeaders`` for ``read``), so helpers are resolved
    across modules, not just within the caller's file.
    """
    out = {}
    for path in glob.glob(os.path.join(ROOT, "arturo", "builtins", "*.py")):
        for name, fn in iter_module_functions(path).items():
            out.setdefault(name, fn)
    return out


def iter_builtins(path):
    known = _all_module_functions()
    for node in iter_module_functions(path).values():
        decs = node.decorator_list
        names = [_decorator_name(d) for d in decs]
        if "builtin" not in names:
            continue
        declared = None
        for dec in decs:
            got = declared_attrs(dec)
            if got is not None:
                declared = got
                break
        yield node, declared, known


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    problems = []
    total = 0
    for path in sorted(glob.glob(os.path.join(ROOT, "arturo", "builtins", "*.py"))):
        for fn, declared, known in iter_builtins(path):
            if not declared:
                continue
            total += len(declared)
            popped, peeked = reachable_attrs(fn, known)
            missing = [a for a in declared
                       if a not in popped and a not in peeked]
            if missing:
                problems.append((os.path.relpath(path, ROOT), fn.name,
                                 fn.lineno, missing))

    print(f"{total} declared attributes across the library")
    if not problems:
        print("clean: every declared attribute is popped by its builtin")
        return 0
    print(f"{len(problems)} builtins never consume a declared attribute:")
    for path, name, line, missing in problems:
        print(f"  {path}:{line} {name}: {', '.join(missing)}")
        if "--fix-hint" in argv:
            pops = " ".join(f'attr_true(ev, "{a}")' for a in missing)
            print(f"      add: {pops}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
