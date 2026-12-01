"""
iterators.py - loop / map / select / filter / fold / arrange and friends.

Arturo iterators all share the same shape::

    <iterator> collection params action

where ``params`` is a :literal (``'x``), a block of names (``[k v]``), an
inline block, ``ø``/``null`` for "no parameters".  The ``.with:`` attribute
injects an index (or key) parameter.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Dict, List, Optional

from .. import values as V
from ..evaluator import ArturoError, BreakSignal, ContinueSignal, MISSING, ReturnSignal
from . import *
from . import (VOID, attr, attr_true, collection_size, fail, impl, is_num,
               num_result, range_values, seq_of, to_int, to_number)
from . import _aggregate


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _hidden_fn_params(ev, names):
    """Hide function-valued symbols that clash with iterator parameters,
    the way upstream's evalIteratorBody deletes them while the body's
    translation is created. Returns a token for ``_unhide_fn_params``."""
    ua = ev.ctx.library.user_arities
    syms = ev.ctx.syms
    hidden_arities = {}
    hidden_syms = {}
    for n in dict.fromkeys(names):
        if n in ua:
            hidden_arities[n] = ua.pop(n)
        if isinstance(syms.get(n), V.Function):
            hidden_syms[n] = syms.pop(n)
    return (hidden_arities, hidden_syms)


def _unhide_fn_params(ev, token):
    hidden_arities, hidden_syms = token
    ua = ev.ctx.library.user_arities
    syms = ev.ctx.syms
    for n, v in hidden_arities.items():
        ua[n] = v
    for n, v in hidden_syms.items():
        syms[n] = v


def _prepare_action(ev, action, names):
    """Compile an iterator action block with function-named parameters
    hidden. Returns ``(tree, token)``; the caller must pass the token to
    ``_unhide_fn_params`` once it no longer needs the arity snapshot the
    tree was built with. (Restoring the hidden names *before* using the
    tree would invalidate the tree cache and force a rebuild with the
    functions visible again - which is exactly what upstream avoids by
    deleting them while the translation is created.)"""
    if not isinstance(action, V.Block):
        return None, None
    token = _hidden_fn_params(ev, names)
    try:
        return ev._tree_for(action), token
    except BaseException:
        _unhide_fn_params(ev, token)
        raise


@contextmanager
def protected(ev, names):
    """Protect (and later restore) the given symbol names.

    Names that collide with a Function symbol are *hidden* for the whole
    protected region: iterator parameters shadow functions of the same name -
    for the arity table at compile time (the block is compiled with the
    function hidden) and for every read until the parameter is bound. This
    mirrors upstream's ``evalIteratorBody``, which deletes any such function
    from the symbol table while the body translation is created."""
    saved = {}
    for name in names:
        if name not in saved:
            saved[name] = ev.ctx.syms.get(name, MISSING)
    for name in names:
        if isinstance(ev.ctx.syms.get(name), V.Function):
            ev.ctx.syms.pop(name, None)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is MISSING:
                ev.ctx.syms.pop(name, None)
            else:
                ev.ctx.syms[name] = value


def param_names(params: V.Value) -> List[str]:
    """Extract iterator parameter names from the ``params`` argument."""
    if params is None:
        return []
    if isinstance(params, V.Null) or params.kind == "null":
        return []
    if isinstance(params, V.Symbol) and params.data in ("ø", "∅"):
        return []
    if isinstance(params, V.Literal):
        return [params.data]
    if isinstance(params, V.Word):
        return [params.data]
    if isinstance(params, V.Block):
        out = []
        for item in params.data:
            if isinstance(item, (V.Word, V.Literal)):
                out.append(item.data)
            elif isinstance(item, V.Label):
                out.append(item.data)
            elif isinstance(item, V.Symbol) and item.data in ("ø", "∅"):
                continue
            elif isinstance(item, V.Null):
                continue
        return out
    return []


class IntSeq:
    """Lazy ``list``-like sequence of Integers for ranges (avoids materialising)."""

    __slots__ = ("_range",)

    def __init__(self, rng):
        self._range = rng

    def __iter__(self):
        Integer = V.Integer
        for i in self._range:
            yield Integer(i)

    def __len__(self):
        return len(self._range)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [V.Integer(i) for i in self._range[index]]
        return V.Integer(self._range[index])

    def __reversed__(self):
        Integer = V.Integer
        for i in reversed(self._range):
            yield Integer(i)


class CharSeq:
    """Lazy sequence of :char values for character ranges (``'a'..'c'``)."""

    __slots__ = ("_range",)

    def __init__(self, rng):
        self._range = rng

    def __iter__(self):
        Char = V.Char
        for i in self._range:
            yield Char(chr(i))

    def __len__(self):
        return len(self._range)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [V.Char(chr(i)) for i in self._range[index]]
        return V.Char(chr(self._range[index]))

    def __reversed__(self):
        Char = V.Char
        for i in reversed(self._range):
            yield Char(chr(i))


class InfSeq:
    """Lazy sequence for infinite ranges (``1..∞``)."""

    __slots__ = ("start", "step")

    def __init__(self, start, step=1):
        self.start = start
        self.step = step

    def __iter__(self):
        Integer = V.Integer
        i = int(self.start)
        step = int(self.step)
        while True:
            yield Integer(i)
            i += step

    def __len__(self):
        return 10 ** 12

    def __getitem__(self, index):
        return V.Integer(int(self.start) + int(index) * int(self.step))


class ChunkSeq:
    """Lazy view of a sequence in groups of ``k`` items.

    Used for multi-parameter iterators over ranges: ``map 1..6 [x y]`` consumes
    the range two elements at a time.  A trailing partial group is dropped.
    """

    __slots__ = ("_seq", "_k", "_len")

    def __init__(self, seq, k: int):
        self._seq = seq
        self._k = k
        self._len = len(seq) // k if k > 0 else 0

    def __len__(self):
        return self._len

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[j] for j in range(*index.indices(self._len))]
        if index < 0:
            index += self._len
        off = index * self._k
        return V.Block([self._seq[off + j] for j in range(self._k)])

    def __iter__(self):
        for i in range(self._len):
            yield self[i]


def iter_values(ev, collection: V.Value, nparams: int = 1) -> List[V.Value]:
    """Expand the iterable into a list of item-values.

    With ``nparams >= 2`` dictionaries yield ``key`` + ``value`` inside a
    block so that ``loop dict [k v][...]`` works.
    """
    k = collection.kind
    if k == "range":
        start, stop, step = collection.data
        if isinstance(stop, float) and stop == float("inf"):
            base = InfSeq(int(start), int(step) if step else 1)
        elif isinstance(start, float) and start == float("-inf"):
            base = InfSeq(int(stop), -(int(step) if step else 1))
        elif getattr(collection, "char", False):
            base = CharSeq(range_values(collection))
        else:
            base = IntSeq(range_values(collection))
        return ChunkSeq(base, nparams) if nparams >= 2 else base
    if k in ("block", "inline"):
        items = list(collection.data)
        if nparams >= 2 and items:
            # ``loop [1 2 3 4] [a b][...]`` consumes the items in groups of
            # ``nparams``; a trailing partial group is dropped
            return [V.Block(items[i:i + nparams])
                    for i in range(0, len(items) - nparams + 1, nparams)]
        return items
    if k == "integer":
        items = [V.Integer(i) for i in range(1, collection.data + 1)]
        if nparams >= 2 and items:
            return [V.Block(items[i:i + nparams])
                    for i in range(0, len(items) - nparams + 1, nparams)]
        return items
    if k == "string":
        items = [V.Char(c) for c in collection.data]
        if nparams >= 2 and items:
            return [V.Block(items[i:i + nparams])
                    for i in range(0, len(items) - nparams + 1, nparams)]
        return items
    if k == "dictionary":
        if nparams >= 2:
            return [V.Block([V.String(key), val]) for key, val in collection.data.items()]
        return list(collection.data.values())
    if k == "object":
        if nparams >= 2:
            return [V.Block([V.String(key), val]) for key, val in collection.data.items()]
        return list(collection.data.values())
    if k == "binary":
        items = [V.Integer(b) for b in collection.data]
        if nparams >= 2 and items:
            return [V.Block(items[i:i + nparams])
                    for i in range(0, len(items) - nparams + 1, nparams)]
        return items
    if k == "null":
        return []
    fail(f"cannot iterate over {k}", "Type Error")


def _apply_item(ev, names: List[str], item: V.Value, index: Optional[str], i: int) -> None:
    if len(names) == 1:
        ev.ctx.set(names[0], item)
    elif len(names) >= 2:
        parts = item.data if isinstance(item, V.Block) else [item]
        for idx, val in enumerate(parts):
            if idx < len(names):
                ev.ctx.set(names[idx], val)
    if index is not None:
        ev.ctx.set(index, V.Integer(i))


def _is_pair(item: V.Value) -> bool:
    return False


def _inplace_iter(ev, collection, mode: str):
    """Resolve ``map 'arr ...``/``select 'arr ...``/``filter 'arr ...`` literal
    collections: iterate over the current value and store the resulting block
    back (upstream iterators mutate the variable in place)."""
    if mode in ("map", "select", "filter"):
        from . import inplace
        return inplace(ev, collection)
    return collection, None


def _with_index(ev) -> Optional[str]:
    """Resolve the ``.with:'name`` attribute to the parameter name, if any."""
    if not ev.ctx.attrs:
        return None
    counter = attr(ev, "with", None)
    return _counter_index(ev, counter)


