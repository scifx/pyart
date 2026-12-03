#!/usr/bin/env python3
"""Compare each builtin's declared *type signature* with upstream.

Registering a builtin under the right name is not parity: the argument types
and return types decide what the VM accepts and what `info.get` reports.  A
builtin that accepts `:any` where upstream accepts `:integer` silently allows
programs upstream rejects; one with a narrower set rejects valid code.

Reads upstream `args = {...}` / `returns = {...}` from
`src/library/<Module>.nim` and compares against `info.get` of the live
library.

Usage:
    python3 tools/signature_audit.py --upstream /tmp/au Numbers Strings
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TYPE_RE = r'[A-Za-z0-9]+'

# Accepted, intentional deviations from upstream's declaration.  Each entry is
# (builtin, kind, type) and must have a reason: an allowlist without one is how
# a silent divergence gets parked forever.
ALLOWED = {
    # the user asked for the fork's date arithmetic (upstream never fixed it),
    # so add/sub accept and return :date where upstream cannot
    ("add", "arg", "date"): "fork date arithmetic (requested)",
    ("sub", "arg", "date"): "fork date arithmetic (requested)",
    ("add", "returns", "date"): "fork date arithmetic (requested)",
    ("sub", "returns", "date"): "fork date arithmetic (requested)",
}


def _types(block: str):
    """`:integer`, `Integer`, `:block|:string` -> a normalised set."""
    out = set()
    for tok in re.split(r'[,{}()|\s]+', block):
        tok = tok.strip().strip(':')
        if not tok or not re.fullmatch(TYPE_RE, tok):
            continue
        if tok in ("when", "defined", "PARSERS", "and", "or", "not"):
            continue
        out.add(tok.lower())
    return out


def upstream_signature(upstream: str, module: str):
    path = os.path.join(upstream, "src", "library", module + ".nim")
    src = open(path, encoding="utf-8").read()
    out = {}
    for m in re.finditer(r'^\s*builtin\s+"([^"]+)"(.*?)(?=^\s*builtin\s+"|\Z)',
                         src, re.M | re.S):
        name, body = m.group(1), m.group(2)
        args = {}
        a = re.search(r'args\s*=\s*\{(.*?)\n\s*\}', body, re.S)
        if a:
            for am in re.finditer(r'"([^"]+)"\s*:\s*\{([^}]*)\}', a.group(1)):
                args[am.group(1)] = _types(am.group(2))
        r = re.search(r'returns\s*=\s*\{([^}]*)\}', body)
        # upstream may use `returns = {Integer, Nothing}` or a bare alias
        ret = _types(r.group(1)) if r else set()
        out[name] = (args, ret)
    return out


def library():
    from arturo import Interpreter

    return dict(Interpreter().library.items())


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    upstream = os.environ.get("ARTURO_UPSTREAM", "/tmp/au")
    if "--upstream" in argv:
        i = argv.index("--upstream")
        upstream = argv[i + 1]
        del argv[i:i + 2]
    if not argv:
        print("usage: signature_audit.py [--upstream DIR] Module [Module ...]")
        return 2

    lib = library()
    problems = 0
    checked = 0
    for module in argv:
        for name, (uargs, uret) in sorted(upstream_signature(upstream, module).items()):
            fn = lib.get(name)
            if fn is None:
                continue
            doc = fn.doc or {}
            checked += 1
            # the argument signature lives on the function object
            # (`param_types`), not in the doc dictionary
            margs = {k: _types("|".join(v) if isinstance(v, list) else str(v))
                     for k, v in (getattr(fn, "param_types", None) or {}).items()}
            ret = doc.get("returns")
            mret = _types("|".join(ret) if isinstance(ret, list) else str(ret or ""))

            diffs = []
            for aname, utypes in uargs.items():
                mt = margs.get(aname)
                if mt is None:
                    diffs.append(f"arg {aname!r} missing (upstream {sorted(utypes)})")
                elif mt != utypes:
                    extra = mt - utypes
                    missing = utypes - mt
                    if extra and not missing and all(
                            (name, "arg", t) in ALLOWED for t in extra):
                        continue       # documented, wider on purpose
                    diffs.append(f"arg {aname!r}: upstream {sorted(utypes)} vs lib {sorted(mt)}")
            if uret and mret and uret != mret:
                extra = mret - uret
                missing = uret - mret
                if not (extra and not missing
                        and all((name, "returns", t) in ALLOWED for t in extra)):
                    diffs.append(f"returns: upstream {sorted(uret)} vs lib {sorted(mret)}")
            if diffs:
                problems += 1
                print(f"{module}/{name}")
                for d in diffs:
                    print(f"    {d}")
    print(f"\n{checked - problems}/{checked} signatures match upstream")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
