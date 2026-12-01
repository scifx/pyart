"""
files.py - file handling builtins.

Port of ``src/library/Files.nim`` (upstream Arturo, pinned revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``): ``read``, ``write``, ``copy``,
``move``, ``delete``, ``exists?``, ``file?``, ``directory?`` and
``timestamp``.

Pyart extensions living here (no official counterpart):

* ``read.json`` / ``write.json`` / ``parse.json`` — convenience wrappers
  around the same code paths used by ``read .json`` / ``write .json``.
  Official Arturo exposes JSON via attributes (``read.json! file`` desugars
  to ``read .json file``), not via dotted builtin names.
"""
from __future__ import annotations

import datetime
import os
import shutil

from .. import values as V
from ..py import pymeta
from ..evaluator import ArturoError
from . import VOID, attr, attr_true, builtin, impl, fail
from ._http import is_url, fetch_text
from ._paths import json_to_value, parse_csv_text, path_of, value_to_json


def _parse_toml_text(text: str):
    import datetime
    import tomllib

    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ArturoError("Library Error", f"invalid TOML: {exc}")
    return _toml_value(data)


def _toml_value(value):
    import datetime

    if isinstance(value, dict):
        return V.Dictionary({str(k): _toml_value(v) for k, v in value.items()})
    if isinstance(value, list):
        return V.Block([_toml_value(v) for v in value])
    if isinstance(value, bool):
        return V.Logical(value)
    if isinstance(value, int):
        return V.Integer(value)
    if isinstance(value, float):
        return V.Floating(value)
    if isinstance(value, datetime.datetime):
        return V.Date(value)
    if isinstance(value, datetime.date):
        return V.Date(datetime.datetime(value.year, value.month, value.day))
    return V.String(str(value))


def _xml_text_node(text: str):
    return V.Dictionary({"kind": V.String("text"), "value": V.String(text)})


def _xml_element_node(element):
    children = []
    if element.text:
        children.append(_xml_text_node(element.text))
    for child in list(element):
        children.append(_xml_element_node(child))
        if child.tail:
            children.append(_xml_text_node(child.tail))
    return V.Dictionary({
        "kind": V.String("element"),
        "tag": V.String(element.tag if isinstance(element.tag, str) else str(element.tag)),
        "attrs": V.Dictionary({str(k): V.String(v) for k, v in element.attrib.items()}),
        "children": V.Block(children),
    })


def _parse_xml_text(text: str):
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ArturoError("Library Error", f"invalid XML: {exc}")
    return V.Dictionary({"kind": V.String("document"),
                         "children": V.Block([_xml_element_node(root)])})


@builtin("read", arity=1, attrs=["json", "lines", "binary", "file", "csv", "withHeaders",
                                 "delimiter", "xml", "html", "markdown", "toml", "async"])
def _read(ev, args):
    if attr_true(ev, "async"):
        fail("read.async needs the tasks runtime - not implemented yet",
             "Not Implemented")
    path = path_of(args[0])
    lines = attr_true(ev, "lines")
    binary = attr_true(ev, "binary")
    as_json = attr_true(ev, "json")
    if binary:
        if is_url(path):
            # upstream reads binaries from disk only (f.open on a URL fails)
            raise ArturoError("File Error",
                              f"cannot read binary from URL: {path}")
        try:
            with open(path, "rb") as fh:
                return V.Binary(fh.read())
        except OSError as exc:
            raise ArturoError("File Error", str(exc))
    # `read` also accepts plain data: when the argument is not a real path the
    # string itself is the source (Arturo's getSource). URLs are fetched with
    # a permissive TLS context, mirroring upstream's datasource helper.
    if is_url(path):
        try:
            text = fetch_text(path)
        except Exception as exc:
            raise ArturoError("File Error", f"cannot fetch {path}: {exc}")
    else:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except FileNotFoundError:
            if attr_true(ev, "file"):
                raise ArturoError("File Error", f"File not found: {path}")
            text = path
        except IsADirectoryError:
            raise ArturoError("File Error", f"Is a directory: {path}")
        except OSError:
            text = path
    if lines:
        return V.Block([V.String(x) for x in text.splitlines()])
    if as_json:
        return json_to_value(text)
    if attr_true(ev, "csv"):
        return parse_csv_text(ev, text)
    if attr_true(ev, "toml"):
        return _parse_toml_text(text)
    if attr_true(ev, "xml"):
        return _parse_xml_text(text)
    if attr_true(ev, "markdown"):
        fail("read.markdown needs a Markdown parser - not implemented (Python stdlib has none)",
             "Not Implemented")
    if attr_true(ev, "html"):
        fail("read.html needs an HTML parser producing upstream's node shape - not implemented yet",
             "Not Implemented")
    return V.String(text)


