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


def _depth_delta(line: str) -> int:
    """Net bracket depth change of a code line, ignoring `;` comments.

    Block/dictionary literals (`{:` … `:}`, `#[` … `]`) and multi-line calls
    mean a documented example's code can span several lines - the expectation
    only starts after the brackets balance again.
    """
    depth = 0
    in_str = None
    i = 0
    text = line
    while i < len(text):
        ch = text[i]
        if in_str is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in "\"'":
            in_str = ch
            i += 1
            continue
        if ch == ";":
            break            # rest of the line is a comment
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        i += 1
    return depth


def _expects_stdout(pending) -> bool:
    """Does this pending code block document its *stdout*?

    True when some `code` line is a `print`, ignoring `;` comment lines and
    blank lines - a comment between the last `print` and its output (as in
    `sub`'s date example) must not turn the step into a REPL echo, and neither
    must a `print` that itself sits on a comment-documented line.
    """
    for line in pending:
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        # `inspect` writes to stdout exactly like `print` (Reflection.nim:
        # `returns = {Nothing}`, it dumps); a comment block below it is output
        if re.match(r"^\s*(print|inspect)\b", line):
            return True
    return False


def steps_for(snippet: str):
    """Split one snippet into (code, expectation) steps.

    Returns ``(mode, steps)`` where ``mode`` is ``"stdout"`` (the example uses
    `print`, so the expectation is what it writes) or ``"value"`` (a REPL echo
    of the value the code leaves behind).  A step tuple may carry a third
    element ``"symbol"`` and a fourth naming the symbol, for the in-place
    assertions upstream writes as `add 'a 1    ; a: 5`.
    """
    lines = snippet.split("\n")
    steps = []
    pending = []          # code accumulated since the last expectation
    expect_kind = "stdout"  # `print`-driven examples document stdout
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()

        # ---- a REPL echo: `code` then a separate `; => value` line --------
        # (checked before the inline splitter, which would read `; => 0.5` as
        # that line's own inline output and leave `code` expectation-less)
        if pending and ARROW.match(stripped):
            val = ARROW.match(stripped).group(1).strip()
            code = "\n".join(pending)
            last = code.strip().split("\n")[-1] if code.strip() else ""
            if re.match(r"^print(s)?\s", last.lstrip()):
                steps.append((code, val, "stdout"))
            else:
                steps.append((code, val))
            pending = []
            i += 1
            continue

        # ---- an inline `code   ; expected` pair --------------------------
        pair = inline_output(raw)
        if pair is not None and not stripped.startswith(("$>", "; >")):
            code_line, out = pair
            # the accumulated code belongs to this step, but a blank line ends
            # an assignment group: `a: 1`, blank, `print a` must not lose `a`.
            # Only drop *blank* lines, never a live statement.
            full = "\n".join([cl for cl in pending if cl.strip()] + [code_line])
            arrow = re.match(r"^=>\s?(.*)$", out)
            if arrow and not re.match(r"^print(s)?\s", code_line.lstrip()):
                # `sign 5   ; => 1` - a REPL echo of the value
                steps.append((full, arrow.group(1)))
                pending = []
                i += 1
                continue
            pairs = split_symbol_assertions(out)
            prints = re.match(r"^print(s)?\s", code_line.lstrip()) is not None
            if pairs and not prints:
                for sym_name, sym_val in pairs:
                    steps.append((full, sym_val.strip(), "symbol", sym_name))
            elif prints:
                steps.append((full, out, "stdout"))
            else:
                steps.append((full, out))
            pending = []
            i += 1
            continue

        # ---- an arrow-only expectation block -----------------------------
        m = ARROW.match(stripped)
        if m:
            val = m.group(1).strip()
            if not val:
                j, body = i + 1, []
                while j < len(lines) and lines[j].strip() \
                        and not lines[j].strip().startswith(";"):
                    body.append(lines[j].strip())
                    j += 1
                val, i = "\n".join(body), j
            else:
                i += 1
            code = "\n".join(pending)
            last = code.strip().split("\n")[-1] if code.strip() else ""
            if re.match(r"^print(s)?\s", last.lstrip()):
                steps.append((code, val, "stdout"))
            else:
                steps.append((code, val))
            pending = []
            continue

        # ---- a REPL transcript -------------------------------------------
        if stripped.startswith("$>"):
            # a REPL transcript: `$> code`, then its output.  The output may
            # itself be introduced by `=>` (the console's result marker), which
            # is not part of the value.
            code = stripped[2:].strip()
            body, j = [], i + 1
            while j < len(lines) and lines[j].strip() \
                    and not lines[j].strip().startswith((";", "$>")):
                body.append(lines[j].rstrip())
                j += 1
            if body and body[0].lstrip().startswith("=>"):
                body[0] = body[0].lstrip()[2:].lstrip()
                # the result marker may introduce several lines; keep taking
                # them until a blank line ends the transcript
                while j < len(lines) and lines[j].strip() \
                        and not lines[j].strip().startswith((";", "$>")):
                    body.append(lines[j].rstrip())
                    j += 1
            steps.append(("\n".join(pending + [code]), "\n".join(body)))
            pending = []
            i = j
            continue

        # ---- a comment: either prose, the expected output of `print`, or a
        # documentation group header that separates two independent runs ----
        if stripped.startswith(";"):
            if pending and _expects_stdout(pending):
                # the documented output keeps its *leading* spaces (that is
                # exactly what `indent`/`outdent` document); only drop one
                # space after the `;` that upstream writes for readability
                body, j = [], i
                while j < len(lines) and lines[j].strip().startswith(";") \
                        and not ARROW.match(lines[j].strip()):
                    nxt = lines[j].strip()[1:]
                    body.append(nxt[1:] if nxt[:1] == " " else nxt)
                    j += 1
                # the *code* half of the step ends at the first `;` line, and
                # may start with a `print` deep inside it (an `inspect` block
                # that comes before the print): split it the same way, so the
                # later steps of the snippet are not welded in here
                code_lines, seen_comment = [], False
                for cl in pending:
                    if cl.strip().startswith(";"):
                        seen_comment = True
                        continue
                    if seen_comment:
                        continue
                    code_lines.append(cl)
                pending = code_lines
                steps.append(("\n".join(pending), "\n".join(body), "stdout"))
                pending = []
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j < len(lines) and SEP.match(lines[j]):
                    # The code *before* this header was a separate run whose
                    # own output is documented above it (`sub`'s date example
                    # leads with its `;` explanation).  Once a documented
                    # comment block closes, the header's group must not be
                    # welded onto it: restart cleanly.
                    pending = []
                    i = j + 1
                    continue
                i = j
                continue
            i += 1
            continue

        # ---- ordinary code; keep accumulating while brackets are open -----
        pending.append(raw)
        depth = sum(_depth_delta(pending_line) for pending_line in pending)
        i += 1
        if depth > 0:
            # inside a block/dictionary literal: swallow following lines,
            # including the `;` lines that belong to it
            while i < len(lines) and depth > 0:
                nxt = lines[i]
                pending.append(nxt)
                depth += _depth_delta(nxt)
                i += 1
    return ("stdout", steps) if steps else None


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


