"""
quantities.py - Quantities library (port of src/library/Quantities.nim).

Everything the reference implementation exposes from that file is here:
``convert`` (alias of ``-->``), the prefix ``in`` converter, ``property``,
``scalar``, ``specify``, ``units``, ``conforms?`` (alias of ``:=``), the
64 auto-generated property predicates and the 41 physical constants.
"""
from __future__ import annotations

from fractions import Fraction

from .. import quantities as Q
from .. import quantity_data as _data
from .. import units as U
from .. import values as V
from ..evaluator import ArturoError
from . import attr, attr_true, builtin, fail, impl
from ..py import pymeta


def _atoms_of_unit_arg(v: V.Value):
    """Resolve a Unit/Literal/String/Word argument to atoms."""
    if v.kind in ("unit", "literal", "string", "word", "label"):
        text = v.data
    else:
        raise ArturoError("Value Error", f"cannot use {v.kind} as a unit")
    table = U.table()
    atoms = table.try_parse(text)
    if atoms is None:
        # upstream creates a bare user unit on the fly; mirror that
        table.ala_carte(text)
        atoms = table.try_parse(text)
    return atoms


def _mk_unit(atoms) -> V.Value:
    unit = V.Unit(U.codify_atoms(atoms))
    unit._atoms = tuple(atoms)
    return unit


def _unit_atoms(v: V.Value):
    if v.kind == "unit":
        if getattr(v, "_atoms", None) is None:
            v._atoms = U.parse_unit(v.data)
        return v._atoms
    return _atoms_of_unit_arg(v)


def _value_as_quantity(v: V.Value) -> V.Value:
    if v.kind == "quantity":
        return v
    if v.kind in ("integer", "floating", "rational"):
        return V.Quantity(v, "")
    raise ArturoError("Value Error", f"cannot use {v.kind} as a quantity")


def _q_atoms(q: V.Value):
    return Q.q_atoms(q)


def _convert_to_unit(value, atoms):
    q = _value_as_quantity(value)
    if q.unit == "" and q.kind == "quantity" and getattr(q, "_atoms", None) is None:
        q = V.Quantity(q.value, "", atoms=())
    return Q.convert_to(q, atoms)


@builtin("convert", arity=2)
def _convert(ev, args):
    target, value = args
    if _looks_like_unit(value) and target.kind in ("quantity", "integer", "floating", "rational"):
        # ``value --> `unit`` (upstream argument order)
        return _convert_to_unit(target, _atoms_of_unit_arg(value))
    if _looks_like_unit(target) and value.kind in ("quantity", "integer", "floating", "rational"):
        # unit first (prefix ``in`` syntax)
        return _convert_to_unit(value, _atoms_of_unit_arg(target))
    if isinstance(target, V.Type):
        name = target.data
    elif isinstance(target, V.Block) and target.data and all(isinstance(t, V.Type) for t in target.data):
        from .core import convert_elementwise
        return convert_elementwise(ev, target, value)
    else:
        name = target.data if target.kind == "type" else V.to_string(target)
    from .core import convert
    return convert(ev, name, value)


def _looks_like_unit(v: V.Value) -> bool:
    if v.kind == "unit":
        return True
    return v.kind in ("literal", "string", "word") and U.table().try_parse(v.data) is not None


@builtin("in", arity=2)
def _in(ev, args):
    unit, quantity = args
    return _convert_to_unit(quantity, _atoms_of_unit_arg(unit))


@builtin("property", arity=1, attrs=["hash"])
def _property(ev, args):
    value = args[0]
    as_hash = attr_true(ev, "hash")
    if value.kind == "quantity":
        atoms = _q_atoms(value)
    elif value.kind == "unit":
        atoms = _unit_atoms(value)
    else:
        raise ArturoError("Value Error", "property expects a quantity or a unit")
    sig = U.table().signature_of(atoms)
    if as_hash:
        return V.Integer(sig)
    return V.Literal(U.table().property_of(sig).lower())


@impl("scalar")
def _scalar(ev, args):
    value = args[0]
    if value.kind != "quantity":
        raise ArturoError("Value Error", f"scalar expects a quantity, got {value.kind}")
    return Q.num_like_value(Q.frac_of_value(value.value))


