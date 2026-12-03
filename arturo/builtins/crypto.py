"""
crypto.py - hashing and encoding builtins.

Port of ``src/library/Crypto.nim`` (upstream Arturo, pinned revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``): ``crc``, ``decode``,
``digest``, ``encode`` and ``hash``.

``hash`` matches the pinned build's algorithm exactly (Wang Yi integer/enum
scrambling, wyhash strings, ``!&``/``!$`` combining -- see ``nimhash.py``).
"""
from __future__ import annotations
from ..py import pymeta

import binascii
import hashlib
import re
import urllib.parse

from .. import values as V
from .. import nimhash
from . import attr, attr_true, builtin, fail, inplace


@pymeta(args={"value": [":string", ":literal", ":pathliteral"]}, returns=[":string", ":nothing"],
        doc="get digest for given value (default: MD5)",
        example=[
            "print digest \"Hello world\"\n; 3e25960a79dbc69b674cd4ec67a72c62",
            "print digest.sha \"Hello world\"\n; 7b502c3a1f48c8609ae212cdfb639dee39673f5e",
        ],
        attrs={"sha": {"types": [":logical"], "description": "use SHA1"}})
@builtin("digest", arity=1)
def _digest(ev, args):
    value, setter = inplace(ev, args[0])
    text = value.data if value.kind == "string" else V.to_string(value)
    # upstream Crypto.nim declares `.sha` only (MD5 is the default)
    algorithm = "sha1" if attr_true(ev, "sha") else "md5"
    result = V.String(hashlib.new(algorithm, text.encode()).hexdigest())
    if setter:
        setter(result)
    return result


@pymeta(args={"value": [":any"]}, returns=[":integer", ":string"],
        doc="get hash for given value",
        example=[
            "print hash \"hello\"      ; 613153351\nprint hash [1 2 3]      ; 645676735036410\nprint hash 123          ; 123\n\na: [1 2 3]\nb: [1 2 3]\nprint (hash a)=(hash b) ; true",
        ],
        attrs={"string": {"types": [":logical"], "description": "get as a string"}})
@builtin("hash", arity=1)
def _hash(ev, args):
    value = args[0]
    digest = nimhash.hash_value(value)
    if attr_true(ev, "string"):
        return V.String(str(digest))
    return V.Integer(digest)


@pymeta(args={"value": [":string", ":literal", ":pathliteral"]}, returns=[":string", ":nothing"],
        doc="calculate the CRC32 polynomial of given string",
        example=[
            "print crc \"The quick brown fox jumps over the lazy dog\"\n; 414FA339",
        ],
        attrs={})
@builtin("crc", arity=1)
def _crc(ev, args):
    value, setter = inplace(ev, args[0])
    text = value.data if value.kind == "string" else V.to_string(value)
    result = V.String(f"{binascii.crc32(text.encode()) & 0xFFFFFFFF:08X}")
    if setter:
        setter(result)
    return result


# ---------------------------------------------------------------------------
# url / base64 / hex encodings (moved from strings.py; upstream Crypto.nim)
# ---------------------------------------------------------------------------
_UNRESERVED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~")


#: The scheme of an absolute URL, e.g. `https://` in `https://example.com/a b`.
#: RFC 3986 p.3.1 keeps the scheme verbatim and `://` separates it from the
#: authority; percent-encoding them produces a string that no browser, HTTP
#: client or proxy will treat as a URL.
_URL_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*://)")


def _url_encode(text: str, encode_spaces: bool = False,
                encode_slashes: bool = True) -> str:
    # Upstream hands the whole string to `strutils.urlencode` (helpers/url.nim),
    # which escapes everything outside the unreserved set - `encode.url
    # "http://foo bar/"` becomes `http%3A%2F%2Ffoo+bar%2F`, which is not a URL.
    # We keep a leading `scheme://` intact and escape the rest, which is what
    # RFC 3986 and every browser do.  See docs/UPSTREAM_BUGS.md 7ab.
    prefix = ""
    match = _URL_SCHEME.match(text)
    if match:
        prefix = match.group(1)
        text = text[len(prefix):]

    out = []
    for byte in text.encode("utf-8"):
        c = chr(byte)
        if (c in _UNRESERVED and byte < 128) or (c.isascii() and c.isalnum()):
            out.append(c)
        elif byte == 0x20:
            out.append("%20" if encode_spaces else "+")
        elif byte == 0x2F:  # '/'
            out.append("%2F" if encode_slashes else "/")
        else:
            out.append("%%%02X" % byte)
    return prefix + "".join(out)


def _b64(value, codec, encode):
    import base64

    text = value.data if value.kind == "string" else V.to_string(value)
    if codec in ("base64",):
        return base64.b64encode(text.encode()).decode() if encode else base64.b64decode(text).decode()
    if codec in ("hex",):
        return text.encode().hex().upper() if encode else bytes.fromhex(text).decode()
    if codec in ("url",):
        return urllib.parse.quote(text) if encode else urllib.parse.unquote(text)
    if codec in ("utf-8", "utf8"):
        return text
    return text