def _counter_index(ev, counter) -> Optional[str]:
    if counter is None:
        return None
    if isinstance(counter, V.Literal):
        return counter.data
    if isinstance(counter, V.Word):
        return counter.data
    if isinstance(counter, V.Block) and counter.data:
        first = counter.data[0]
        if isinstance(first, (V.Literal, V.Word)):
            return first.data
    if isinstance(counter, V.Block) and len(counter.data) >= 2:
        first = counter.data[0]
        if isinstance(first, (V.Literal, V.Word)):
            return first.data
    return None


_MODE_CODE = {"map": 0, "select": 1, "filter": 2}


def _run(ev, args, mode: str):
    raw_collection, params, action = args[0], args[1], args[2]
    collection, setter = _inplace_iter(ev, raw_collection, mode)
    names = param_names(params)
    ctx_attrs = ev.ctx.attrs
    if ctx_attrs:
        counter = attr(ev, "with", None)
        index_name = _counter_index(ev, counter)
        forever = attr_true(ev, "forever")
    else:
        index_name = None
        forever = False

    if not isinstance(action, V.Block) and mode != "loop":
        fail("action must be a block", "Type Error")

    items = iter_values(ev, collection, len(names) if names else 1)
    protect = list(names) + ([index_name] if index_name else [])

    results: List[V.Value] = []
    last: V.Value = V.NULL

    # hoist the per-iteration work out of the loop: the action block is the
    # same tree for every item (built with function-named parameters hidden,
    # like upstream's evalIteratorBody)
    tree = None
    _token = None
    if isinstance(action, V.Block):
        tree, _token = _prepare_action(ev, action, names)
    if _token is not None:
        _unhide_fn_params(ev, _token)
    body = None
    if tree is not None and len(tree.children) == 1:
        body = tree.children[0].fast
    eval_node = ev.eval_node
    ctx = ev.ctx
    syms = ctx.syms
    single_name = names[0] if len(names) == 1 else None
    mcode = _MODE_CODE.get(mode, -1)
    is_true = V.is_true
    body_uses_stack = mode == "loop" and body is not None and _tree_mentions_stack(tree)

    # ``chdir``-style protection of the iterator parameters, without paying
    # for a generator-based context manager on every call
    saved = {}
    for name in protect:
        if name not in saved:
            saved[name] = syms.get(name, MISSING)
    try:
        # ---- compiled path: whole loop as one generated function --------
        if (tree is not None and tree.children and single_name is not None
                and not forever and not ctx.unscoped
                and items.__class__ is not InfSeq
                and (mcode >= 0 or (mode == "loop" and not ctx.collectors
                                    and not body_uses_stack))):
            wrap_int = items.__class__ is IntSeq
            plan = ev.ast_module.iterator_plan(tree, mode, single_name, wrap_int,
                                               index_name, ev._tree_for)
            if plan is not None:
                seq = items._range if wrap_int else items
                result = plan(ev, seq)
                if mcode >= 0:
                    result = V.Block(result)
                    if setter:
                        setter(result)
                    return result
                return result

        # ---- tight path: one statement, one parameter, no index ----------
        if (body is not None and single_name is not None and index_name is None
                and not forever and mcode >= 0 and not ctx.unscoped):
            append = results.append
            for item in _fast_iter(items):
                syms[single_name] = item
                try:
                    value = body(ev)
                except BreakSignal:
                    break
                except ContinueSignal:
                    continue
                if value is None:
                    value = eval_node(tree)
                if mcode == 0:
                    append(value)
                elif is_true(value):
                    if mcode == 1:
                        append(item)
                elif mcode == 2:
                    append(item)
            if mcode == 0 or mcode == 1 or mcode == 2:
                result = V.Block(results)
                if setter:
                    setter(result)
                return result

        # ---- general path ------------------------------------------------
        items_len = len(items)
        loop_body = mode == "loop"
        outer_unscoped = ctx.unscoped
        if loop_body:
            ctx.unscoped = True
        try:
            i = 0
            while True:
                if i >= items_len:
                    if not forever or not items_len:
                        break
                    i = 0
                item = items[i]
                if single_name is not None and index_name is None:
                    syms[single_name] = item
                else:
                    _apply_item(ev, names, item, index_name, i)
                try:
                    if body is not None and not loop_body and not ctx.unscoped:
                        value = body(ev)
                        if value is None:
                            value = eval_node(tree)
                    elif tree is not None:
                        value = eval_node(tree)
                    elif loop_body:
                        value = ev.do_block_unscoped(action)
                    else:
                        value = ev.do_block(action)
                except BreakSignal:
                    break
                except ContinueSignal:
                    i += 1
                    continue
                last = value
                if mcode == 0:
                    results.append(value)
                elif mcode == 1:
                    if is_true(value):
                        results.append(item)
                elif mcode == 2:
                    # Arturo's `filter` *omits* the items that satisfy the
                    # condition (see Iterators.nim: `if isFalse(popped)`)
                    if not is_true(value):
                        results.append(item)
                i += 1
        finally:
            ctx.unscoped = outer_unscoped
    finally:
        for name, value in saved.items():
            if value is MISSING:
                syms.pop(name, None)
            else:
                syms[name] = value

    if mode == "map" or mode == "select" or mode == "filter":
        result = V.Block(results)
        if setter:
            setter(result)
        return result
    return last