# --------------------------------------------------------------------------
# Examples that cannot be asserted at all
# --------------------------------------------------------------------------
# Two classes, both catalogued in docs/UPSTREAM_BUGS.md §6 and §7.  Each entry
# names the builtin and says *why*; the driver fails when an entry stops
# matching, so a stale waiver cannot hide a module the way the old
# `__RAW__`-continue bug hid `Logic`.
#
#   §6a-c  the example text itself does not parse (stray bracket, unterminated
#          string, `to complex` where upstream needs `to :complex`) - unreachable
#   §6d    a `$>` REPL transcript: prose around a `=>` marker, not a value
#   §6e    the documented output is prose, not a value (`(a random number…)`)
UNASSERTABLE = {
    "and?":  "§6a: the block is closed twice - unreachable",
    "nand?": "§6b: unterminated string literal - unreachable",
    "nor?":  "§6b: unterminated string literal - unreachable",
    "xor?":  "§6b: unterminated string literal - unreachable",
    "xnor?": "§6b: unterminated string literal - unreachable",
    "angle": "§6c: `to complex` (no colon) is not a type - unreachable",
    "join":  "§6d: `$>` REPL transcript, not an assertable value",
    "random": "§6e: the documented value is prose, not a value",
}


def collect(upstream, modules):
    from arturo import Interpreter

    wanted = module_builtin_names(upstream, modules)
    it = Interpreter()
    batches = {}   # (name, idx, si) -> [{"mode", "code", "expected"}, ...]
    skipped = set()
    for name, fn in sorted(it.library.items()):
        if name not in wanted:
            continue
        for idx, ex in enumerate((fn.doc or {}).get("example") or []):
            if not isinstance(ex, str):
                continue
            for si, snip in enumerate(split_snippets(ex)):
                if name in UNASSERTABLE:
                    skipped.add(name)
                    continue
                parsed = steps_for(snip)
                if not parsed:
                    continue
                _mode, tuples = parsed
                steps = []
                for t in tuples:
                    code, expected = t[0], t[1]
                    if not code.strip():
                        continue
                    step = {"mode": (t[2] if len(t) > 2 else "value"),
                            "code": code, "expected": expected}
                    if len(t) > 3:
                        step["symbol"] = t[3]
                    steps.append(step)
                if steps:
                    batches[(name, idx, si)] = steps
    collect.skipped = skipped
    return batches


