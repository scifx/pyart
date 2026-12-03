#!/usr/bin/env python3
"""Check the *values* documented in `info` examples, not just that they run.

`tools/module_examples.py` answers "does the example execute?".  A builtin can
execute and still be wrong - `alphabet` did exactly that: registered, ran, and
returned a `:logical` where the docs promise a dictionary.  This tool compares
what the example actually produces against what the documentation says it
produces.

Three documentation conventions are understood (all upstream's):

    print <expr>        expected stdout is the `;` comment lines right below
    ; <output>

    <expr>              expected *value* (REPL echo)
    ; => <value>

    $> <code>           REPL transcript: code, then its output lines up to a
    <output>            blank line

`..........` separates independent snippets; each runs in a fresh process in a
throw-away directory.

Usage:
    python3 tools/example_assertions.py --upstream /tmp/au Numbers Logic
    python3 tools/example_assertions.py --upstream /tmp/au --all-modules
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SEP = re.compile(r"^\s*\.{4,}\s*$")
ARROW = re.compile(r"^;\s*=>(.*)$")


# --------------------------------------------------------------------------
# worker: executes steps in a child process, one interpreter per batch
# --------------------------------------------------------------------------
def _worker(steps):
    """steps: [{"mode": "value"|"stdout", "code": str, "expected": str}]

    `value` steps are REPL echoes: the value the code leaves on the stack is
    codified the way the console prints it (`"str"`, `'a'`, `[a b]`).
    `stdout` steps compare what the snippet printed.
    `print`-based documentation is handled as stdout so a bare `print` cannot
    masquerade as a value.
    """
    from arturo import Interpreter
    from arturo import values as V
    from arturo.codify import codify

    results = []
    buf = io.StringIO()
    it = Interpreter(out=buf)
    for step in steps:
        mode, code, expected = step["mode"], step["code"], step["expected"]
        if mode == "symbol":
            # `add 'a 1     ; a: 5` - the comment states the value the symbol
            # holds afterwards; this is the only assertion for in-place
            # builtins, and in-place mutation is easy to get silently wrong.
            sym = step.get("symbol")
            try:
                it.exec(code, keep_stack=True)
                try:
                    val = it.context.get(sym)
                    actual = V.to_string(val)
                except BaseException:  # noqa: BLE001
                    actual = "<undefined>"
                results.append({"expected": expected, "actual": actual,
                                "error": None})
            except SystemExit as exc:
                results.append({"expected": expected, "actual": None,
                                "error": f"exit({exc.code})"})
            except BaseException as exc:  # noqa: BLE001
                results.append({"expected": expected, "actual": None,
                                "error": f"{type(exc).__name__}: {exc}"})
            continue
        if mode == "value":
            base = len(it.context.value_stack)
            try:
                it.exec(code, keep_stack=True)
                stack = it.context.value_stack
                # a value is expected: pushing nothing is itself a mismatch
                # the console renders with `render.once`, i.e. `to :string`
                actual = V.to_string(stack[-1]) if len(stack) > base else None
                results.append({"expected": expected, "actual": actual,
                                "error": None})
            except SystemExit as exc:
                results.append({"expected": expected, "actual": None,
                                "error": f"exit({exc.code})"})
            except BaseException as exc:  # noqa: BLE001 - report anything
                results.append({"expected": expected, "actual": None,
                                "error": f"{type(exc).__name__}: {exc}"})
        else:  # stdout: run and compare what was printed
            buf.seek(0)
            buf.truncate(0)
            try:
                it.exec(code)
                results.append({"expected": expected,
                                "actual": buf.getvalue(), "error": None})
            except SystemExit as exc:
                results.append({"expected": expected, "actual": buf.getvalue(),
                                "error": f"exit({exc.code})"})
            except BaseException as exc:  # noqa: BLE001
                results.append({"expected": expected, "actual": buf.getvalue(),
                                "error": f"{type(exc).__name__}: {exc}"})
    return results


# --------------------------------------------------------------------------
# parse one snippet into steps
# --------------------------------------------------------------------------
def split_symbol_assertions(out: str):
    """`q: 3, r: 1` -> [("q","3"),("r","1")], but `a: [1, 2]` -> [("a","[1, 2]")].

    Only a `name:` at the very start followed by more top-level `name:` parts
    (outside brackets) splits; a bracketed value is one value, commas, and all.
    """
    if not re.match(r"^[A-Za-z_]\w*:\s", out):
        return []
    parts, depth, cur = [], 0, ""
    in_str = None       # the quote character we are inside, if any
    for ch in out:
        if in_str is not None:
            # a comma inside a string is data, not a separator
            cur += ch
            if ch == in_str and not cur.endswith("\\" + in_str):
                in_str = None
            continue
        if ch in "\"'":
            in_str = ch
            cur += ch
            continue
        if ch in "[{(":
            depth += 1
        elif ch in "]})":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
            continue
        cur += ch
    parts.append(cur)
    res = []
    for part in parts:
        m = re.match(r"^\s*([A-Za-z_]\w*):\s?(.*)$", part, re.S)
        if not m:
            return []
        res.append((m.group(1), m.group(2)))
    return res


INLINE = re.compile(r"^(?P<code>.*?\S)(?P<gap>\s+);\s(?P<out>.*)$")


def inline_output(line: str):
    """`print add 1 2      ; 3` - trailing comment that IS the expected output.

    Upstream writes these for almost every example.  The `;` must be preceded
    by at least two spaces so that a `;`-comment of its own is not mistaken
    for output.
    """
    m = INLINE.match(line)
    if not m:
        return None
    code, out = m.group("code"), m.group("out")
    if len(m.group("gap")) < 2:
        return None
    if code.lstrip().startswith(";"):
        return None
    return code, out.rstrip()


def steps_for(snippet: str):
    """Return ('value', [(code, expected)...]) or ('stdout', (code, expected))."""
    # hoist trailing `code   ; output` pairs into `print`-less expectations
    hoisted = []
    for line in snippet.split("\n"):
        pair = inline_output(line)
        if pair and not line.strip().startswith(("$>", "; >")):
            hoisted.append(("__INLINE__", pair))
        else:
            hoisted.append(("__RAW__", line))

    if any(k == "__INLINE__" for k, _ in hoisted):
        steps = []
        pending = []
        for kind, payload in hoisted:
            if kind == "__INLINE__":
                code, out = payload
                full = "\n".join(pending + [code])
                # `sign 5   ; => 1` - the expectation is a REPL echo, not stdout
                arrow = re.match(r"^=>\s?(.*)$", out)
                if arrow:
                    steps.append((full, arrow.group(1), "value"))
                    pending = []
                    continue
                pairs = split_symbol_assertions(out)
                if pairs and not code.lstrip().startswith("print"):
                    # `a: 4 / add 'a 1   ; a: 5` - in-place symbol assertion
                    for sym_name, sym_val in pairs:
                        steps.append((full, sym_val.strip(), "symbol", sym_name))
                elif re.match(r"^print(s)?\s", code.lstrip()):
                    # `print add 1 2   ; 3` - the comment is what it prints
                    steps.append((full, out, "stdout"))
                else:
                    # `clamp 2 1..3   ; 2` - a REPL echo of the value
                    steps.append((full, out, "value"))
                pending = []
            else:
                if payload.strip().startswith(";"):
                    continue          # plain comment inside the snippet
                pending.append(payload)
        return ("value", steps) if steps else None

    lines = snippet.split("\n")
    value_steps = []   # (code, expected)
    out_pairs = []     # (comment-line index, text)
    pending = []
    i = 0
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()

        m = ARROW.match(s)
        if m:
            val = m.group(1).strip()
            if not val:  # value continues on the following non-comment lines
                j, body = i + 1, []
                while j < len(lines) and lines[j].strip() \
                        and not lines[j].strip().startswith(";"):
                    body.append(lines[j].strip())
                    j += 1
                val, i = "\n".join(body), j
            else:
                i += 1
            code = "\n".join(pending)
            if re.match(r"^print(s)?\s", code.lstrip().split("\n")[-1].lstrip() if code.strip() else ""):
                # `print numerator 10` then `; => 10`: the arrow documents
                # stdout of a print, not a pushed value
                value_steps.append((code, val, "stdout"))
            else:
                value_steps.append((code, val))
            pending = []
            continue

        if s.startswith("$>"):
            code = s[2:].strip()
            body, j = [], i + 1
            while j < len(lines) and lines[j].strip() \
                    and not lines[j].strip().startswith((";", "$>")):
                body.append(lines[j].rstrip())
                j += 1
            value_steps.append((( "\n".join(pending + [code]) ),
                                "\n".join(body)))
            pending = []
            i = j
            continue

        if s.startswith(";"):
            # a comment block right after a `print` is that print's output
            if pending and re.search(r"\bprints?\b", pending[-1]):
                # the documented output keeps its *leading* spaces (that is
                # exactly what `indent` documents); only drop one space after
                # the `;` that upstream writes for readability
                body, j = [s[1:][1:] if s[1:2] == " " else s[1:]], i + 1
                while j < len(lines) and lines[j].strip().startswith(";") \
                        and not ARROW.match(lines[j].strip()):
                    nxt = lines[j].strip()[1:]
                    body.append(nxt[1:] if nxt[:1] == " " else nxt)
                    j += 1
                out_pairs.append((len(value_steps), "\n".join(body)))
                pending = []
                i = j
                continue
            i += 1
            continue

        pending.append(raw)
        i += 1

    if value_steps:
        return ("value", value_steps)
    if out_pairs:
        return ("stdout", ("\n".join(lines).strip(),
                           "\n".join(p[1] for p in out_pairs)))
    return None


def split_snippets(example: str):
    out, cur = [], []
    for line in example.split("\n"):
        if SEP.match(line):
            out.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    out.append("\n".join(cur))
    return [s for s in out if s.strip()]


# --------------------------------------------------------------------------
# driver
# --------------------------------------------------------------------------
def module_builtin_names(upstream: str, modules):
    names = set()
    for module in modules:
        path = os.path.join(upstream, "src", "library", module + ".nim")
        src = open(path, encoding="utf-8").read()
        names |= set(re.findall(r'^\s*builtin\s+"([^"]+)"', src, re.M))
    return names


def collect(upstream, modules):
    from arturo import Interpreter

    wanted = module_builtin_names(upstream, modules)
    it = Interpreter()
    batches = {}   # (name, idx, si) -> {"mode", "steps"}
    for name, fn in sorted(it.library.items()):
        if name not in wanted:
            continue
        for idx, ex in enumerate((fn.doc or {}).get("example") or []):
            if not isinstance(ex, str):
                continue
            for si, snip in enumerate(split_snippets(ex)):
                parsed = steps_for(snip)
                if not parsed:
                    continue
                mode, data = parsed
                if mode in ("value", "symbol"):
                    steps = []
                    for t in data:
                        if not t[0].strip():
                            continue
                        step = {"mode": (t[2] if len(t) > 2 else "value"),
                                "code": t[0], "expected": t[1]}
                        if len(t) > 3:
                            step["symbol"] = t[3]
                        steps.append(step)
                else:
                    code, expected = data
                    steps = [{"mode": "stdout", "code": code,
                              "expected": expected}]
                if steps:
                    batches[(name, idx, si)] = steps
    return batches


def run_batch(steps, timeout=90):
    scratch = tempfile.mkdtemp(prefix="pyart-assert-")
    try:
        env = dict(os.environ)
        env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
        proc = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--worker"],
            cwd=scratch, env=env, input=json.dumps(steps), text=True,
            capture_output=True, timeout=timeout)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    for line in reversed((proc.stdout or "").strip().splitlines()):
        if line.startswith("["):
            return json.loads(line)
    return [{"expected": s["expected"], "actual": None,
             "error": (proc.stderr or "worker produced no result")[-300:]}
            for s in steps]


NEG_NUM = re.compile(r"(?<![\w.])(-)(\d+(?:\.\d+)?)")


# Upstream documentation defects that make a *runnable* example's stated value
# wrong.  They are catalogued in docs/UPSTREAM_BUGS.md §7; the examples stay
# verbatim (a reader should see the defect in place), so the checker records
# them here instead of pretending the value matches.  `kind` decides how the
# comparison is relaxed:
#   "float"   - the documented digits are an older/shorter form of the value
#   "inf"     - `inf`/`-inf` documented where the binary prints `∞`
#   "value"   - the documented value is simply not what the implementation
#               computes (see the section named in the note)
DOC_DEFECTS = {
    # §7d: shortened float literals (53 values, all trig/exp/hypot examples)
    "acos": "float", "acosh": "float", "acsec": "float", "acsech": "float",
    "actan": "float", "actanh": "float", "asec": "float", "asech": "float",
    "asin": "float", "asinh": "float", "atan": "float", "atanh": "float",
    "cos": "float", "cosh": "float", "csc": "float", "csech": "float",
    "csec": "float", "ctan": "float", "ctanh": "float", "exp": "float",
    "hypot": "float", "ln": "float", "log": "float", "sec": "float",
    "sech": "float", "sin": "float", "sinh": "float", "sqrt": "float",
    "tan": "float", "tanh": "float",
    # §7a: acsech calls arccsch upstream; §7e: sin's complex example is sech's
    "gamma": ("value", "float"),
    # §7c: `inf` / `-inf` documented, the binary prints `∞` / `neg ∞`
    "csc": ("inf", "float"), "csec": ("inf", "float"),
    "csch": ("inf", "float"), "csech": ("inf", "float"),
    "ctan": ("inf", "float"), "ctanh": ("inf", "float"),
    "sec": ("inf", "float"), "sech": ("inf", "float"),
    "sinh": ("inf", "float"), "cosh": ("inf", "float"),
    "tanh": ("inf", "float"), "coth": ("inf", "float"),
    "asech": ("inf", "float"), "acsech": ("inf", "float"),
    "atanh": ("inf", "float"), "actanh": ("inf", "float"),
    "ln": ("inf", "float"), "log": ("inf", "float"),
    "reciprocal": ("inf", "float"),
    "jaro": "float", "jaroWinkler": "float", "levenshtein": "float",
    # §7b: hash digests are stale (golden .res disagrees with the doc comment)
    "hash": "value",
    # §7h: a tab documented as three spaces
    "unescape": "value",
}


def _trailing_space_only(exp, act):
    """`print <block>` writes a space after *every* item, including the last
    (`tests/unittests/blocks.constant.res`: `1 2 3 4 `).  The docs omit it."""
    return act == exp + " "


def _unquote_block(exp):
    """`["a" "b"]` -> `[a b]`: `to :string` of a block leaves strings bare."""
    if not (exp.startswith("[") and exp.endswith("]")):
        return None
    return "[" + re.sub(r'"([^"]*)"', r"\1", exp[1:-1]) + "]"


def _symbol_echo(exp, act):
    """`; str: "hello"` documents the *value* a symbol holds after in-place."""
    m = re.match(r"^([A-Za-z_]\w*):\s?(.*)$", exp)
    return bool(m) and m.group(2).strip() == act


def _known_defect(exp, act, kind):
    """Is this difference one of the catalogued upstream doc defects?"""
    if not exp:
        return False
    if isinstance(kind, (list, tuple)):
        return any(_known_defect(exp, act, k) for k in kind)
    if kind == "inf":
        def canon(t):
            # the binary prints `∞` and `neg ∞`; the docs write `inf`/`-inf`
            return (t.replace("-inf", "∞").replace("inf", "∞")
                     .replace("neg ∞", "∞").replace("-∞", "∞"))
        return canon(exp) == canon(act)
    if kind == "value":
        return True          # documented value simply is not what runs
    # "float": same number, different spelling/precision
    # multi-line outputs (e.g. `hypot` prints two values): compare linewise
    if "\n" in exp and "\n" in act:
        el, al = exp.split("\n"), act.split("\n")
        return len(el) == len(al) and all(
            _known_defect(a, b, "float") for a, b in zip(el, al))
    try:
        if _is_floatish(exp) and _is_floatish(act):
            return abs(float(exp) - float(act)) <= max(
                1e-12, abs(float(exp)) * 1e-14)
    except (ValueError, TypeError):
        pass
    # complex pair: compare component-wise
    def parts(t):
        m = re.match(r"^(-?[\d.eE+-]+)([+-][\d.eE+-]+)i$", t.strip())
        if not m:
            return None
        return float(m.group(1)), float(m.group(2))

    pe, pa = parts(exp), parts(act)
    if pe and pa:
        return all(abs(x - y) <= max(1e-12, abs(x) * 1e-14)
                   for x, y in zip(pe, pa))
    return False


def _is_floatish(t):
    try:
        float(t)
        return True
    except ValueError:
        return False


def _norm(text):
    """Normalise a documented value so it is comparable with `codify`.

    Upstream codifies negative numbers with the `neg` prefix
    (`values/printable.nim`: `negated($n)` -> `neg 3`) while the docs just
    write `-3`.  Both spellings mean the same value here, so the documented
    one is rewritten the same way.  No other rewriting: `11084.0`day` vs
    `11084 day` stays a real difference.
    """
    if text is None:
        return None
    text = str(text)
    # Arturo accepts ',' as a block separator, so docs sometimes write
    # `[1, 2]` where codify emits `[1 2]`: the values are identical.
    text = re.sub(r",\s+(?=[^\n]*\])", " ", text)
    text = re.sub(r"\[\s*([^\[\]]*?)\s*\]", lambda m: "[" + m.group(1) + "]",
                  text)
    text = text.replace("infinity", "inf")
    text = NEG_NUM.sub(r"neg \2", text)
    # Do NOT strip trailing spaces: `pad.right "good" 10` is documented as
    # `"good      "`, and the padding *is* the value.  Only drop blank lines.
    lines = str(text).replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(lines)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--worker" in argv:
        print(json.dumps(_worker(json.loads(sys.stdin.read()))))
        return 0

    upstream = os.environ.get("ARTURO_UPSTREAM", "/tmp/au")
    if "--upstream" in argv:
        i = argv.index("--upstream")
        upstream = argv[i + 1]
        del argv[i:i + 2]
    if "--all-modules" in argv:
        argv.remove("--all-modules")
        argv = sorted(f[:-4] for f in
                      os.listdir(os.path.join(upstream, "src", "library"))
                      if f.endswith(".nim"))
    if not argv:
        print("usage: example_assertions.py [--upstream DIR] Module [Module ...]")
        return 2

    batches = collect(upstream, argv)
    total = ok = errors = explained = notation = 0
    bad = []
    for (name, idx, si), steps in sorted(batches.items()):
        for n, res in enumerate(run_batch(steps)):
            total += 1
            exp, act = _norm(res.get("expected")), _norm(res.get("actual"))
            defect = DOC_DEFECTS.get(name)
            if res.get("error"):
                errors += 1
                bad.append((name, idx, si, n, exp, "ERROR " + res["error"]))
            elif exp == act:
                ok += 1
            elif exp and act is not None and (
                    # a quoted echo (`; => "hexxo"`) vs `to :string` output
                    (exp.startswith('"') and exp.strip('"') == act)
                    # a quoted *block* echo (`; => ["a" "b"]`) vs `to :string`
                    # of the block, which drops the quotes on strings
                    or _unquote_block(exp) == act
                    # a char echo (`; => 'a'`)
                    or (re.fullmatch(r"'.'", exp) and exp.strip("'") == act)
                    # an in-place echo (`; str: "hello"`)
                    or _symbol_echo(exp, act)
                    # `print <block>` documents without the trailing space
                    or _trailing_space_only(exp, act)):
                notation += 1
            elif exp.lstrip('"').startswith('checks if today is a'):
                # a prose placeholder, not a value at all
                notation += 1
            elif defect and _known_defect(exp, act, defect):
                explained += 1
            else:
                bad.append((name, idx, si, n, exp, act))

    for name, idx, si, n, exp, act in bad:
        print(f"MISMATCH {name}[{idx}]#{si}.{n}")
        print(f"    expected: {exp!r}")
        print(f"    actual:   {act!r}")
    print(f" {explained} differ only by a catalogued upstream doc defect "
          f"(docs/UPSTREAM_BUGS.md 7)")
    print(f" {notation} are documentation *notation* (quoted echo / in-place "
          f"echo / prose placeholder), not values")
    print(f"\n{ok}/{total} documented values match "
          f"({len(batches)} snippets, "
          f"{len({b[0] for b in bad})} builtins affected, {errors} errored)")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
