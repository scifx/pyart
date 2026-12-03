#!/usr/bin/env python3
"""README-style module audit: upstream builtins vs the pyart library.

For each `src/library/<Module>.nim` in the upstream checkout, list every
`builtin "name"` and classify it against the live interpreter:

  MISSING  - not registered at all
  STUB     - registered but without an implementation (doc-only placeholder)
  NOEX     - implemented but with no `info` example (unexecutable docs)
  OK       - implemented and documented

Also compares declared attributes with upstream's `attrs = {...}` block.

Usage:
    python3 tools/module_audit.py Arithmetic Bitwise Crypto Logic Numbers Strings Dates
    python3 tools/module_audit.py --upstream /tmp/au Strings
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def upstream_module(upstream: str, module: str):
    """(name -> declared attrs) for one upstream library module."""
    path = os.path.join(upstream, "src", "library", module + ".nim")
    if not os.path.exists(path):
        raise SystemExit(f"no such upstream module: {path}")
    src = open(path, encoding="utf-8").read()
    out = {}
    for m in re.finditer(r'^\s*builtin\s+"([^"]+)"(.*?)(?=^\s*builtin\s+"|\Z)',
                         src, re.M | re.S):
        name, body = m.group(1), m.group(2)
        a = re.search(r'attrs\s*=\s*\{(.*?)\n\s*\}', body, re.S)
        attrs = set(re.findall(r'"([^"]+)"\s*:\s*\(\{', a.group(1))) if a else set()
        out[name] = attrs
    return out


def library():
    from arturo import Interpreter

    it = Interpreter()
    return dict(it.library.items())


def audit(upstream: str, modules):
    lib = library()
    grand = {"OK": 0, "MISSING": [], "STUB": [], "NOEX": [], "ATTRS": []}
    for module in modules:
        up = upstream_module(upstream, module)
        ok = 0
        for name, attrs in sorted(up.items()):
            fn = lib.get(name)
            if fn is None:
                grand["MISSING"].append((module, name))
                continue
            if getattr(fn, "impl", None) is None:
                grand["STUB"].append((module, name))
                continue
            if not (fn.doc or {}).get("example"):
                grand["NOEX"].append((module, name))
            mine = {o["name"] if isinstance(o, dict) else o
                    for o in ((fn.doc or {}).get("options") or [])}
            if attrs != mine:
                grand["ATTRS"].append((module, name,
                                       sorted(attrs - mine), sorted(mine - attrs)))
            ok += 1
        grand["OK"] += ok
        print(f"{module:12} {ok:3}/{len(up):3} builtins registered+implemented")
    print()
    for kind in ("MISSING", "STUB", "NOEX"):
        if grand[kind]:
            print(f"{kind} ({len(grand[kind])}):")
            for row in grand[kind]:
                print("  ", *row)
    if grand["ATTRS"]:
        print(f"ATTR MISMATCHES ({len(grand['ATTRS'])}):")
        for module, name, missing, extra in grand["ATTRS"]:
            print(f"   {module}/{name}: missing={missing} extra={extra}")
    else:
        print("attrs: all match upstream")
    return 0 if not (grand["MISSING"] or grand["STUB"]) else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    upstream = os.environ.get("ARTURO_UPSTREAM", "/tmp/au")
    if "--upstream" in argv:
        i = argv.index("--upstream")
        upstream = argv[i + 1]
        del argv[i:i + 2]
    if not argv:
        print("usage: module_audit.py [--upstream DIR] Module [Module ...]")
        return 2
    return audit(upstream, argv)


if __name__ == "__main__":
    sys.exit(main())
