"""
collections.py - blocks, dictionaries, ranges and the operations on them.
"""
from __future__ import annotations

import random as _random
import re as _re
from typing import List

from .. import values as V
from ..py import pyword
from ..evaluator import ArturoError, MISSING
from . import *
from . import (VOID, attr, attr_present, attr_true, collection_size, compare,
               fail, impl, inplace, is_num, num_result, range_values, seq_of,
               to_int, to_number)
from .numbers import _pred


# ---------------------------------------------------------------------------
# Access helpers (used by the evaluator for `a\b` paths)
# ---------------------------------------------------------------------------
def get_value(ev, container: V.Value, key: V.Value) -> V.Value:
    if isinstance(key, V.Char):
        key = V.String(key.data)
    if isinstance(key, (V.Literal, V.Word)):
        name = key.data
    elif isinstance(key, V.String):
        name = key.data
    else:
        name = None

    k = container.kind
    if k in ("dictionary", "object"):
        if name is None:
            name = V.to_string(key)
        if name in container.data:
            return container.data[name]
        if k == "object":
            proto = getattr(container, "proto", None)
            proto_name = getattr(proto, "data", None)
            if proto_name:
                spec = ev.ctx.library.lookup_type(proto_name) or {}
                method = (spec.get("methods") or {}).get(name)
                if method is not None:
                    return method
        raise ArturoError("Key Error", f"Key not found: {name}")
    if k in ("block", "inline"):
        index = to_int(key)
        n = len(container.data)
        if index < 0:
            index += n
        if index < 0 or index >= n:
            raise ArturoError("Index Error", f"Index out of bounds: {to_int(key)}")
        return container.data[index]
    if k == "string":
        index = to_int(key)
        n = len(container.data)
        if index < 0:
            index += n
        if index < 0 or index >= n:
            raise ArturoError("Index Error", f"Index out of bounds: {to_int(key)}")
        return V.Char(container.data[index])
    if k == "date":
        from .. import nimtime

        field = nimtime.attribute(container, name if name is not None else V.to_string(key))
        if field is None:
            raise ArturoError("Key Error", f"Key not found: {V.to_string(key)}")
        if isinstance(field, bool):
            return V.Logical(field)
        if isinstance(field, int):
            return V.Integer(field)
        if isinstance(field, str):
            return V.String(field)
        return V.Date(field)
    if k == "range":
        values = [V.Integer(i) for i in range_values(container)]
        index = to_int(key)
        if index < 0:
            index += len(values)
        if 0 <= index < len(values):
            return values[index]
        raise ArturoError("Index Error", f"Index out of bounds: {to_int(key)}")
    if k == "binary":
        index = to_int(key)
        return V.Integer(container.data[index])
    fail(f"cannot get from {k}", "Type Error")


def set_value(ev, container: V.Value, key: V.Value, value: V.Value) -> None:
    k = container.kind
    if k in ("dictionary", "object"):
        name = key.data if isinstance(key, (V.Literal, V.Word, V.String)) else V.to_string(key)
        container.data[name] = value
        return
    if k in ("block", "inline"):
        index = to_int(key)
        n = len(container.data)
        if index < 0:
            index += n
        if index < 0 or index >= n:
            raise ArturoError("Index Error", f"Index out of bounds: {to_int(key)}")
        container.data[index] = value
        return
    if k == "string":
        index = to_int(key)
        text = container.data
        n = len(text)
        if index < 0:
            index += n
        if index < 0 or index >= n:
            raise ArturoError("Index Error", f"Index out of bounds: {to_int(key)}")
        container.data = text[:index] + V.to_string(value) + text[index + 1:]
        return
    fail(f"cannot set into {k}", "Type Error")


# ---------------------------------------------------------------------------
# append / remove / insert / prepend / concat
# ---------------------------------------------------------------------------
@impl("append")
def _append(ev, args):
    target, value = args[0], args[1]
    setter = None
    target, setter = inplace(ev, target)

    result = None
    if target.kind in ("block", "inline"):
        if isinstance(value, V.Block) and not isinstance(target, V.Inline):
            target.data.extend(value.data)
        else:
            target.data.append(value)
        result = target
    elif target.kind == "string":
        target.data = target.data + V.to_string(value)
        result = target
    elif target.kind == "char":
        result = V.String(target.data + V.to_string(value))
    elif target.kind == "dictionary":
        target.data.update(value.data if value.kind == "dictionary" else {})
        result = target
    elif target.kind == "binary":
        if value.kind == "binary":
            target.data = target.data + value.data
        else:
            target.data = target.data + bytes([to_int(value)])
        result = target
    else:
        fail(f"cannot append to {target.kind}", "Type Error")

    if setter:
        setter(result)
    return result


@builtin("remove", arity=2, attrs=["index", "key", "prefix", "suffix", "once",
                                    "instance"])