def _tree_mentions_stack(tree) -> bool:
    """Does the loop body read the VM value stack (``stack``/``last``)?"""
    if tree is None:
        return False
    meta = tree.meta
    cached = meta.get("mentions_stack") if meta is not None else None
    if cached is not None:
        return cached
    pending = [tree]
    found = False
    while pending:
        node = pending.pop()
        if node.kind == "call" and node.name in ("stack", "last"):
            found = True
            break
        pending.extend(node.children)
    if meta is not None:
        meta["mentions_stack"] = found
    return found


def _fast_iter(items):
    """Iterate item values without a Python-level ``__getitem__`` per element."""
    if items.__class__ is IntSeq:
        return map(V.Integer, items._range)
    if items.__class__ is list:
        return items
    return iter(items)


def iter_loop(ev, args):
    return _run(ev, args, "loop")


@impl("loop")
def _loop(ev, args):
    return _run(ev, args, "loop")


@impl("map")
def _map(ev, args):
    return _run(ev, args, "map")


@impl("select")
def _select(ev, args):
    nth = attr(ev, "n", None)
    if nth is not None:
        collection, params, action = args[0], args[1], args[2]
        names = param_names(params)
        items = iter_values(ev, collection, len(names) if names else 1)
        want = to_int(nth)
        found = 0
        with protected(ev, names):
            for i, item in enumerate(items):
                _apply_item(ev, names, item, None, i)
                if V.is_true(ev.do_block(action)):
                    found += 1
                    if found == want:
                        return item
        return VOID
    first = attr(ev, "first", None)
    last = attr(ev, "last", None)
    if first is None and last is None:
        return _run(ev, args, "select")
    collection, params, action = args[0], args[1], args[2]
    names = param_names(params)
    items = iter_values(ev, collection, len(names) if names else 1)
    protect = list(names)
    selected: List[V.Value] = []
    want = 0
    if first is not None:
        want = 1 if (first.kind == "logical") else to_int(first)
    elif last is not None:
        want = 1 if (last.kind == "logical") else to_int(last)

    if first is not None:
        with protected(ev, protect):
            for i, item in enumerate(items):
                _apply_item(ev, names, item, None, i)
                if V.is_true(ev.do_block(action)):
                    selected.append(item)
                    if len(selected) >= want:
                        break
        return V.Block(selected)

    with protected(ev, protect):
        for i, item in enumerate(items):
            _apply_item(ev, names, item, None, i)
            if V.is_true(ev.do_block(action)):
                selected.append(item)
                if len(selected) > want:
                    selected.pop(0)
    return V.Block(selected)
    return selected[0] if selected else VOID