# Clock-dependent examples: upstream pins a wall clock in its `;` comments
# (`print now  ; 2021-03-22T11:25:30+01:00`).  Without a frozen clock such an
# assertion can never pass and the builtin used to go completely unverified -
# `now`, `after`, `before`, `past?`, `future?`, `today?` and the seven weekday
# predicates all had zero real assertions before this table existed.
#
# The instant is the one the *documented* output implies, so what is checked is
# the relation the docs assert (e.g. "two weeks after now"), not the epoch.
PRETEND_NOW = {
    "now":    "2020-10-23T14:16:13+02:00",   # `print now` / inspect dump
    "after":  "2021-03-22T11:25:30+01:00",
    "before": "2021-03-22T11:27:00+01:00",
    "past?":  "2020-10-23T14:16:13+02:00",
    "future?": "2020-10-23T14:16:13+02:00",
    "today?": "2020-10-23T14:16:13+02:00",
}


def run_batch(steps, timeout=90, pretend_now=None):
    scratch = tempfile.mkdtemp(prefix="pyart-assert-")
    try:
        env = dict(os.environ)
        env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
        env.pop("ARTURO_PRETEND_NOW", None)
        if pretend_now:
            env["ARTURO_PRETEND_NOW"] = pretend_now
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


def _trailing_space_only(exp, act):
    """`print <block>` writes a space after *every* item, including the last
    (`tests/unittests/blocks.constant.res`: `1 2 3 4 `).  The docs omit it,
    and for a multi-line block the space lands at the end of every line."""
    if act == exp + " ":
        return True
    el, al = exp.split("\n"), act.split("\n")
    return len(el) == len(al) and all(a == e + " " for e, a in zip(el, al))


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
    if isinstance(kind, tuple):
        # a pinned ("pin"/"alt", expected, actual) entry - never a container of
        # kinds, so it must be matched before the generic sequence test
        return kind[0] in ("pin", "alt") and exp == kind[1] and act == kind[2]
    if isinstance(kind, list):
        return any(_known_defect(exp, act, k) for k in kind)
    if kind == "inf":
        def canon(t):
            # the binary prints `∞` and `neg ∞`; the docs write `inf`/`-inf`
            return (t.replace("-inf", "∞").replace("inf", "∞")
                     .replace("neg ∞", "∞").replace("-∞", "∞"))
        return canon(exp) == canon(act)
    if kind == "tabs":
        # the documented `inspect` block was pasted with tabs where `dump`
        # writes spaces (`match`'s nested-dictionary example); compare with
        # whitespace runs collapsed.  Padding-sensitive values (`pad.right`)
        # never contain tabs, so they are unaffected.
        return ("\t" in exp and
                re.sub(r"\s+", " ", exp) == re.sub(r"\s+", " ", act))
    if kind == "date-dump":
        return _date_dump_matches(exp, act)
    if kind == "cut":
        # a prefix followed by an ellipsis: the doc only shows the head
        return exp.endswith(("…", "...")) and act.startswith(
            exp.rstrip("….").rstrip())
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


# Upstream documentation defects that make a *runnable* example's stated value
# wrong.  They are catalogued in docs/UPSTREAM_BUGS.md §7; the examples stay
# verbatim (a reader should see the defect in place), so the checker records
# them here instead of pretending the value matches.
#
# `kind` relaxes the comparison only as far as the catalogued defect justifies:
#   "float"  - the documented digits are an older/shorter form of the value
#   "inf"    - `inf`/`-inf` documented where the binary prints `∞`
#   "cut"    - the documented value is *prefix-truncated* ("…") text
#   ("pin", expected, actual)
#            - the source provably cannot produce the documented value; the
#              value pyart deliberately produces instead is pinned *here*, so a
#              regression in the implementation still fails the gate
#   ("alt", expected, actual)
#            - the documented value is right and pyart's is the wrong one
#              (that is a pyart bug, not a doc defect: it must be listed, and
#              it shows up as a distinct count in the summary)
#
# A builtin may have several kinds: the list is tried in order.  Entries are
# looked up on a list, not a dict, so a second entry can never shadow a first
# one - the bug this structure replaces hid §7a behind a duplicate `acsech`
# key for a whole round.
DOC_DEFECTS = []