@builtin("specify", arity=2, attrs=["symbol", "describes", "property"])
def _specify(ev, args):
    name_value, definition = args
    if name_value.kind in ("literal", "string", "word", "label"):
        name = name_value.data
    else:
        raise ArturoError("Value Error",
                          f"specify expects a literal or string name, got {name_value.kind}")
    name = str(name)

    table = U.table()
    if attr_true(ev, "property"):
        # define a property name for the given quantity/unit's signature
        if definition.kind == "quantity":
            atoms = _q_atoms(definition)
        elif definition.kind == "unit":
            atoms = _unit_atoms(definition)
        else:
            raise ArturoError("Value Error", "specify.property expects a quantity or a unit")
        sig = table.signature_of(atoms)
        table.define_property(name, sig)
        return V.Literal(name)

    symbol = attr(ev, "symbol", None)
    describes = attr(ev, "describes", None)
    sym = str(symbol.data) if symbol is not None else name
    desc = str(describes.data) if describes is not None else name

    if definition.kind == "quantity":
        atoms = _q_atoms(definition)
        value = Q.frac_of_value(definition.value)
    elif definition.kind == "unit":
        atoms = _unit_atoms(definition)
        value = Fraction(1)
    else:
        raise ArturoError("Value Error", "specify expects a quantity or a unit definition")
    table.define_user_unit(name, sym, desc, value, atoms)
    return V.Literal(name)


@builtin("units", arity=1, attrs=["base"])
def _units(ev, args):
    value = args[0]
    base = attr_true(ev, "base")
    if value.kind == "quantity":
        atoms = _q_atoms(value)
    elif value.kind == "unit":
        atoms = _unit_atoms(value)
    else:
        raise ArturoError("Value Error", "units expects a quantity or a unit")
    if base:
        atoms = U.table().base_atoms_resolved(atoms)
    return _mk_unit(atoms)


@builtin("conforms?", arity=2)
def _conforms(ev, args):
    a, b = args
    table = U.table()

    def sig_of(v):
        if v.kind == "quantity":
            return table.signature_of(_q_atoms(v))
        if v.kind == "unit":
            return table.signature_of(_unit_atoms(v))
        raise ArturoError("Value Error", f"cannot check conformity of {v.kind}")

    return V.Logical(sig_of(a) == sig_of(b))


# ---------------------------------------------------------------------------
# Property predicates (generated from the property table, like upstream's
# addPropertyPredicates)
# ---------------------------------------------------------------------------
def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:]


def _predicate_name(property_name: str) -> str:
    name = _lower_first(property_name).replace("-", "").replace(" ", "")
    return name + "?"


def _make_predicate(property_name: str, signature: int):
    def predicate(ev, args):
        value = args[0]
        if value.kind != "quantity":
            raise ArturoError("Argument Error",
                              f"{_predicate_name(property_name)} expects a quantity, "
                              f"got {value.kind}")
        return V.Logical(U.table().signature_of(_q_atoms(value)) == signature)

    predicate.__name__ = _predicate_name(property_name)
    return pymeta(name=_predicate_name(property_name),
                  args={"quantity": ":quantity"},
                  returns=":logical",
                  doc=f"check whether the given quantity is a {property_name} (pyart extension)")(predicate)


_table = U.table()
for _formula, _name, _example in _data.PROPERTIES:
    _pred = _predicate_name(_name)
    _sig = U._signature_from_formula(_formula)
    impl(_pred)(_make_predicate(_name, _sig))
del _formula, _name, _example, _pred, _sig, _table

# ---------------------------------------------------------------------------
# Physical constants (generated like upstream's addPhysicalConstants)
# ---------------------------------------------------------------------------
def _build_constants():
    table = U.table()
    out = {}
    for name, _precalculated, definition, _description in _data.CONSTANTS:
        try:
            value_str, atoms_str = definition.split(" ", 1)
        except ValueError:
            continue
        factor = U._parse_definition_value(value_str)
        atoms = table.try_parse(atoms_str)
        if atoms is None:
            continue
        value = Q.num_like_value(factor)
        out[name] = V.Quantity(value, table.atoms_str(atoms), atoms=atoms)
    return out


CONSTANTS = _build_constants()


def register_constants(library) -> None:
    library.constants.update(CONSTANTS)