# attribute audit (pyart, hand-verified 2026-11-30): hidden, not implemented: .from .to
@pymeta(args={"value": [":string", ":literal", ":pathliteral"]}, returns=[":string", ":nothing"],
        doc="encode given value (default: base-64)",
        example=[
            "print encode \"Numquam fugiens respexeris\"\n; TnVtcXVhbSBmdWdpZW5zIHJlc3BleGVyaXM=",
            "print encode.url \"http://foo bar/\"\n; http%3A%2F%2Ffoo+bar%2F",
        ],
        attrs={"url": {"types": [":logical"], "description": "encode URL based on RFC3986"}, "spaces": {"types": [":logical"], "description": "also encode spaces"}, "slashes": {"types": [":logical"], "description": "also encode slashes"}, "from": {"types": [":string"], "description": "source character encoding (default: CP1252)"}, "to": {"types": [":string"], "description": "target character encoding (default: UTF-8)"}})
def _convert_encoding(text: str, source, target="utf-8") -> str:
    """Upstream's `convert(srcEncoding, destEncoding)`.

    Arturo strings are byte strings; the common real use is re-decoding a
    CP1252 text as UTF-8.  Unknown encodings are a Library Error there too.
    """
    if isinstance(source, V.Value):
        source = source.data if source.kind == "string" else V.to_string(source)
    if isinstance(target, V.Value):
        target = target.data if target.kind == "string" else V.to_string(target)
    try:
        return text.encode(source).decode(target)
    except (LookupError, UnicodeError) as exc:
        fail(f"cannot convert from {source!r} to {target!r}: {exc}",
             "Library Error")


@pymeta(args={"value": [":string", ":literal", ":pathliteral"]}, returns=[":string", ":nothing"],
        doc="encode given value (default: base-64)",
        example=[
            "print encode \"Numquam fugiens respexeris\"\n; TnVtcXVhbSBmdWdpZW5zIHJlc3BleGVyaXM=",
            "; NOTE: upstream documents `http%3A%2F%2Ffoo+bar%2F`, a percent-\n"
            "; encoded scheme. RFC 3986 keeps `scheme://` verbatim, so pyart\n"
            "; escapes only what follows; see docs/UPSTREAM_BUGS.md 7ab.\n"
            "print encode.url \"http://foo bar/\"\n; http://foo+bar/",
        ],
        attrs={"url": {"types": [":logical"], "description": "encode URL based on RFC3986"}, "spaces": {"types": [":logical"], "description": "also encode spaces"}, "slashes": {"types": [":logical"], "description": "also encode slashes"}, "from": {"types": [":string"], "description": "source character encoding (default: CP1252)"}, "to": {"types": [":string"], "description": "target character encoding (default: UTF-8)"}})
@builtin("encode", arity=1)
def _encode(ev, args):
    value, setter = inplace(ev, args[0])
    frm = attr(ev, "from", None)
    to = attr(ev, "to", None)
    if attr_true(ev, "url"):
        # `Crypto.nim:132-138` forwards `hadAttr("slashes")` straight to
        # `urlencode(encodeSlashes=...)`, and `helpers/url.nim:58` declares
        # that parameter's own default as **false**.  So `.slashes` turns
        # slash escaping ON; a plain `encode.url` leaves `/` alone.
        slashes = attr_true(ev, "slashes")
        result = V.String(_url_encode(_str(value),
                                      attr_true(ev, "spaces"),
                                      slashes))
    elif frm is not None:
        # upstream: source from `.from:`, target `.to:` (default UTF-8)
        result = V.String(_convert_encoding(
            _str(value), _str(frm), _str(to) if to is not None else "utf-8"))
    elif to is not None:
        # upstream: source defaults to CP1252
        result = V.String(_convert_encoding(_str(value), "cp1252", _str(to)))
    else:
        result = V.String(_b64(value, "base64", True))
    if setter:
        setter(result)
    return result


@pymeta(args={"value": [":string", ":literal", ":pathliteral"]}, returns=[":string", ":nothing"],
        doc="decode given value (default: base-64)",
        example=[
            "print decode \"TnVtcXVhbSBmdWdpZW5zIHJlc3BleGVyaXM=\"\n; Numquam fugiens respexeris",
            "print decode.url \"http%3A%2F%2Ffoo+bar%2F\"\n; http://foo bar/",
        ],
        attrs={"url": {"types": [":logical"], "description": "decode URL based on RFC3986"}})
@builtin("decode", arity=1)
def _decode(ev, args):
    value, setter = inplace(ev, args[0])
    if attr_true(ev, "url"):
        result = V.String(urllib.parse.unquote_plus(_str(value)))
    else:
        result = V.String(_b64(value, "base64", False))
    if setter:
        setter(result)
    return result


def _str(value: V.Value) -> str:
    return V.to_string(value) if value.kind != "string" else value.data
