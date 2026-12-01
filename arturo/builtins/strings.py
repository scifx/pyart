"""
strings.py - string functions, including ``~"..."`` template rendering.
"""
from __future__ import annotations

import re as _re
import unicodedata
from typing import List

from .. import values as V
from ..py import pyword
from ..evaluator import ArturoError, MISSING
from . import *
from . import (VOID, attr, attr_true, fail, impl, inplace, is_num, num_result,
               seq_of, to_int, to_number)


def _str(value: V.Value) -> str:
    return V.to_string(value)


@impl("upper")
def _upper(ev, args):
    value = args[0]
    if value.kind == "char":
        return V.Char(value.data.upper())
    return V.String(_str(value).upper())


@impl("lower")
def _lower(ev, args):
    value = args[0]
    if value.kind == "char":
        return V.Char(value.data.lower())
    return V.String(_str(value).lower())


@impl("capitalize")
def _capitalize(ev, args):
    value = args[0]
    text = _str(value)
    # ``capitalize`` upper-cases the first letter of every word and leaves the
    # rest of the text untouched (unless ``.preserve`` is not given... it is
    # always untouched in Arturo)
    return V.String(text[:1].upper() + text[1:])


@impl("strip")
def _strip(ev, args):
    text = _str(args[0])
    which = []
    if attr_true(ev, "start"):
        which.append("leading")
    if attr_true(ev, "end"):
        which.append("trailing")
    if attr_true(ev, "leading"):
        which.append("leading")
    if attr_true(ev, "trailing"):
        which.append("trailing")
    if not which:
        return V.String(text.strip())
    if "leading" in which and "trailing" in which:
        return V.String(text.strip())
    if "leading" in which:
        return V.String(text.lstrip())
    return V.String(text.rstrip())


@builtin("pad", arity=2, attrs=["center", "right"])
def _pad(ev, args):
    text, width = args[0], args[1]
    s = _str(text)
    n = to_int(width)
    # every attribute has to be popped, even when we return early: attributes
    # left on the stack would leak into the next call
    fill = attr(ev, "with", None)
    center = attr_true(ev, "center")
    right = attr_true(ev, "right")
    ch = _str(fill) if fill is not None else " "
    if len(s) >= n:
        return V.String(s)
    if center:
        total = n - len(s)
        left = total // 2
        return V.String(ch * left + s + ch * (total - left))
    if right:
        return V.String(s + ch * (n - len(s)))
    return V.String(ch * (n - len(s)) + s)


_TRUNC_WS = " \t\v\n\r\f\x1c\x1d\x1e"


def _truncate_preserve(runes, at, filler):
    i = at
    while i > 0 and runes[i] not in _TRUNC_WS:
        i -= 1
    i -= 1
    while i > 0 and runes[i] in _TRUNC_WS:
        i -= 1
    return "".join(runes[: i + 1]) + filler if i >= 0 else filler


@impl("truncate")
def _truncate(ev, args):
    setter = None
    raw = args[0]
    if isinstance(raw, (V.Literal, V.PathLiteral)):
        value, setter = inplace(ev, raw)
    elif raw.kind == "string":
        value = raw
    else:
        v, _ = inplace(ev, raw)
        value = v
    text = V.String(_str(value)).data if value.kind != "string" else value.data
    at = to_int(args[1])
    filler = attr(ev, "with", None)
    filler = filler.data if (filler is not None and filler.kind == "string") else "..."
    runes = list(text)
    if attr_true(ev, "preserve"):
        if len(runes) > at:
            text = _truncate_preserve(runes, at, filler)
    else:
        if len(runes) > at + len(filler):
            text = "".join(runes[: max(at, -1) + 1]) + filler
    result = V.String(text)
    if setter is not None:
        setter(result)
        return V.NOTHING
    return result