@impl("filter")
def _filter(ev, args):
    return _run(ev, args, "filter")


@impl("fold")
def _fold(ev, args):
    collection, params, action = args[0], args[1], args[2]
    names = param_names(params)
    index_name = _with_index(ev)
    seed = attr(ev, "seed", MISSING)
    right = attr_true(ev, "right")
    # the first parameter is the accumulator, the rest destructure each item
    items = iter_values(ev, collection, max(1, len(names) - 1))
    if right:
        if isinstance(items, InfSeq):
            fail("`fold.right` requires reversal/random-access; "
                 "materialize the iterator first", "Operation Error")
        items = list(items)
        items.reverse()

    if seed is MISSING:
        acc = _default_seed(collection)
    else:
        acc = seed

    with protected(ev, names + ([index_name] if index_name else [])):
        for i, item in enumerate(items):
            if right:
                # right fold: the *trailing* parameter is the accumulator,
                # the leading ones destructure each (reversed) item
                if len(names) >= 2:
                    _apply_item(ev, names[:-1], item, index_name, i)
                    ev.ctx.set(names[-1], acc)
                elif names:
                    ev.ctx.set(names[-1], acc)
                elif index_name is not None:
                    ev.ctx.set(index_name, V.Integer(i))
            else:
                if len(names) >= 2:
                    ev.ctx.set(names[0], acc)
                    _apply_item(ev, names[1:], item, index_name, i)
                elif names:
                    ev.ctx.set(names[0], acc)
                elif index_name is not None:
                    ev.ctx.set(index_name, V.Integer(i))
            try:
                acc = ev.do_block(action)
            except BreakSignal:
                break
            except ContinueSignal:
                continue
    return acc