def _remove(ev, args):
    target, value = args[0], args[1]
    setter = None
    target, setter = inplace(ev, target)

    def done(result):
        if setter:
            setter(result)
        return result

    if attr_true(ev, "key") and target.kind in ("dictionary", "object"):
        key = value.data if isinstance(value, (V.Literal, V.Word, V.String)) else V.to_string(value)
        target.data.pop(key, None)
        return done(target)

    if attr_present(ev, "index") is not MISSING and target.kind in ("block", "inline"):
        # ``remove.index`` is a *flag*: the 0-based index to remove comes
        # from the value argument itself (``remove.index [10 20 30] 1``
        # removes the element at index 1).  Strings ignore the flag.
        i = to_int(value)
        if 0 <= i < len(target.data):
            del target.data[i]
        return done(target)

    once = attr_true(ev, "once")
    instance = attr_true(ev, "instance")
    prefix = attr_true(ev, "prefix")
    suffix = attr_true(ev, "suffix")

    if target.kind in ("block", "inline"):
        if instance or not isinstance(value, V.Block):
            items = [value]
        else:
            items = list(value.data)
        if once:
            for item in items:
                for i, existing in enumerate(target.data):
                    if V.same_value(existing, item):
                        del target.data[i]
                        break
        else:
            target.data[:] = [existing for existing in target.data
                              if not any(V.same_value(existing, item) for item in items)]
        result = target
    elif target.kind == "dictionary":
        key = value.data if isinstance(value, (V.Literal, V.Word, V.String)) else V.to_string(value)
        target.data.pop(key, None)
        result = target
    elif target.kind == "string":
        text = target.data
        needles = [V.to_string(item) for item in value.data] if isinstance(value, V.Block) else [V.to_string(value)]
        if prefix:
            for needle in needles:
                if text.startswith(needle):
                    text = text[len(needle):]
                    break
        elif suffix:
            for needle in needles:
                if text.endswith(needle):
                    text = text[:len(text) - len(needle)]
                    break
        else:
            for needle in needles:
                text = text.replace(needle, "", 1) if once else text.replace(needle, "")
        target.data = text
        result = target
    else:
        fail(f"cannot remove from {target.kind}", "Type Error")

    return done(result)


@impl("insert")
def _insert(ev, args):
    collection, index, value = args
    collection, setter = inplace(ev, collection)
    if collection.kind in ("block", "inline"):
        idx = to_int(index)
        if idx < 0 or idx > len(collection.data):
            raise ArturoError(
                "Index Error",
                f"Index out of bounds: {idx} (collection holds {len(collection.data)} items)")
        collection.data.insert(idx, value)
    elif collection.kind == "string":
        if value.kind not in ("string", "char"):
            fail(f"insert value must be :string or :char, not :{value.kind}",
                 "Type Error")
        idx = to_int(index)
        runes = list(collection.data)  # Python str indexes by codepoint, like upstream's rune indexing
        if idx < 0 or idx > len(runes):
            raise ArturoError(
                "Index Error", f"Index out of bounds: {idx} (string holds {len(runes)} characters)")
        runes.insert(idx, value.data)
        collection = V.String("".join(runes))
    elif collection.kind == "dictionary":
        key = index.data if isinstance(index, (V.String, V.Word, V.Literal,
                                               V.Label)) else V.to_string(index)
        collection.data[str(key)] = value
    else:
        fail("cannot insert into non-collection", "Type Error")
    if setter:
        setter(collection)
    return collection


@impl("prepend")
def _prepend(ev, args):
    collection, value = args
    setter = None
    collection, setter = inplace(ev, collection)
    if collection.kind in ("block", "inline"):
        if isinstance(value, V.Block):
            collection.data[0:0] = value.data
        else:
            collection.data.insert(0, value)
        result = collection
    elif collection.kind == "string":
        result = V.String(V.to_string(value) + collection.data)
    else:
        fail("cannot prepend to non-collection", "Type Error")
    if setter:
        setter(result)
    return result


# ---------------------------------------------------------------------------
# size / first / last / keys / values
# ---------------------------------------------------------------------------
@impl("size")
def _size(ev, args):
    value = args[0]
    if value.kind == "range":
        return V.Integer(len(range_values(value)))
    return V.Integer(collection_size(value))


@impl("first")
def _first(ev, args):
    value = args[0]
    n = attr(ev, "n", None)
    if n is not None:
        count = to_int(n)
        if value.kind == "string":
            return V.String(value.data[:count])
        return V.Block(_items_of(ev, value)[:count])
    items = _items_of(ev, value)
    if not items:
        return V.NULL
    return items[0]


@impl("last")
def _last(ev, args):
    value = args[0]
    n = attr(ev, "n", None)
    if n is not None:
        count = to_int(n)
        if value.kind == "string":
            return V.String(value.data[-count:] if count else "")
        return V.Block(_items_of(ev, value)[-count:] if count else [])
    items = _items_of(ev, value)
    if not items:
        return V.NULL
    return items[-1]


