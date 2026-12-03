#!/usr/bin/env python3
"""Run every `info` example of a set of library modules, each in its own
process and throw-away directory.

Same execution model as `tools/examples_check.py` (documented-failure markers,
"declared unimplemented" NOTE lines, stdin feed), but scoped to one or more
upstream library modules so a module can be finished and verified on its own.

Usage:
    python3 tools/module_examples.py --upstream /tmp/au Strings Numbers
    python3 tools/module_examples.py --upstream /tmp/au --all-modules
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import examples_check as EC  # noqa: E402


def module_builtin_names(upstream: str, module: str):
    path = os.path.join(upstream, "src", "library", module + ".nim")
    src = open(path, encoding="utf-8").read()
    return set(re.findall(r'^\s*builtin\s+"([^"]+)"', src, re.M))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    upstream = os.environ.get("ARTURO_UPSTREAM", "/tmp/au")
    if "--upstream" in argv:
        i = argv.index("--upstream")
        upstream = argv[i + 1]
        del argv[i:i + 2]
    if not argv:
        print("usage: module_examples.py --upstream DIR Module [Module ...]")
        return 2

    wanted = set()
    for module in argv:
        wanted |= module_builtin_names(upstream, module)

    cases = [c for c in EC.collect() if c[0] in wanted]
    fails = EC.run_all(cases)
    print(f"{len(cases) - len(fails)} of {len(cases)} examples ran cleanly "
          f"across {len(wanted)} builtins")
    for name, idx, msg in fails:
        print(f"  FAIL {name}[{idx}]: {msg}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
