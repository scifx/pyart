"""
crypto.py - hashing and encoding builtins.

Port of ``src/library/Crypto.nim`` (upstream Arturo, pinned revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``): ``crc``, ``decode``,
``digest``, ``encode`` and ``hash``.

``hash`` matches the pinned build's algorithm exactly (Wang Yi integer/enum
scrambling, wyhash strings, ``!&``/``!$`` combining -- see ``nimhash.py``).
"""
from __future__ import annotations

import binascii
import hashlib
import urllib.parse

from .. import values as V
from .. import nimhash
from . import attr, attr_true, builtin, inplace


@builtin("digest", arity=1, attrs=["sha", "sha1", "sha256", "sha512", "md5"])
def _digest(ev, args):
    value, setter = inplace(ev, args[0])
    text = value.data if value.kind == "string" else V.to_string(value)
    algorithm = "md5"
    if attr_true(ev, "sha") or attr_true(ev, "sha1"):
        algorithm = "sha1"
    for name in ("md5", "sha256", "sha512"):
        if attr_true(ev, name):
            algorithm = name
            break
    result = V.String(hashlib.new(algorithm, text.encode()).hexdigest())
    if setter:
        setter(result)
    return result


@builtin("hash", arity=1, attrs=["string"])
def _hash(ev, args):
    value = args[0]
    digest = nimhash.hash_value(value)
    if attr_true(ev, "string"):
        return V.String(str(digest))
    return V.Integer(digest)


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


def _url_encode(text: str, encode_spaces: bool = False,
                encode_slashes: bool = False) -> str:
    # upstream keeps alphanumerics and - . _ ~ ; spaces become '+', slashes
    # stay, everything else is %XX of its *byte* value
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
    return "".join(out)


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


@builtin("encode", arity=1, attrs=["url", "spaces", "slashes", "from", "to", "codec"])
def _encode(ev, args):
    value, setter = inplace(ev, args[0])
    if attr_true(ev, "url"):
        result = V.String(_url_encode(_str(value),
                                      attr_true(ev, "spaces"),
                                      attr_true(ev, "slashes")))
    else:
        codec = attr(ev, "codec", None)
        name = codec.data if isinstance(codec, V.String) else "base64"
        result = V.String(_b64(value, name, True))
    if setter:
        setter(result)
    return result


@builtin("decode", arity=1, attrs=["url", "codec"])
def _decode(ev, args):
    value, setter = inplace(ev, args[0])
    if attr_true(ev, "url"):
        result = V.String(urllib.parse.unquote_plus(_str(value)))
    else:
        codec = attr(ev, "codec", None)
        name = codec.data if isinstance(codec, V.String) else "base64"
        result = V.String(_b64(value, name, False))
    if setter:
        setter(result)
    return result


def _str(value: V.Value) -> str:
    return V.to_string(value) if value.kind != "string" else value.data