@builtin("write", arity=2, attrs=["json", "directory", "append", "compact"])
def _write(ev, args):
    # upstream Files.nim: ``write CONTENT PATH`` - content first, path second.
    # ``.json`` writes the value as pretty-printed JSON (``.compact`` for
    # single line); when the path is ``null`` the JSON string is returned
    # instead of being written (upstream: ``push(newString(rez))``).
    # ``.directory`` creates a directory at PATH, ignoring CONTENT.
    content, target = args[0], args[1]
    # upstream Files.nim constrains the path to ``:null | :string``; accept
    # void/nothing spellings too, and reject anything else instead of
    # stringifying it into a bogus file name (previously wrote a file named
    # after whatever object was passed).
    target_missing = target.kind in ("null", "void", "nothing")
    if not target_missing and target.kind != "string":
        raise ArturoError(
            "Type Error",
            f"Wrong argument (at position 2): path must be :null or :string, "
            f"got :{target.kind}")
    if attr_true(ev, "directory"):
        if target_missing:
            raise ArturoError("Type Error", "write .directory expects a string path, got :null")
        try:
            os.makedirs(path_of(target), exist_ok=True)
        except OSError as exc:
            raise ArturoError("File Error", str(exc))
        return V.NULL
    if attr_true(ev, "json"):
        text = value_to_json(content,
                             indent=None if attr_true(ev, "compact") else 4)
        if target_missing:
            return V.String(text)
    else:
        if content.kind == "block":
            text = "\n".join(V.to_string(x) for x in content.data)
        else:
            text = V.to_string(content)
    mode = "a" if attr_true(ev, "append") else "w"
    try:
        with open(path_of(target), mode, encoding="utf-8") as fh:
            fh.write(text)
    except OSError as exc:
        raise ArturoError("File Error", str(exc))
    return V.NULL


@builtin("volume", arity=1)
def _volume(ev, args):
    """File size in bytes (upstream Files.nim ``volume``), as a quantity."""
    path = path_of(args[0])
    try:
        size = os.stat(path).st_size
    except FileNotFoundError:
        raise ArturoError("File Error", f"No such file or directory: {path}")
    except OSError as exc:
        raise ArturoError("File Error", f"{exc}: {path}")
    return V.Quantity(V.Integer(size), "B")


@builtin("exists?", arity=1)
def _exists(ev, args):
    return V.Logical(os.path.exists(path_of(args[0])))


@builtin("file?", arity=1)
def _file_q(ev, args):
    return V.Logical(os.path.isfile(path_of(args[0])))


@builtin("directory?", arity=1)
def _directory_q(ev, args):
    return V.Logical(os.path.isdir(path_of(args[0])))


@builtin("delete", arity=1)
def _delete(ev, args):
    path = path_of(args[0])
    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    except OSError as exc:
        raise ArturoError("File Error", str(exc))
    return V.NULL


@builtin("copy", arity=2)
def _copy_file(ev, args):
    try:
        shutil.copy(path_of(args[0]), path_of(args[1]))
    except OSError as exc:
        raise ArturoError("File Error", str(exc))
    return V.NULL


