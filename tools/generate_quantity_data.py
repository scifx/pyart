#!/usr/bin/env python3
"""
generate_quantity_data.py - regenerate ``arturo/quantity_data.py``.

Reads the reference checkout's ``quantities/definitions.nim`` (pinned upstream
revision) and emits plain-Python data tables so the Python port never has to
parse Nim at runtime.  Re-run whenever the pinned revision is bumped:

    python3 tools/generate_quantity_data.py /tmp/arturo-upstream/src/vm/values/custom/quantities/definitions.nim
"""
import re
import sys

CALL_RE = re.compile(r"def(Property|Prefix|Unit|Constant|Currency)\s+(.*)")
TOKEN_RE = re.compile(r'"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:e-?\d+)?|true|false')


def parse_call(rest: str):
    tokens = []
    for m in TOKEN_RE.finditer(rest):
        tok = m.group(0)
        if tok.startswith('"'):
            tokens.append(tok[1:-1].replace('\\"', '"').replace("\\\\", "\\"))
        elif tok == "true":
            tokens.append(True)
        elif tok == "false":
            tokens.append(False)
        else:
            try:
                tokens.append(int(tok))
            except ValueError:
                tokens.append(float(tok))
    return tokens


def main() -> int:
    src = sys.argv[1]
    properties = []  # (formula, name, example)
    prefixes = []    # (name, symbol, value)
    units = []       # (name, symbol, prefixed, definition, [aliases])
    constants = []   # (name, precalculated, definition, description)
    for raw in open(src, encoding="utf-8"):
        # strip trailing comments (no unit symbol contains a raw '#')
        line = raw.split("#", 1)[0].strip()
        m = CALL_RE.match(line)
        if not m:
            continue
        kind, rest = m.groups()
        toks = parse_call(rest)
        if kind == "Property":
            properties.append((toks[1], toks[0], toks[2]))
        elif kind == "Prefix":
            prefixes.append((toks[0], toks[1], int(toks[2])))
        elif kind == "Unit":
            units.append((toks[0], toks[1], bool(toks[2]), str(toks[3]), [str(a) for a in toks[4:]]))
        elif kind == "Constant":
            constants.append((toks[0], bool(toks[1]), str(toks[2]), str(toks[3])))
        elif kind == "Currency":
            units.append((toks[0], toks[1], False, "0 USD", []))
    # currencies in the definition file only carry symbol; the aliases live in a separate list
    out = []
    out.append('"""Generated from the reference `quantities/definitions.nim`.\n\n')
    out.append("Do not edit by hand - run tools/generate_quantity_data.py instead.\n")
    out.append('"""\n')
    out.append("PROPERTIES = " + repr(properties) + "\n\n")
    out.append("PREFIXES = " + repr(prefixes) + "\n\n")
    out.append("UNITS = " + repr(units) + "\n\n")
    out.append("CONSTANTS = " + repr(constants) + "\n")
    dest = "arturo/quantity_data.py"
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write("".join(out))
    print(f"properties={len(properties)} prefixes={len(prefixes)} units={len(units)} constants={len(constants)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