@impl("translate")
def _translate(ev, args):
    """Sequentially replace each (key, value) of a dictionary in order,
    mirroring upstream's ``multiReplace`` (later replacements apply to text
    produced by earlier ones)."""
    text, replacements = args
    setter = None
    if isinstance(text, (V.Literal, V.PathLiteral)):
        getter, setter = ev.inplace_target(text)
        text = getter()
        if text.kind == "string" and getattr(text, "frozen", False):
            text = V.String(text.data)
    elif text.kind == "string":
        text = V.String(text.data)
    else:
        text = V.String(_str(text))
    result = text.data
    for key, val in replacements.data.items():
        result = result.replace(str(key), _str(val))
    result = V.String(result)
    if setter is not None:
        setter(result)
    return result


@impl("replace")
def _replace(ev, args):
    text, what, replacement = args
    setter = None
    if isinstance(text, (V.Literal, V.PathLiteral)):
        getter, setter = ev.inplace_target(text)
        text = getter()
        if text.kind == "string" and getattr(text, "frozen", False):
            text = V.String(text.data)
    elif text.kind == "string":
        # a plain expression argument is never mutated in place
        text = V.String(text.data)

    if isinstance(what, V.Regex):
        count = 0
        if attr_true(ev, "once") or attr_true(ev, "first") or attr_true(ev, "firstOnly"):
            count = 1
        repl = _re.sub(r"\$(\d+)", lambda m: "\\" + m.group(1), _str(replacement))
        result = V.String(what.compiled.sub(repl, text.data, count=count))
    elif isinstance(text, V.Block):
        result = V.Block([replacement if V.same_value(item, what) else item
                          for item in text.data])
    else:
        result = V.String(text.data.replace(_str(what), _str(replacement)))
    if setter is not None:
        setter(result)
    return result


@impl("join")
def _join(ev, args):
    raw = args[0]
    with_ = attr(ev, "with", None)
    words = attr_true(ev, "words")
    lines = attr_true(ev, "lines")
    path_ = attr_true(ev, "path")

    setter = None
    if isinstance(raw, (V.Literal, V.PathLiteral)):
        value, setter = inplace(ev, raw)
    else:
        value, _ = inplace(ev, raw)

    if path_:
        import os

        sep = with_.data if with_ is not None else "/"
        result = V.String(sep.join(_str(x) for x in value.data))
    else:
        if with_ is not None:
            sep = with_.data if with_.kind == "string" else _str(with_)
        elif words:
            sep = " "
        elif lines:
            sep = "\n"
        else:
            sep = ""
        items = value.data if value.kind in ("block", "inline") else list(seq_of(value))
        result = V.String(sep.join(_str(x) for x in items))
    if setter is not None:
        setter(result)
        return V.NOTHING
    return result


@builtin("alphabet", arity=1)
def _alphabet(ev, args):
    text = _str(args[0])
    return V.Logical(text.isalpha())


@builtin("ascii?", arity=1)
def _ascii_q(ev, args):
    text = _str(args[0])
    return V.Logical(all(ord(c) < 128 for c in text))


@builtin("whitespace?", arity=1)
def _whitespace_q(ev, args):
    return V.Logical(_str(args[0]).isspace())


@builtin("prefix?", arity=2)
def _prefix_q(ev, args):
    text, prefix = _str(args[0]), _str(args[1])
    return V.Logical(text.startswith(prefix))


@builtin("suffix?", arity=2)
def _suffix_q(ev, args):
    text, suffix = _str(args[0]), _str(args[1])
    return V.Logical(text.endswith(suffix))


@pyword(name="startsWith")
def starts_with(text: V.Value, prefix: V.Value) -> bool:
    """check whether TEXT starts with PREFIX (pyart alias of `prefix?`)"""
    return V.to_string(text).startswith(V.to_string(prefix))


@pyword(name="endsWith")
def ends_with(text: V.Value, suffix: V.Value) -> bool:
    """check whether TEXT ends with SUFFIX (pyart alias of `suffix?`)"""
    return V.to_string(text).endswith(V.to_string(suffix))


