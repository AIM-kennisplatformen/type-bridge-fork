"""Regression tests for relation role inheritance on the write path.

These tests pin two bugs that broke writing abstract relations with
inherited roles (observed against type-bridge 1.4.5):

1. **PEP 563 role scanning** — Under ``from __future__ import annotations``
   (active in this module), ``Relation.__annotations__`` stores role
   annotations as *strings* (e.g. ``"Role[Concept]"``).  ``SchemaScanner.
   scan_roles()`` must resolve them via ``get_type_hints()``; using the raw
   string annotations makes ``get_origin()`` return ``None`` and silently
   drops every role, so even the declaring relation ends up with no roles.

2. **Inherited roles on insert** — A concrete relation that inherits its
   roles from an abstract parent (and declares none of its own) must still
   thread those role players into ``to_ast()``.  Iterating own-only
   ``_roles`` produces the invalid TypeQL ``insert () isa <type>;`` (an empty
   role-player tuple), which TypeDB 3.x rejects.

The schema mirrors the real client case: an abstract ``Arrow`` relation with
``source``/``target`` roles, inherited by a concrete ``GenericArrow``.
"""

from __future__ import annotations

from type_bridge import (
    Entity,
    Flag,
    Key,
    Relation,
    Role,
    String,
    TypeFlags,
)
from type_bridge.query.ast import RelationStatement
from type_bridge.query.compiler import QueryCompiler


class Name(String):
    pass


class Concept(Entity):
    flags = TypeFlags(name="concept")
    name: Name = Flag(Key)


class Arrow(Relation):
    """Abstract relation declaring the roles that subtypes inherit."""

    flags = TypeFlags(name="arrow", abstract=True)
    source: Role[Concept] = Role("source", Concept)
    target: Role[Concept] = Role("target", Concept)


class GenericArrow(Arrow):
    """Concrete relation that declares no roles of its own."""

    flags = TypeFlags(name="generic-arrow")


def _players(iid_a: str = "0x1", iid_b: str = "0x2") -> tuple[Concept, Concept]:
    a = Concept(name=Name("A"))
    b = Concept(name=Name("B"))
    a._iid = iid_a
    b._iid = iid_b
    return a, b


# --- Bug 1: role scanning under PEP 563 string annotations -----------------


def test_scan_roles_resolves_pep563_string_annotations():
    """The declaring relation must discover its own roles under PEP 563."""
    roles = Arrow.get_roles()
    assert set(roles.keys()) == {"source", "target"}


def test_subtype_inherits_roles_via_get_all_roles():
    """A subtype with no own roles must still see inherited roles."""
    # Own-only view is empty for the concrete subtype...
    assert GenericArrow.get_roles() == {}
    # ...but the inheritance-aware view includes the parent's roles.
    all_roles = GenericArrow.get_all_roles()
    assert set(all_roles.keys()) == {"source", "target"}


# --- Bug 2: inherited role players threaded into the insert ----------------


def test_inherited_relation_to_ast_includes_role_players():
    """to_ast() on a subtype must emit the inherited role players."""
    a, b = _players()
    arrow = GenericArrow(source=a, target=b)

    result = arrow.to_ast("$r")
    rel_stmt = result.statements[0]

    assert isinstance(rel_stmt, RelationStatement)
    assert rel_stmt.type_name == "generic-arrow"
    role_names = {rp.role for rp in rel_stmt.role_players}
    assert role_names == {"source", "target"}


def test_inherited_relation_insert_typeql_not_empty_tuple():
    """The compiled insert must not contain an empty role-player tuple."""
    a, b = _players()
    arrow = GenericArrow(source=a, target=b)

    query = QueryCompiler().compile(arrow.to_ast("$r"))

    # The original bug produced: 'insert\n() isa generic-arrow;'
    assert "()" not in query, f"empty role-player tuple in insert: {query!r}"
    assert "source:" in query
    assert "target:" in query
    assert "isa generic-arrow" in query