def _default_seed(collection: V.Value) -> V.Value:
    """Seed-less fold default derived from the *first element's* kind
    (Iterators.nim fold: Char/String -> "", Floating -> 0.0, Block -> [], else 0)."""
    k = collection.kind
    if k == "string":
        return V.String("")
    if k in ("block", "inline"):
        first = collection.data[0] if collection.data else None
        return _seed_for_kind(first.kind if first is not None else "integer")
    if k == "range":
        start = collection.data[0]
        return V.Floating(0.0) if isinstance(start, float) else V.Integer(0)
    return V.Integer(0)


def _seed_for_kind(kind: str) -> V.Value:
    if kind in ("char", "string"):
        return V.String("")
    if kind == "floating":
        return V.Floating(0.0)
    if kind == "block":
        return V.Block([])
    return V.Integer(0)


@impl("arrange")
def _arrange(ev, args):
    collection, params, action = args[0], args[1], args[2]
    names = param_names(params)
    items = iter_values(ev, collection, len(names) if names else 1)
    out: List[V.Value] = []
    with protected(ev, names):
        for i, item in enumerate(items):
            _apply_item(ev, names, item, None, i)
            try:
                value = ev.do_block(action)
            except BreakSignal:
                break
            except ContinueSignal:
                continue
            if value is VOID:
                continue
            out.append(value)
    return V.Block(out)