def _items_of(ev, value: V.Value) -> List[V.Value]:
    k = value.kind
    if k in ("block", "inline"):
        return value.data
    if k == "string":
        return [V.Char(c) for c in value.data]
    if k == "dictionary":
        return [V.Block([V.String(key), val]) for key, val in value.data.items()]
    if k == "object":
        return [V.Block([V.String(key), val]) for key, val in value.data.items()]
    if k == "range":
        return [V.Integer(i) for i in range_values(value)]
    if k == "binary":
        return [V.Integer(b) for b in value.data]
    return [value]


@impl("keys")
def _keys(ev, args):
    value = args[0]
    if value.kind in ("dictionary", "object"):
        return V.Block([V.String(k) for k in value.data.keys()])
    fail("cannot get keys of non-dictionary", "Type Error")


@impl("values")
def _values(ev, args):
    value = args[0]
    if value.kind in ("dictionary", "object"):
        return V.Block(list(value.data.values()))
    fail("cannot get values of non-dictionary", "Type Error")


def _has_key_values(d: V.Value, key: V.Value) -> bool:
    name = key.data if isinstance(key, (V.Literal, V.Word, V.String)) else V.to_string(key)
    if d.kind in ("dictionary", "object", "environment"):
        return name in d.data
    return False


@pyword(name="hasKey?")
def has_key(d: V.Value, key: V.Value) -> bool:
    """check whether a dictionary defines a key (pyart extension)"""
    return _has_key_values(d, key)


@impl("key?")
def _key_q(ev, args):
    d, key = args
    return V.Logical(_has_key_values(d, key))


# ---------------------------------------------------------------------------
# get / set
# ---------------------------------------------------------------------------
@impl("get")
def _get(ev, args):
    return get_value(ev, args[0], args[1])


@impl("set")
def _set(ev, args):
    container, key, value = args
    if isinstance(container, (V.Literal, V.PathLiteral)):
        getter, setter = ev.inplace_target(container)
        container = getter()
        set_value(ev, container, key, value)
        setter(container)
        return value
    set_value(ev, container, key, value)
    return value


# ---------------------------------------------------------------------------
# searching
# ---------------------------------------------------------------------------
def _member_set(collection: V.Block):
    """Cached set of members for big blocks (membership tests are hot).

    The cache is keyed on the *identity* of the item list plus its length and
    in-place mutation counter, so replacing elements without changing the
    length (``b\\0: x``) invalidates it.  Members are keyed with
    :func:`arturo.values.eq_key`, which follows Arturo's equality rules
    (``1 = 1.0``), unlike ``value_key``.
    """
    data = collection.data
    if len(data) < 64:
        return None
    cache = getattr(collection, "_member_cache", None)
    if (cache is not None and cache[0] is data and cache[1] == len(data)
            and cache[2] == getattr(data, "version", None)):
        return cache[3]
    try:
        members = {V.eq_key(x) for x in data}
    except TypeError:
        members = None
    collection._member_cache = (data, len(data), getattr(data, "version", None), members)
    return members


def _block_contains(collection: V.Block, value: V.Value) -> bool:
    members = _member_set(collection)
    if members is not None:
        try:
            return V.eq_key(value) in members
        except TypeError:
            pass
    return any(V.same_value(x, value) for x in collection.data)


def _contains_at(collection, value, index) -> bool:
    """``.at: n`` - the nth element of the collection must equal ``value``.

    For strings this is a substring anchored at position ``n`` (``at:0`` of
    ``"hello"`` for ``"he"`` is true).  Out-of-range positions are false
    (the reference runtime itself gets stuck in an endless loop there)."""
    i = to_int(index)
    k = collection.kind
    if i < 0:
        return False
    if k in ("block", "inline"):
        return i < len(collection.data) and V.same_value(collection.data[i], value)
    if k == "string":
        return collection.data.startswith(V.to_string(value), i)
    if k in ("dictionary", "object"):
        items = list(collection.data.values())
        return i < len(items) and V.same_value(items[i], value)
    if k == "range":
        vals = list(range_values(collection))
        return i < len(vals) and V.same_value(V.Integer(vals[i]), value)
    if k == "binary":
        return i < len(collection.data) and collection.data[i] == to_int(value)
    return False


def _contains_value(node, value) -> bool:
    """Recursive member test (``.deep``); matches the node itself or any
    nested block/dictionary/object inside it."""
    if V.same_value(node, value):
        return True
    if isinstance(node, V.Block):
        return any(_contains_value(x, value) for x in node.data)
    if isinstance(node, (V.Dictionary, V.Object)):
        return any(_contains_value(x, value) for x in node.data.values())
    return False


@impl("contains?")
def _contains(ev, args):
    collection, value = args
    k = collection.kind
    at = attr(ev, "at", None)
    deep = attr_present(ev, "deep") is not MISSING
    if at is not None:
        return V.Logical(_contains_at(collection, value, at))
    if deep:
        if isinstance(collection, V.Block):
            return V.Logical(any(_contains_value(x, value) for x in collection.data))
        if isinstance(collection, (V.Dictionary, V.Object)):
            return V.Logical(any(_contains_value(x, value) for x in collection.data.values()))
        # strings/ranges/binaries have no nested structure
        return V.Logical(_shallow_contains(collection, value))
    return V.Logical(_shallow_contains(collection, value))