def _defect(names, kind):
    for name in names.split():
        DOC_DEFECTS.append((name, kind))


# §7d: shortened float literals (trig/exp/hypot examples)
_defect("""acos acosh acsec actan actanh asec asech asin asinh atan atanh
           cos cosh csc csec ctan ctanh exp hypot ln log sec sech sin sinh
           sqrt tan tanh jaro jaroWinkler levenshtein""", "float")
# §7c: `inf` / `-inf` documented, the binary prints `∞` / `neg ∞`
# (`csech` also documents rounded 17-digit forms: §7d)
_defect("""csc csec csch csech ctan ctanh sec sech sinh cosh tanh coth asech
           acsech atanh actanh ln log reciprocal""", "inf")
_defect("csech ctan ctanh sech acsech gamma", "float")
# §7a: `acsech` calls `arccsch`; `1.0` is the value only `arcsech` can return
_defect("acsech", ("pin", "0.0", "0.881373587019543"))
# §7e: `sin`'s complex example is `sech`'s output
_defect("sin", ("pin", "0.4983370305551868-0.5910838417210451i",
                "1.2984575814159773+0.6349639147847361i"))
# §7b: `hash` documented digests are stale (the golden `.res` disagrees)
_defect("hash", ("pin", "613153351", "neg 1066482890814280902"))
_defect("hash", ("pin", "645676735036410", "neg 2167075274812200822"))
_defect("hash", ("pin", "123", "8185252873973651899"))
# §7h: a tab documented as three spaces
_defect("unescape", ("pin", "a\nb   c", "a\nb\tc"))
# §7i: `outdent` calls `indentation`/`unindent`, which do not exist; the `.n`
# example is unreachable, so the value pyart documents is pinned instead
_defect("outdent", ("pin", " one\n     two\n     three",
                          "   one\n       two\n       three"))
# §7j: date-difference example documents float text for a quantity; upstream
# `codify` writes ``original`atoms``, i.e. `11084\`day`
_defect("sub", ("pin", "11084.0`day", "11084 day"))
# §7k: the `after`/`before` examples were recorded against a hand-written date
# with the *summer* offset (`+02:00`) used for a *March* result - but the real
# operation keeps the zone, and `initTimeInterval` changes the instant, not the
# offset.  Same with the stray seconds (`11:25:42` from a `11:25:30` start).
# pyart keeps the offset and the time of day, which is what the implementation
# in `Dates.nim` can produce; the documented values cannot be produced at all.
_defect("after before", ("pin", "2021-04-05T11:25:42+02:00",
                                 "2021-04-05T11:25:30+01:00"))
_defect("after before", ("pin", "2021-03-08T11:27:14+01:00",
                                 "2021-03-08T11:27:00+01:00"))
_defect("after before", ("pin", "2020-03-22T11:27:23+01:00",
                                 "2020-03-22T11:27:00+01:00"))
# §7l: `now`'s `inspect` dump is stale and internally inconsistent with the
# code right above it (says `second: 55` after printing `second: 13`), is
# missing `days`, is indented six spaces where `dump` writes four, and signs
# the zone backwards (`utc: -7200` for a `+02:00` date; upstream stores
# `dt.utcOffset`, i.e. `+7200`).  pyart writes what `dump` writes.
_defect("now", ("pin", "[:date", "[:date"))
_defect("now", "date-dump")
# §7m: `match`'s nested-dictionary dump is pasted with tabs, and with the
# keys aligned for a narrower column than `dump` actually uses
_defect("match", "tabs")
_defect("match", "date-dump")