@impl("collect")
def _collect(ev, args):
    collection, params, action = args[0], args[1], args[2]
    names = param_names(params)
    items = iter_values(ev, collection, len(names) if names else 1)
    out: List[V.Value] = []
    with protected(ev, names):
        for i, item in enumerate(items):
            _apply_item(ev, names, item, None, i)
            try:
                value = ev.do_block(action)
            except BreakSignal:
                break
            except ContinueSignal:
                continue
            out.append(value)
    return V.Block(out)


@impl("gather")
def _gather(ev, args):
    """Group items by the value the action returns, into a dictionary.

    ``gather [1 2 3 4 5] 'x [x % 2]`` => ``#[1:[1 3 5] 0:[2 4]]``; the action
    decides each item's key, keys keep first-seen order, values are blocks
    of the items that produced them.
    """
    collection, params, action = args[0], args[1], args[2]
    names = param_names(params)
    index_name = _with_index(ev)
    items = iter_values(ev, collection, len(names) if names else 1)
    groups: Dict[str, V.Block] = {}
    multi = len(names) >= 2
    with protected(ev, names + ([index_name] if index_name else [])):
        for i, item in enumerate(items):
            _apply_item(ev, names, item, index_name, i)
            try:
                key = ev.do_block(action)
            except BreakSignal:
                break
            except ContinueSignal:
                continue
            k = V.to_string(key)
            bucket = groups.get(k)
            if bucket is None:
                bucket = V.Block([])
                groups[k] = bucket
            bucket.data.extend(_group_elems(item, multi))
    return V.Dictionary(groups)


def _predicate_iter(ev, collection, params, action, mode: str):
    """Shared ``every?``/``some?`` loop, compiled when the action allows it."""
    names = param_names(params)
    index_name = _with_index(ev)
    items = iter_values(ev, collection, len(names) if names else 1)
    if not isinstance(action, V.Block):
        return None
    ctx = ev.ctx
    tree, _token = _prepare_action(ev, action, names)
    if _token is not None:
        _unhide_fn_params(ev, _token)
    single_name = names[0] if len(names) == 1 else None
    if (tree.children and single_name is not None
            and not ctx.collectors and items.__class__ is not InfSeq):
        wrap_int = items.__class__ is IntSeq
        plan = ev.ast_module.iterator_plan(tree, mode, single_name, wrap_int,
                                           index_name, ev._tree_for)
        if plan is not None:
            seq = items._range if wrap_int else items
            return V.Logical(plan(ev, seq))
    saved = {}
    for name in list(names) + ([index_name] if index_name else []):
        saved[name] = ctx.syms.get(name, MISSING)
    try:
        for i, item in enumerate(items):
            _apply_item(ev, names, item, index_name, i)
            truth = V.is_true(ev.do_block(action))
            if truth == (mode == "some"):
                return V.Logical(truth)
    finally:
        for name, value in saved.items():
            if value is MISSING:
                ctx.syms.pop(name, None)
            else:
                ctx.syms[name] = value
    return V.Logical(mode == "every")


@impl("every?")
def _every(ev, args):
    result = _predicate_iter(ev, args[0], args[1], args[2], "every")
    return V.Logical(True) if result is None else result


@impl("some?")
def _some(ev, args):
    result = _predicate_iter(ev, args[0], args[1], args[2], "some")
    return V.Logical(False) if result is None else result


# ---------------------------------------------------------------------------
# chunk / cluster / enumerate / combine
# ---------------------------------------------------------------------------
_UNSET = object()