def _shallow_contains(collection, value) -> bool:
    k = collection.kind
    if k in ("block", "inline"):
        return _block_contains(collection, value)
    if k == "string":
        if isinstance(value, V.Regex):
            return value.compiled.search(collection.data) is not None
        return V.to_string(value) in collection.data
    if k in ("dictionary", "object"):
        name = value.data if isinstance(value, (V.Literal, V.Word, V.String)) else V.to_string(value)
        return name in collection.data
    if k == "range":
        return (V.same_value(collection, value) or
                any(V.same_value(V.Integer(i), value) for i in range_values(collection)))
    if k == "null":
        return False
    if k == "binary":
        if value.kind == "binary":
            return value.data in collection.data
        return bytes([to_int(value)]) in collection.data
    return False


@impl("in?")
def _in(ev, args):
    return _contains(ev, [args[1], args[0]])


@impl("index")
def _index(ev, args):
    collection, value = args
    if collection.kind == "string":
        needle = V.to_string(value)
        found = collection.data.find(needle)
        return V.Integer(found) if found >= 0 else V.NULL
    if collection.kind in ("block", "inline") and len(collection.data) >= 64:
        data = collection.data
        try:
            needle = V.eq_key(value)
        except TypeError:
            needle = None
        if needle is not None:
            cache = getattr(collection, "_index_cache", None)
            if (cache is None or cache[0] is not data or cache[1] != len(data)
                    or cache[2] != getattr(data, "version", None)):
                table = {}
                try:
                    for i, item in enumerate(data):
                        table.setdefault(V.eq_key(item), i)
                except TypeError:
                    table = None
                cache = (data, len(data), getattr(data, "version", None), table)
                collection._index_cache = cache
            table = cache[3]
            if table is not None:
                found = table.get(needle)
                return V.Integer(found) if found is not None else V.NULL
    items = _items_of(ev, collection)
    for i, item in enumerate(items):
        if V.same_value(item, value):
            return V.Integer(i)
    return V.NULL


@impl("empty?")
def _empty_q(ev, args):
    value = args[0]
    if value.kind in ("null", "nothing", "void"):
        return V.Logical(True)
    return V.Logical(collection_size(value) == 0)


@impl("empty")
def _empty(ev, args):
    value = args[0]
    setter = None
    value, setter = inplace(ev, value)
    if value.kind in ("block", "inline"):
        value.data.clear()
        result = value
    elif value.kind == "dictionary":
        value.data.clear()
        result = value
    elif value.kind == "string":
        result = V.String("")
    else:
        fail("cannot empty value", "Type Error")
    if setter:
        setter(result)
    return result


# ---------------------------------------------------------------------------
# slicing / reversing / sorting
# ---------------------------------------------------------------------------
@impl("slice")
def _slice(ev, args):
    collection, offset, length = args
    kind = collection.kind
    if kind == "string":
        # characters are code points, so a string slice is a plain str slice
        data = collection.data
        start = offset.data if offset.__class__ is V.Integer else to_int(offset)
        end = len(data) if length is None else (
            length.data if length.__class__ is V.Integer else to_int(length)) + 1
        if start < 0:
            start += len(data)
        return V.String(data[start:end])
    items = _items_of(ev, collection)
    start = to_int(offset)
    if length is None:
        end = len(items)
    else:
        end = to_int(length) + 1
    if start < 0:
        start += len(items)
    return V.Block(items[start:end])


@impl("reverse")
def _reverse(ev, args):
    value = args[0]
    setter = None
    value, setter = inplace(ev, value)
    if value.kind in ("block", "inline"):
        value.data.reverse()
        result = value
    elif value.kind == "string":
        result = V.String(value.data[::-1])
    elif value.kind == "dictionary":
        result = V.Dictionary(dict(reversed(list(value.data.items()))))
    else:
        result = value
    if setter:
        setter(result)
    return result


def sort_key(parts):
    def key(value):
        return _sort_key_value(value, parts)

    return key


def _sort_key_value(value: V.Value, parts=None, sensitive: bool = False):
    if parts:
        for part in parts:
            value = get_value(None, value, part)
    if is_num(value):
        return (0, to_number(value))
    if value.kind == "string":
        return (1, value.data if sensitive else value.data.lower())
    if value.kind == "char":
        return (1, value.data if sensitive else value.data.lower())
    if value.kind == "logical":
        return (2, 1 if value.data else 0)
    return (3, V.to_string(value))