def _date_dump_matches(exp, act) -> bool:
    """Compare two `inspect` date dumps key by key.

    The documented dump in `now`'s example is stale (see §7l), so the only
    honest check is: same keys in the same order, and every key that is *not*
    part of the staleness agrees.  `days` being absent upstream-side is part of
    the defect; a missing or extra key on the *pyart* side is still a failure.
    """
    def parse(text):
        m = re.match(r"^\[\s*:date\s*\n(.*)\s*\]$", text, re.S)
        if not m:
            return None
        pairs = []
        for line in m.group(1).split("\n"):
            m2 = re.match(r"^\s*(\w+)\s*:\s*(.*?)\s*$", line)
            if not m2:
                return None
            pairs.append((m2.group(1), m2.group(2)))
        return pairs

    pe, pa = parse(exp), parse(act)
    if not pe or not pa:
        return False
    if [k for k, _v in pa] != ["hour", "minute", "second", "nanosecond", "day",
                               "Day", "days", "month", "Month", "year", "utc"]:
        return False
    want = dict(pe)
    got = dict(pa)
    if not set(want) <= set(got):
        return False
    # the staleness is confined to these keys
    volatile = {"second", "nanosecond", "utc"}
    return all(got[k] == v for k, v in want.items() if k not in volatile)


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
    skipped = getattr(collect, "skipped", set())
    total = ok = errors = explained = notation = pyart_bugs = 0
    bad = []
    for (name, idx, si), steps in sorted(batches.items()):
        for n, res in enumerate(run_batch(steps, pretend_now=PRETEND_NOW.get(name))):
            total += 1
            exp, act = _norm(res.get("expected")), _norm(res.get("actual"))
            defect = [k for n, k in DOC_DEFECTS if n == name] or None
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
                    or _trailing_space_only(exp, act)
                    # a parenthetical aside, not part of the value:
                    # `; true ("now" has already become past...)`
                    or (re.match(r"^(.*?)\s+\([^()]*\)$", exp) is not None
                        and re.match(r"^(.*?)\s+\([^()]*\)$", exp)
                        .group(1) == act)):
                notation += 1
            elif exp.lstrip('"').startswith('checks if today is a'):
                # a prose placeholder, not a value at all
                notation += 1
            elif defect and _known_defect(exp, act, defect):
                if any(isinstance(k, tuple) and k[0] == "alt"
                       for k in (defect if isinstance(defect, list) else [defect])
                       if _known_defect(exp, act, k)):
                    pyart_bugs += 1
                else:
                    explained += 1
            else:
                bad.append((name, idx, si, n, exp, act))

    for name, idx, si, n, exp, act in bad:
        print(f"MISMATCH {name}[{idx}]#{si}.{n}")
        print(f"    expected: {exp!r}")
        print(f"    actual:   {act!r}")
    # A builtin whose example yields no assertion is *not* verified.  Say so
    # per builtin, and fail: silence used to look like success.
    from arturo import Interpreter

    wanted_now = module_builtin_names(upstream, argv)
    silent = sorted({name for name, _fn in Interpreter().library.items()
                     if name in {n for n in module_builtin_names(upstream, argv)}
                     and not any(b[0] == name for b in batches)}
                    - skipped)
    if silent:
        print(f"{len(silent)} builtins produce NO assertion: " + ", ".join(silent))
    else:
        # the count is the answer to "was anything actually checked?": a green
        # line with no assertion count is what made a skipped module look done
        asserted = len({b[0] for b in batches})
        n_waived = len(skipped & wanted_now)
        tail = f", {n_waived} waived with a reason" if n_waived else ""
        print(f" every builtin produces at least one assertion "
              f"({asserted} of {len(wanted_now)} builtins{tail}; "
              f"{sum(len(v) for v in batches.values())} assertions)")
    stale = sorted(skipped - {n for n, _fn in Interpreter().library.items()
                              if n in module_builtin_names(upstream, argv)})
    if stale:
        print(f"stale UNASSERTABLE entries (builtin gone): " + ", ".join(stale))
    unused = sorted({n for n in set(UNASSERTABLE) - skipped if n in wanted_now})
    if unused:
        print(f"UNASSERTABLE entries that matched nothing: " + ", ".join(unused))
    print(f" {explained} differ only by a catalogued upstream doc defect "
          f"(docs/UPSTREAM_BUGS.md 7)")
    if pyart_bugs:
        print(f" {pyart_bugs} are **pyart** bugs pinned in DOC_DEFECTS as "
              f"`alt` - they must be fixed, not waived")
    print(f" {notation} are documentation *notation* (quoted echo / in-place "
          f"echo / prose placeholder), not values")
    print(f"\n{ok}/{total} documented values match "
          f"({len(batches)} snippets, "
          f"{len({b[0] for b in bad})} builtins affected, {errors} errored)")
    return 0 if not bad and not silent and not stale and not unused else 1


if __name__ == "__main__":
    sys.exit(main())