def _align(a: str, b: str, filler: str = "-"):
    """Port of Arturo's levenshteinAlign (helpers/strings.nim)."""
    n, m = len(a), len(b)
    costs = [[0] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1):
        costs[0][j] = j
    for i in range(1, n + 1):
        costs[i][0] = i
        for j in range(1, m + 1):
            tmp = costs[i - 1][j - 1] + (0 if a[i - 1] == b[j - 1] else 1)
            costs[i][j] = min(1 + min(costs[i - 1][j], costs[i][j - 1]), tmp)
    i, j = n, m
    ap, bp = [], []
    while i != 0 and j != 0:
        tmp = costs[i - 1][j - 1] + (0 if a[i - 1] == b[j - 1] else 1)
        if costs[i][j] == tmp:
            i -= 1
            j -= 1
            ap.append(a[i])
            bp.append(b[j])
        elif costs[i][j] == 1 + costs[i - 1][j]:
            i -= 1
            ap.append(a[i])
            bp.append(filler)
        elif costs[i][j] == 1 + costs[i][j - 1]:
            j -= 1
            ap.append(filler)
            bp.append(b[j])
        else:
            break
    return "".join(reversed(ap)), "".join(reversed(bp))


def _levenshtein_myers(a: str, b: str) -> int:
    """Unit-cost edit distance, Myers' bit-parallel algorithm.

    The classic two-row DP costs ``len(a) * len(b)`` Python-level cell updates;
    this kernel runs ``len(a)`` iterations over big-int bit operations, which
    is the same answer roughly two orders of magnitude faster.
    """
    if len(a) < len(b):
        a, b = b, a
    m = len(b)
    if m == 0:
        return len(a)
    # Peq: for every character of the (shorter) pattern, the bitmask of its
    # positions
    peq = {}
    for i, ch in enumerate(b):
        peq[ch] = peq.get(ch, 0) | (1 << i)
    full = (1 << m) - 1
    pv = full           # positive vertical deltas
    mv = 0              # negative vertical deltas
    score = m
    last = 1 << (m - 1)
    for ch in a:
        eq = peq.get(ch, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph = mv | ~(xh | pv)
        mh = pv & xh
        if ph & last:
            score += 1
        elif mh & last:
            score -= 1
        ph = (ph << 1) | 1
        mh <<= 1
        pv = (mh | ~(xv | ph)) & full
        mv = (ph & xv) & full
    return score


@builtin("levenshtein", arity=2, attrs=["align", "ins", "del", "sub", "with"])
def _levenshtein(ev, args):
    a, b = _str(args[0]), _str(args[1])
    if attr_true(ev, "align"):
        filler = attr(ev, "with", None)
        filler = V.to_string(filler) if filler is not None else "-"
        first, second = _align(a, b, filler)
        return V.Block([V.String(first), V.String(second)])
    return V.Integer(_levenshtein_myers(a, b))


@builtin("jaro", arity=2)
def _jaro(ev, args):
    a, b = _str(args[0]), _str(args[1])
    if a == b:
        return V.Floating(1.0)
    if not a or not b:
        return V.Floating(0.0)
    window = max(len(a), len(b)) // 2 - 1
    a_matched = [False] * len(a)
    b_matched = [False] * len(b)
    matches = 0
    for i, ca in enumerate(a):
        for j in range(max(0, i - window), min(len(b), i + window + 1)):
            if not b_matched[j] and b[j] == ca:
                a_matched[i] = b_matched[j] = True
                matches += 1
                break
    if matches == 0:
        return V.Floating(0.0)
    t = 0
    k = 0
    for i, ca in enumerate(a):
        if a_matched[i]:
            while not b_matched[k]:
                k += 1
            if ca != b[k]:
                t += 1
            k += 1
    t //= 2
    return V.Floating((matches / len(a) + matches / len(b) + (matches - t) / matches) / 3)


def _padding(ev, default=" "):
    with_ = attr(ev, "with", None)
    if with_ is None:
        return default
    if isinstance(with_, V.Char):
        return with_.data
    return V.to_string(with_)


@impl("indent")
def _indent(ev, args):
    text = _str(args[0])
    padding = _padding(ev, " ")
    n = attr(ev, "n", None)
    reps = to_int(n) if n is not None else 4
    prefix = padding * max(reps, 0)
    return V.String("\n".join(prefix + line for line in text.split("\n")))


def _outdent_auto(text: str) -> str:
    """Remove the minimum shared *leading-space* indent; empty/blank
    lines keep their content and do not count towards the minimum."""
    lines = text.split("\n")
    counts = [len(l) - len(l.lstrip(" ")) for l in lines if l.strip()]
    common = min(counts) if counts else 0
    out = []
    for l in lines:
        available = len(l) - len(l.lstrip(" "))
        out.append(l[min(common, available):])
    return "\n".join(out)


@impl("outdent")
def _outdent(ev, args):
    text = _str(args[0])
    n = attr(ev, "n", None)
    if n is None:
        return V.String(_outdent_auto(text))
    padding = _padding(ev, " ")
    reps = max(to_int(n), 0)
    out = []
    for line in text.split("\n"):
        rest, count = line, 0
        while count < reps and padding and rest.startswith(padding):
            rest = rest[len(padding):]
            count += 1
        out.append(rest)
    return V.String("\n".join(out))


@builtin("wordwrap", arity=1)
def _wordwrap(ev, args):
    import textwrap

    text = _str(args[0])
    width = attr(ev, "at", None)
    w = to_int(width) if width is not None else 80
    return V.String(textwrap.fill(text, w))


def _regex_of(value):
    if isinstance(value, V.Regex):
        return value.compiled
    if isinstance(value, V.Char):
        return _re.compile(_re.escape(value.data))
    return _re.compile(V.to_string(value))


def _range_of(match, group=0):
    start, stop = match.span(group)
    return V.Range(start, stop - 1, 1)


@builtin("match", arity=2,
         attrs=["once", "count", "capture", "named", "bounds", "in", "full"])
def _match(ev, args):
    text = _str(args[0])
    pattern = _regex_of(args[1])
    window = attr(ev, "in", None)
    start, stop = 0, len(text)
    if window is not None and window.kind == "range":
        start = max(0, int(window.start))
        stop = min(len(text), int(window.stop) + 1)
        text = text[:stop]
    matches = list(pattern.finditer(text, start))
    if attr_true(ev, "once"):
        matches = matches[:1]
    if attr_true(ev, "count"):
        return V.Integer(len(matches))
    if attr_true(ev, "full"):
        f_matches, f_captures = [], []
        for m in matches:
            f_matches.append(V.Block([V.String(m.group(0)), _range_of(m)]))
            groups = m.groups()
            capts = [V.String(g) if g is not None else V.NULL for g in groups]
            cbounds = []
            for gi in range(1, len(groups) + 1):
                if m.span(gi) == (-1, -1):
                    cbounds.append(V.NULL)
                else:
                    cbounds.append(_range_of(m, gi))
            f_captures.append(V.Block([V.Block(capts), V.Block(cbounds)]))
        return V.Dictionary({"matches": V.Block(f_matches),
                             "captures": V.Block(f_captures)})
    if attr_true(ev, "bounds"):
        return V.Block([_range_of(m) for m in matches])
    if attr_true(ev, "capture"):
        named = attr_true(ev, "named")
        out = []
        for m in matches:
            groups = m.groups()
            if named:
                out.append(V.Dictionary({k: V.String(v or "") for k, v in m.groupdict().items()}))
            elif len(groups) > 1:
                out.append(V.Block([V.String(g or "") for g in groups]))
            elif groups:
                out.append(V.String(groups[0] or ""))
            else:
                out.append(V.String(m.group(0)))
        return V.Block(out)
    return V.Block([V.String(m.group(0)) for m in matches])


@builtin("match?", arity=2)
def _match_q(ev, args):
    text, pattern = _str(args[0]), args[1]
    compiled = pattern.compiled if isinstance(pattern, V.Regex) else _re.compile(_str(pattern))
    match = compiled.search(text)
    if match is None:
        return V.Logical(False)
    if attr_true(ev, "capture"):
        groups = list(match.groups())
        if groups:
            return V.Block([V.String(g or "") for g in groups])
        return V.String(match.group(0))
    return V.Logical(True)


_XML_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;",
                '"': "&quot;", "'": "&apos;"}