@impl("sort")
def _sort(ev, args):
    collection = args[0]
    setter = None
    collection, setter = inplace(ev, collection)

    descending = attr_true(ev, "descending")
    # ``sort`` is case-insensitive unless ``.sensitive`` is given
    sensitive = attr_true(ev, "sensitive")
    by = attr(ev, "by", None)
    by_values = attr_true(ev, "values")

    key_parts = None
    if by is not None:
        if isinstance(by, (V.Literal, V.String, V.Char, V.Word, V.Integer)):
            key_parts = [by]
        elif isinstance(by, V.Block):
            key_parts = list(by.data)

    def keyfunc(item):
        target = item
        if key_parts:
            for part in key_parts:
                target = get_value(ev, target, part)
            return _sort_key_value(target, sensitive=sensitive)
        if is_num(item):
            return (0, to_number(item))
        if item.kind in ("string", "char"):
            text = item.data
            return (1, text if sensitive else text.lower())
        if item.kind == "logical":
            return (2, 1 if item.data is True else (0 if item.data is False else -1))
        if item.kind in ("block", "inline"):
            return (3, tuple(_sort_key_value(x) for x in item.data))
        return (4, V.to_string(item))

    if collection.kind in ("block", "inline"):
        if key_parts:
            # ``sort.by: 'field`` works on dictionaries/objects by fetching
            # the key from every item, whether it is an object, a dictionary
            # or plain data (upstream: sortedByKey fetches the key once per
            # item and sorts by cmp of the fetched values)
            from functools import cmp_to_key
            from . import compare as _cmp

            def _by_key(item):
                target = item
                for part in key_parts:
                    target = get_value(ev, target, part)
                return target

            collection.data.sort(
                key=cmp_to_key(lambda a, b: _cmp(_by_key(a), _by_key(b), sensitive, ev)),
                reverse=descending)
        elif any(item.kind == "object" for item in collection.data):
            # objects order through their prototype's ``compare`` method
            # (upstream's CompareM magic); a stable, total fallback otherwise
            from functools import cmp_to_key
            from . import compare as _cmp
            from . import object_compare as _ocmp

            def _cmp_all(a, b):
                if a.kind == "object" and b.kind == "object":
                    return _ocmp(ev, a, b)
                return _cmp(a, b, sensitive, ev)

            collection.data.sort(key=cmp_to_key(_cmp_all), reverse=descending)
        else:
            collection.data.sort(key=keyfunc, reverse=descending)
        result = collection
    elif collection.kind == "dictionary":
        if by_values:
            items = sorted(collection.data.items(), key=lambda kv: keyfunc(kv[1]), reverse=descending)
        else:
            items = sorted(collection.data.items(), key=lambda kv: keyfunc(V.String(kv[0])), reverse=descending)
        result = V.Dictionary(dict(items))
    else:
        fail("cannot sort value", "Type Error")

    if setter:
        setter(result)
    return result


@impl("sorted?")
def _sorted_q(ev, args):
    items = _items_of(ev, args[0])
    for a, b in zip(items, items[1:]):
        if compare(a, b, ev=ev) > 0:
            return V.Logical(False)
    return V.Logical(True)


@impl("shuffle")
def _shuffle(ev, args):
    value = args[0]
    setter = None
    value, setter = inplace(ev, value)
    if value.kind in ("block", "inline"):
        _random.shuffle(value.data)
        result = value
    elif value.kind == "string":
        chars = list(value.data)
        _random.shuffle(chars)
        result = V.String("".join(chars))
    else:
        fail("cannot shuffle value", "Type Error")
    if setter:
        setter(result)
    return result


@impl("unique")
def _unique(ev, args):
    arg = args[0]
    cls = arg.__class__
    if cls is not V.Literal and cls is not V.PathLiteral:
        # a plain argument is never mutated, so skip the defensive copy
        if arg.kind not in ("block", "inline"):
            fail("cannot get unique items of non-block", "Type Error")
        return V.Block(_dedupe(arg.data))
    value, setter = inplace(ev, arg)
    if value.kind not in ("block", "inline"):
        fail("cannot get unique items of non-block", "Type Error")
    value.data[:] = _dedupe(value.data)
    if setter:
        setter(value)
    return value


@pyword(name="distinct")
def distinct(ev: "Evaluator", x: V.Value) -> V.Value:
    """return the collection with duplicates removed (pyart alias of `unique`)"""
    return _unique(ev, [x])


@impl("flatten")
def _flatten(ev, args):
    """Flatten nested blocks (deep by default, ``.once`` for one level)."""
    value = args[0]
    depth = attr(ev, "depth", None)
    limit = to_int(depth) if depth is not None else -1
    if attr_true(ev, "once"):
        limit = 1
    # Level-by-level expansion: list operations are C-level, so this beats a
    # Python-level recursive walk over every item.
    level = list(_items_of(ev, value))
    depth = 0
    while True:
        nxt: List[V.Value] = []
        extend = nxt.extend
        append = nxt.append
        nested = False
        expand = limit < 0 or depth < limit
        for item in level:
            if item.kind == "block" or item.kind == "inline":
                data = item.data
                if not data:
                    continue
                if expand:
                    extend(data)
                    nested = True
                    continue
            append(item)
        if not nested:
            return V.Block(nxt)
        level = nxt
        depth += 1