def _group_elems(item: V.Value, multi: bool) -> List[V.Value]:
    """Flatten a grouped multi-parameter item; pass single items through."""
    if multi and isinstance(item, V.Block):
        return list(item.data)
    return [item]


def _hashable_key(key: V.Value):
    return (key.kind, V.to_string(key))


@impl("chunk")
def _chunk(ev, args):
    """Chunk *consecutive* items sharing the same condition value."""
    collection, params, action = args[0], args[1], args[2]
    names = param_names(params)
    index_name = _with_index(ev)
    multi = len(names) >= 2
    items = iter_values(ev, collection, len(names) if multi else 1)
    size = attr(ev, "size", None)
    if size is not None:
        flat = list(items)
        if multi:
            flat = [e for block in flat for e in block.data]
        n = to_int(size)
        return V.Block([V.Block(flat[i:i + n]) for i in range(0, len(flat), n)])
    value_attr = attr_true(ev, "value")
    out: List[V.Value] = []
    current_key = _UNSET
    current: List[V.Value] = []
    with protected(ev, names + ([index_name] if index_name else [])):
        for i, item in enumerate(items):
            _apply_item(ev, names, item, index_name, i)
            key = ev.do_block(action)
            elems = _group_elems(item, multi)
            if current_key is _UNSET or V.same_value(key, current_key):
                current.extend(elems)
            else:
                out.append(_wrap_chunk(current, current_key, value_attr))
                current = list(elems)
            current_key = key
    if current:
        out.append(_wrap_chunk(current, current_key, value_attr))
    return V.Block(out)


def _wrap_chunk(items: List[V.Value], key, value_attr: bool) -> V.Block:
    if value_attr and key is not _UNSET:
        return V.Block([key, V.Block(items)])
    return V.Block(items)


@impl("cluster")
def _cluster(ev, args):
    """Group items by condition value, ordered by first-seen key."""
    collection, params, action = args[0], args[1], args[2]
    names = param_names(params)
    index_name = _with_index(ev)
    multi = len(names) >= 2
    items = iter_values(ev, collection, len(names) if multi else 1)
    value_attr = attr_true(ev, "value")
    groups: Dict[object, List[V.Value]] = {}
    keys: List[V.Value] = []
    with protected(ev, names + ([index_name] if index_name else [])):
        for i, item in enumerate(items):
            _apply_item(ev, names, item, index_name, i)
            key = ev.do_block(action)
            elems = _group_elems(item, multi)
            hk = _hashable_key(key)
            bucket = groups.get(hk)
            if bucket is None:
                groups[hk] = list(elems)
                keys.append(key)
            else:
                bucket.extend(elems)
    out = []
    for key in keys:
        bucket = groups[_hashable_key(key)]
        if value_attr:
            out.append(V.Block([key, V.Block(bucket)]))
        else:
            out.append(V.Block(bucket))
    return V.Block(out)


@impl("enumerate")
def _enumerate(ev, args):
    """Count the items satisfying the given condition (Iterators.nim:1511)."""
    collection, params, condition = args[0], args[1], args[2]
    names = param_names(params)
    index_name = _with_index(ev)
    items = iter_values(ev, collection, len(names) if names else 1)
    count = 0
    with protected(ev, names + ([index_name] if index_name else [])):
        for i, item in enumerate(items):
            _apply_item(ev, names, item, index_name, i)
            if V.is_true(ev.do_block(condition)):
                count += 1
    return V.Integer(count)


# ---------------------------------------------------------------------------
# Convenience aggregators
# ---------------------------------------------------------------------------


@impl("maximum")
def _maximum(ev, args):
    from . import compare

    def mx(items):
        best = items[0]
        for item in items[1:]:
            if compare(item, best, ev=ev) > 0:
                best = item
        return best

    return _aggregate(ev, args, mx)


@impl("minimum")
def _minimum(ev, args):
    from . import compare

    def mn(items):
        best = items[0]
        for item in items[1:]:
            if compare(item, best, ev=ev) < 0:
                best = item
        return best

    return _aggregate(ev, args, mn)