_HTML_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;",
                 '"': "&quot;", "'": "&#39;"}


@builtin("escape", arity=1, attrs=["xml", "html", "regex", "json", "shell"])
def _escape(ev, args):
    text = _str(args[0])
    if attr_true(ev, "json"):
        out = []
        for ch in text:
            if ch == '"':
                out.append('\\"')
            elif ch == "\\":
                out.append("\\\\")
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\t":
                out.append("\\t")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\b":
                out.append("\\b")
            elif ch == "\f":
                out.append("\\f")
            elif ord(ch) < 0x20:
                out.append("\\u%04x" % ord(ch))
            else:
                out.append(ch)
        return V.String("".join(out))
    if attr_true(ev, "regex"):
        # the VM works on the *bytes*: alphanumerics and ``_`` pass through,
        # every other byte becomes an uppercase ``\xNN``
        out = []
        for byte in text.encode("utf-8"):
            if (48 <= byte <= 57 or 65 <= byte <= 90 or 97 <= byte <= 122
                    or byte == 95):
                out.append(chr(byte))
            else:
                out.append("\\x%02X" % byte)
        return V.String("".join(out))
    if attr_true(ev, "shell"):
        return V.String("'" + text.replace("'", "'\"'\"'") + "'")
    if attr_true(ev, "xml"):
        return V.String("".join(_XML_ESCAPES.get(ch, ch) for ch in text))
    if attr_true(ev, "html"):
        return V.String("".join(_HTML_ESCAPES.get(ch, ch) for ch in text))
    # default: wrap in double quotes; non printable/multibyte = \xNN bytes
    out = ['"']
    for byte in text.encode("utf-8"):
        if byte == 0x22:          # "
            out.append('\\"')
        elif byte == 0x5C:        # backslash
            out.append("\\\\")
        elif 0x20 <= byte < 0x7F:
            out.append(chr(byte))
        else:
            out.append("\\x%02X" % byte)
    out.append('"')
    return V.String("".join(out))