@builtin("move", arity=2)
def _move_file(ev, args):
    try:
        shutil.move(path_of(args[0]), path_of(args[1]))
    except OSError as exc:
        raise ArturoError("File Error", str(exc))
    return V.NULL


@builtin("timestamp", arity=1)
def _timestamp(ev, args):
    """File timestamps as a date dictionary (upstream ``Files.nim``).

    Returns ``[created accessed modified]`` as local dates, or ``null``
    when the path cannot be stat'ed.
    """
    try:
        stat = os.stat(path_of(args[0]))
    except OSError:
        return V.NULL
    created = getattr(stat, "st_birthtime", stat.st_ctime)

    def _local(seconds: float) -> V.Date:
        return V.Date(datetime.datetime.fromtimestamp(seconds).astimezone())

    return V.Dictionary({
        "created": _local(created),
        "accessed": _local(stat.st_atime),
        "modified": _local(stat.st_mtime),
    })


# ---------------------------------------------------------------------------
# JSON helpers (pyart extensions - see module docstring)
# ---------------------------------------------------------------------------
@pymeta(name="parse.json",
        args={"text": ":string"},
        returns=":any",
        doc="parse JSON text into a value (pyart extension)")
@builtin("parse.json", arity=1)
def _parse_json(ev, args):
    """parse given JSON text or JSON file into a value"""
    return json_to_value(V.to_string(args[0]))


@pymeta(name="write.json",
        args={"value": ":any", "path": [":null", ":string"]},
        returns=[":string", ":nothing"],
        doc="serialize a value to JSON; writes to PATH, or returns the string when PATH is null (pyart extension)")
@builtin("write.json", arity=2)
def _write_json(ev, args):
    """serialize value to JSON and write it to given path"""
    value, path = args[0], args[1]
    text = value_to_json(value, indent=4)
    if path.kind in ("null", "void", "nothing"):
        return V.String(text)
    if path.kind != "string":
        fail(f"write.json expects the file to be :null or :string, got :{path.kind}",
             "Type Error")
    with open(path_of(path), "w", encoding="utf-8") as fh:
        fh.write(text)
    return VOID


@pymeta(name="read.json",
        args={"path": ":string"},
        returns=":any",
        doc="read JSON from a file path (or parse the string itself) (pyart extension)")
@builtin("read.json", arity=1)
def _read_json(ev, args):
    """read JSON text from given path or parse given JSON string"""
    text = V.to_string(args[0])
    if os.path.exists(text):
        with open(text, encoding="utf-8") as fh:
            text = fh.read()
    return json_to_value(text)


@builtin("zip", arity=2)
def _zip(ev, args):
    """`zip "dest.zip" [file1 file2 ...]` - create an archive with the given
    files (stored under their basename, like upstream's miniz helper)."""
    import zipfile

    dest = V.to_string(args[0])
    arg = args[1]
    names = [V.to_string(item)
             for item in (arg.data if isinstance(arg, V.Block) else [arg])]
    with zipfile.ZipFile(dest, "w") as zh:
        for name in names:
            try:
                zh.write(name, os.path.basename(name))
            except (OSError, ValueError):
                # upstream discards mz_zip_writer_add_file's return value,
                # so unreadable inputs are silently skipped as well
                continue
    return VOID


@builtin("unzip", arity=2)
def _unzip(ev, args):
    """`unzip "folder" "archive.zip"` - extract an archive into a folder."""
    import zipfile

    dst = V.to_string(args[0])
    src = V.to_string(args[1])
    try:
        zh = zipfile.ZipFile(src, "r")
    except (OSError, zipfile.BadZipFile):
        # upstream ignores mz_zip_reader_init_file's failure and returns
        # early when there's nothing to extract, so this just does nothing
        return VOID
    with zh:
        for info in zh.infolist():
            if info.is_dir():
                continue
            target = os.path.join(dst, info.filename)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zh.open(info) as fh, open(target, "wb") as out:
                out.write(fh.read())
    return VOID