@impl("repeat")
def _repeat(ev, args):
    value, count = args[0], args[1]
    n = to_int(count)
    if value.kind == "string":
        return V.String(value.data * n)
    if value.kind in ("block", "inline"):
        return V.Block(value.data * n)
    if value.kind == "char":
        return V.String(value.data * n)
    return V.Block([value] * n)


@impl("range")
def _range(ev, args):
    a, b = args[0], args[1]
    step = attr(ev, "step", None)
    n = to_int(step) if step is not None else 1
    def bound(value):
        if value.kind == "floating" and value.data in (float("inf"), float("-inf")):
            return value.data
        return to_int(value)

    _NUMERIC_KINDS = ("integer", "floating", "rational")
    numeric = a.kind in _NUMERIC_KINDS and b.kind in _NUMERIC_KINDS
    if isinstance(a, V.Range):
        return V.Range(a.start, a.stop, n, getattr(a, "numeric", True),
                       getattr(a, "char", False))
    char = a.kind == "char" and b.kind == "char"
    return V.Range(bound(a), bound(b), n, numeric, char)


def _fill(dims: List[int], value: V.Value, level: int = 0) -> V.Block:
    if level >= len(dims):
        return V.copy_value(value)
    return V.Block([_fill(dims, value, level + 1) for _ in range(dims[level])])


def _array_values(ev, args):
    value = args[0]
    of = attr(ev, "of", None)
    if of is not None:
        if of.kind in ("block", "inline"):
            dims = [to_int(x) for x in of.data]
        else:
            dims = [to_int(of)]
        return _fill(dims, value)
    if isinstance(value, V.Block):
        return V.Block(ev.collect_block(value))
    if value.kind == "range":
        from .iterators import range_values

        return V.Block([V.Integer(i) for i in range_values(value)])
    return V.Block([value])


@impl("array")
def _array(ev, args):
    return _array_values(ev, args)


# ---------------------------------------------------------------------------
# set operations
# ---------------------------------------------------------------------------


def _dedupe(items):
    """Remove duplicates keeping the first occurrence (O(n) for keyable values)."""
    seen = set()
    out = []
    try:
        for item in items:
            key = V.eq_key(item)
            if key not in seen:
                seen.add(key)
                out.append(item)
        return out
    except TypeError:
        pass
    out: List[V.Value] = []
    for item in items:
        if not any(V.same_value(item, x) for x in out):
            out.append(item)
    return out


# ---------------------------------------------------------------------------
# zip / unzip / tally / total / rotate / clip
# ---------------------------------------------------------------------------


@impl("tally")
def _tally(ev, args):
    items = _items_of(ev, args[0])
    result = V.Dictionary({})
    for item in items:
        key = V.to_string(item)
        if key in result.data:
            result.data[key] = V.Integer(to_int(result.data[key]) + 1)
        else:
            result.data[key] = V.Integer(1)
    return result


@pyword(name="total")
def total(ev: "Evaluator", x: V.Value) -> int:
    """count the items of a collection (pyart extension)"""
    return len(_items_of(ev, x))


@impl("rotate")
def _rotate(ev, args):
    collection, amount = args[0], args[1]
    items = _items_of(ev, collection)
    if not items:
        return collection
    n = to_int(amount) % len(items)
    if attr_true(ev, "left"):
        rotated = items[n:] + items[:n]
    else:
        rotated = items[-n:] + items[:-n] if n else items[:]
    if collection.kind == "string":
        return V.String("".join(V.to_string(x) for x in rotated))
    return V.Block(rotated)


@pyword(name="clip")
def clip(ev: "Evaluator", collection: V.Value, minimum: V.Value, maximum: V.Value) -> V.Value:
    """clamp every numeric item of a collection into [MINIMUM, MAXIMUM] (pyart extension)"""
    out = []
    for item in _items_of(ev, collection):
        value = to_number(item)
        if value < to_number(minimum):
            item = minimum
        elif value > to_number(maximum):
            item = maximum
        out.append(item)
    return V.Block(out)


@impl("sample")
def _sample(ev, args):
    items = _items_of(ev, args[0])
    if not items:
        return V.NULL
    return _random.choice(items)


@impl("permutate")
def _permutate(ev, args):
    from itertools import permutations, combinations

    items = _items_of(ev, args[0])
    size = attr(ev, "size", None)
    kind = attr(ev, "exact", None)
    n = len(items) if size is None else to_int(size)
    if attr_true(ev, "combinations") or kind is not None:
        combos = combinations(items, n)
    else:
        combos = permutations(items, n)
    return V.Block([V.Block(list(c)) for c in combos])


def _take_text(collection, chunk):
    if collection.kind == "string":
        return V.String("".join(V.to_string(x) for x in chunk))
    if collection.kind in ("block", "inline"):
        return V.Block(list(chunk))
    return V.Block(list(chunk))