@builtin("lower?", arity=1)
def _lower_q(ev, args):
    value = args[0]
    if value.kind == "char":
        return V.Logical(value.data.islower())
    text = _str(value)
    return V.Logical(bool(text) and all(not c.isupper() for c in text))


@builtin("upper?", arity=1)
def _upper_q(ev, args):
    value = args[0]
    if value.kind == "char":
        return V.Logical(value.data.isupper())
    text = _str(value)
    return V.Logical(bool(text) and all(not c.islower() for c in text))


_JSON_SHORT_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}


def _unescape_default(text: str) -> str:
    r"""Only ``\``, ``\"`` and ``\xNN`` (1 or 2 hex digits) are decoded;
    every other backslash sequence is left alone."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "\\":
                out.append("\\")
                i += 2
                continue
            if nxt == '"':
                out.append('"')
                i += 2
                continue
            if nxt in ("x", "X"):
                digits = []
                j = i + 2
                while j < n and len(digits) < 2 and text[j] in "0123456789abcdefABCDEF":
                    digits.append(text[j])
                    j += 1
                if digits:
                    out.append(chr(int("".join(digits), 16)))
                    i = j
                    continue
            out.append(ch)
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _unescape_json(text: str) -> str:
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt in _JSON_SHORT_ESCAPES:
                out.append(_JSON_SHORT_ESCAPES[nxt])
                i += 2
                continue
            if nxt == '"' or nxt == "\\" or nxt == "/":
                out.append(nxt)
                i += 2
                continue
            if nxt == "u":
                digits = text[i + 2:i + 6]
                if len(digits) == 4:
                    try:
                        out.append(chr(int(digits, 16)))
                        i += 6
                        continue
                    except ValueError:
                        pass
            out.append(ch)
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


_XML_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}


def _unescape_entities(text: str, html: bool) -> str:
    if html:
        import html as _html_module
        return _html_module.unescape(text)

    def repl(match):
        body = match.group(1)
        if body.startswith("#x") or body.startswith("#X"):
            try:
                return chr(int(body[2:], 16))
            except ValueError:
                return match.group(0)
        if body.startswith("#"):
            try:
                return chr(int(body[1:], 10))
            except ValueError:
                return match.group(0)
        return _XML_ENTITIES.get(body, match.group(0))

    import re as _re_module
    return _re_module.sub(r"&([A-Za-z][A-Za-z0-9]*|#[0-9]+|#[xX][0-9A-Fa-f]+);", repl, text)


@builtin("unescape", arity=1, attrs=["json", "xml", "html"])
def _unescape(ev, args):
    text = _str(args[0])
    if attr_true(ev, "json"):
        return V.String(_unescape_json(text))
    if attr_true(ev, "xml"):
        return V.String(_unescape_entities(text, html=False))
    if attr_true(ev, "html"):
        return V.String(_unescape_entities(text, html=True))
    return V.String(_unescape_default(text))


# ---------------------------------------------------------------------------
# rendering:  ~"Hello |name|"
# ---------------------------------------------------------------------------
# iterative-render guard: upstream re-expands rendered output until nothing
# matches; a pathological template (e.g. x = "|x|") would loop forever, so cap it
_RENDER_MAX_PASSES = 100

# plain `|...|` interpolation (matches upstream's Interpolated regex: `|` then
# one or more non-pipe chars then `|`; empty `||` is *not* an interpolation)
_INTERPOLATED = _re.compile(r"\|([^|]+)\|")

# `.template` mode tags (matches upstream's Embeddable regex, including newlines)
_EMBEDDABLE = _re.compile(r"(?s)(<\|\|.*?\|\|>)")


@impl("render")
def _render(ev, args):
    setter = None
    if isinstance(args[0], (V.Literal, V.PathLiteral)):
        value, setter = inplace(ev, args[0])
    else:
        value = args[0]
    if value.kind != "string":
        fail("cannot render non-string", "Type Error")
    # upstream is recursive by default; `.once` keeps a single pass
    recursive = not attr_true(ev, "once")
    templated = attr_true(ev, "template")
    text = value.data
    if templated:
        result = _render_template(ev, text, recursive)
    else:
        result = _render_plain(ev, text, recursive)
    rendered = V.String(result)
    if setter is not None:
        setter(rendered)
        return V.NOTHING
    return rendered


def _render_plain(ev, text: str, recursive: bool) -> str:
    res = text
    passes = 0
    while True:
        res = _INTERPOLATED.sub(lambda m: _render_expr(ev, m.group(1)), res)
        if not recursive:
            return res
        passes += 1
        if not _INTERPOLATED.search(res):
            return res
        if passes >= _RENDER_MAX_PASSES:
            fail("template recursion limit exceeded")


def _render_template(ev, text: str, recursive: bool) -> str:
    res = text
    if not recursive:
        return _template_pass(ev, res)
    passes = 0
    while _EMBEDDABLE.search(res):
        res = _template_pass(ev, res)
        passes += 1
        if passes >= _RENDER_MAX_PASSES:
            fail("template recursion limit exceeded")
    return res


def _template_pass(ev, res: str) -> str:
    """One upstream ``render.template`` pass: transform the template into
    Arturo source (««...»» raw strings for the literal segments), parse & exec
    it unscoped and join every string it pushes."""
    from .. import parser as P

    transformed = ("««"
                   + res.replace("<||=", "<|| to :string ")
                        .replace("||>", "««")
                        .replace("<||", "»»")
                   + "»»")
    block = P.parse(transformed)
    items = ev.collect_block(block)
    return "".join(v.data for v in items if v.kind == "string")


def _render_expr(ev, code: str) -> str:
    from .. import parser as P
    from .. import ast as A

    src = code.strip()
    if not src:
        return ""
    block = P.parse(src)
    tree = A.build(block, ev.ctx.library, ev.ctx.syms, ev.ctx)
    stack_depth = len(ev.ctx.value_stack)
    try:
        ev.eval_node(tree)
        pushed = ev.ctx.value_stack[stack_depth:]
        del ev.ctx.value_stack[stack_depth:]
    except ArturoError:
        raise
    if not pushed:
        return ""
    return V.print_str(pushed[-1])


@pyword(name="string")
def string(x: V.Value) -> str:
    """convert a value to its string representation (pyart extension)"""
    return V.to_string(x)

@impl("numeric?")
def _numeric(ev, args):
    value = args[0]
    if is_num(value):
        return V.Logical(True)
    if value.kind == "string":
        text = value.data.strip()
        try:
            float(text)
            return V.Logical(True)
        except ValueError:
            return V.Logical(False)
    return V.Logical(False)