@builtin("take", arity=2, attrs=["last", "times"])
def _take(ev, args):
    collection = args[0]
    value, setter = inplace(ev, collection)
    times = attr(ev, "times", None)
    n = to_int(args[1]) if len(args) > 1 else (to_int(times) if times is not None else 1)
    last = attr_true(ev, "last")
    items = _items_of(ev, value)
    chunk = items[-n:] if last else items[:n]
    result = _take_text(value, chunk)
    if setter:
        setter(result)
    return result


@builtin("drop", arity=1, attrs=["last", "times"])
def _drop(ev, args):
    collection = args[0]
    value, setter = inplace(ev, collection)
    times = attr(ev, "times", None)
    n = to_int(times) if times is not None else 1
    last = attr_true(ev, "last")
    items = _items_of(ev, value)
    if n < 0:
        chunk = items[:n] if not last else items[:len(items) + n]
    else:
        chunk = items[:-n] if last else items[n:]
    result = _take_text(value, chunk)
    if setter:
        setter(result)
    return result


@impl("chop")
def _chop(ev, args):
    value = args[0]
    setter = None
    value, setter = inplace(ev, value)
    if value.kind in ("block", "inline") and value.data:
        value.data.pop()
        result = value
    elif value.kind == "string":
        result = V.String(value.data[:-1])
    else:
        result = value
    if setter:
        setter(result)
    return result


@impl("extend")
def _extend(ev, args):
    a, b = args[0], args[1]
    if a.kind in ("literal", "pathliteral"):
        # in-place form: `extend 'path dict` merges into the bound value
        # (upstream: mutate ``InPlaced.d`` and push nothing)
        if b.kind not in ("dictionary", "object"):
            fail("cannot extend value", "Type Error")
        getter, setter = ev.inplace_target(a)
        target = getter()
        if not isinstance(target, (V.Dictionary, V.Object)):
            fail("cannot extend value", "Type Error")
        for k, v in b.data.items():
            target.data[k] = v
        setter(target)
        return VOID
    if a.kind in ("dictionary", "object") and b.kind in ("dictionary", "object"):
        a.data.update(b.data)
        return a
    if a.kind in ("block", "inline") and b.kind in ("block", "inline"):
        a.data.extend(b.data)
        return a
    fail("cannot extend value", "Type Error")


@impl("squeeze")
def _squeeze(ev, args):
    """Collapse adjacent duplicate elements."""
    value = args[0]
    if value.kind == "string":
        out = []
        for ch in value.data:
            if not out or out[-1] != ch:
                out.append(ch)
        return V.String("".join(out))
    items = _items_of(ev, value)
    out = []
    for item in items:
        if not out or not V.same_value(out[-1], item):
            out.append(item)
    return V.Block(out)


@builtin("pop", arity=1, attrs=["n"])
def _pop(ev, args):
    value, setter = inplace(ev, args[0])
    n = attr(ev, "n", None)
    count = to_int(n) if n is not None else 1
    if value.kind in ("block", "inline"):
        taken = value.data[-count:]
        del value.data[-count:]
        if setter:
            setter(value)
        if n is None:
            return taken[-1] if taken else V.NULL
        return V.Block(taken)
    if value.kind == "string":
        taken = value.data[-count:]
        value.data = value.data[:-count]
        if setter:
            setter(value)
        if n is None:
            return V.Char(taken[-1]) if taken else V.String("")
        return V.String(taken)
    fail("cannot pop from value", "Type Error")


@pyword(name="dump")
def dump(x: V.Value) -> V.Value:
    """identity - evaluate to the given value (pyart extension)"""
    return x

@builtin("dictionary", arity=1)
def _dictionary(ev, args):
    value = args[0]
    if value.kind == "dictionary":
        return value
    if not isinstance(value, V.Block):
        fail("cannot convert to dictionary", "Type Error")
    if attr_true(ev, "raw"):
        raw = V.Dictionary({})
        items = value.data
        index = 0
        while index + 1 < len(items):
            key = items[index]
            name = key.data if isinstance(key, (V.Word, V.Literal, V.String,
                                                V.Label, V.Symbol)) else V.to_string(key)
            raw.data[name] = items[index + 1]
            index += 2
        return raw
    result = V.Dictionary({})
    items = value.data
    i = 0
    while i < len(items):
        item = items[i]
        if not isinstance(item, V.Label):
            i += 1
            continue
        key = item.data
        j = i + 1
        group: List[V.Value] = []
        while j < len(items) and not isinstance(items[j], V.Label):
            group.append(items[j])
            j += 1
        if not group:
            result.data[key] = V.NULL
        elif len(group) == 1 and isinstance(group[0], (V.Block, V.Inline)):
            # blocks are lazy values: they are *not* executed here
            result.data[key] = group[0]
        else:
            result.data[key] = ev.do_block(V.Block(group))
        i = j
    return result

@impl("combine")
def _combine(ev, args):
    """All combinations of the given block (``.by`` / ``.repeated``)."""
    import itertools

    collection = args[0]
    items = (list(collection.data) if collection.kind in ("block", "inline")
             else seq_of(collection))
    by = attr(ev, "by", None)
    size = to_int(by) if by is not None else len(items)
    if size < 0:
        size = 0
    if attr_true(ev, "repeated"):
        combos = list(itertools.combinations_with_replacement(items, size))
    else:
        combos = list(itertools.combinations(items, size))
    if attr_true(ev, "count"):
        return V.Integer(len(combos))
    return V.Block([V.Block(list(c)) for c in combos])

@impl("couple")
def _couple(ev, args):
    a, b = args[0], args[1]
    left = list(a.data) if a.kind in ("block", "inline") else [a]
    right = list(b.data) if b.kind in ("block", "inline") else [b]
    return V.Block([V.Block([x, y]) for x, y in zip(left, right)])

@impl("decouple")
def _decouple(ev, args):
    """Transpose a block of blocks: ``[[1 2] [3 4]]`` => ``[[1 3] [2 4]]``."""
    block = args[0]
    if not isinstance(block, V.Block):
        return V.Block([block])
    rows = [list(r.data) if isinstance(r, V.Block) else [r] for r in block.data]
    if not rows:
        return V.Block([])
    width = min(len(rows), min(len(r) for r in rows))
    return V.Block([V.Block([r[i] for r in rows]) for i in range(width)])

@impl("min")
def _min(ev, args):
    from . import compare

    value = args[0]
    items = value.data if isinstance(value, V.Block) else [value]
    if not items:
        return V.NULL
    best = items[0]
    for item in items[1:]:
        if compare(item, best, ev=ev) < 0:
            best = item
    return best

@impl("max")
def _max(ev, args):
    from . import compare

    value = args[0]
    items = value.data if isinstance(value, V.Block) else [value]
    if not items:
        return V.NULL
    best = items[0]
    for item in items[1:]:
        if compare(item, best, ev=ev) > 0:
            best = item
    return best

_pred("zero?", lambda x: x == 0)

_pred("one?", lambda x: x == 1)

@impl("one?")
def _one_q(ev, args):
    value = args[0]
    if value.kind in ("block", "inline"):
        return V.Logical(len(value.data) == 1)
    if value.kind in ("dictionary", "object"):
        return V.Logical(len(value.data) == 1)
    if is_num(value):
        return V.Logical(to_number(value) == 1)
    if value.kind == "null":
        return V.Logical(False)
    return V.Logical(True)

@impl("zero?")
def _zero(ev, args):
    value = args[0]
    return V.Logical(is_num(value) and to_number(value) == 0)

@impl("split")
def _split_builtin(ev, args):
    return _split(ev, args)


def _split(ev, args):
    """`split` - split a collection/string into parts (see Collections.nim)."""
    text = args[0]
    by = attr(ev, "by", None)
    words = attr_true(ev, "words")
    lines = attr_true(ev, "lines")
    whitespace = attr_true(ev, "whitespace")
    regex = attr(ev, "regex", None)
    every = attr(ev, "every", None)
    at = attr(ev, "at", None)
    want_path = attr_true(ev, "path")

    if every is not None:
        n = to_int(every)
        if n <= 0:
            n = 1
        if text.kind in ("block", "inline"):
            items = list(text.data)
            return V.Block([V.Block(items[i:i + n]) for i in range(0, len(items), n)])
        s = V.to_string(text)
        return V.Block([V.String(s[i:i + n]) for i in range(0, len(s), n)])

    if at is not None:
        index = to_int(at)
        if text.kind in ("block", "inline"):
            items = list(text.data)
            return V.Block([V.Block(items[:index]), V.Block(items[index:])])
        s = V.to_string(text)
        return V.Block([V.String(s[:index]), V.String(s[index:])])

    s = V.to_string(text)

    if by is not None:
        if isinstance(by, V.Regex):
            return V.Block([V.String(x) for x in by.compiled.split(s)])
        if by.kind in ("block", "inline"):
            # split on any of the given separators (longest match first)
            seps = sorted((V.to_string(sep) for sep in by.data), key=len, reverse=True)
            seps = [x for x in seps if x]
            if not seps:
                return V.Block([V.String(s)])
            pattern = "|".join(_re.escape(x) for x in seps)
            parts = _re.split(pattern, s)
            return V.Block([V.String(x) for x in parts if x != ""])
        sep = V.to_string(by)
        if sep == "":
            return V.Block([V.String(c) for c in s])
        return V.Block([V.String(x) for x in s.split(sep)])

    if regex is not None:
        pattern = regex.compiled if isinstance(regex, V.Regex) else _re.compile(V.to_string(regex))
        return V.Block([V.String(x) for x in pattern.split(s)])
    if words:
        return V.Block([V.String(x) for x in s.split()])
    if lines:
        return V.Block([V.String(x) for x in s.splitlines()])
    if whitespace:
        return V.Block([V.String(x) for x in s.split()])
    if want_path:
        import os

        return V.Block([V.String(part) for part in s.split(os.sep) if part])
    # no criteria: split into single-character strings
    return V.Block([V.String(c) for c in s])
