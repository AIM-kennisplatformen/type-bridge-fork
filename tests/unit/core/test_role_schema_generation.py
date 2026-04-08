"""Tests for role-scanning and relates-clause generation in schema output.

Covers the two bugs fixed in this patch:

1. ``SchemaScanner.scan_roles()`` failed to detect roles when the defining
   module used ``from __future__ import annotations`` (PEP 563), because raw
   ``__annotations__`` contained strings and ``get_origin()`` returned ``None``.

2. ``Relation._roles`` only stored roles declared *directly* on the class,
   so CRUD operations on child relations silently lost inherited roles.
   A new ``get_all_roles()`` method now returns the full set (including
   inherited roles), paralleling ``get_all_attributes()``.
"""

from __future__ import annotations

from type_bridge import Entity, Flag, Key, Relation, Role, String, TypeFlags


# ---------------------------------------------------------------------------
# Shared attribute types (defined once, reused across tests)
# ---------------------------------------------------------------------------
class _TestName(String):
    pass


class _TestDeptName(String):
    pass


class _TestRelId(String):
    pass


class _TestMessage(String):
    pass


class _TestPriority(String):
    pass


# ---------------------------------------------------------------------------
# Shared entity types
# ---------------------------------------------------------------------------
class _PersonSR(Entity):
    flags = TypeFlags(name="person_sr")
    name: _TestName = Flag(Key)


class _CompanySR(Entity):
    flags = TypeFlags(name="company_sr")
    name: _TestDeptName = Flag(Key)


# ======================================================================
# Test 1: Single-role relation
# ======================================================================
class TestSingleRoleRelation:
    """A relation with exactly one role still emits a ``relates`` clause."""

    def test_schema_contains_relates(self) -> None:
        class Membership(Relation):
            flags = TypeFlags(name="membership_sr_test")
            member: Role[_PersonSR] = Role("member", _PersonSR)

        schema = Membership.to_schema_definition()
        assert schema is not None
        assert "relation membership_sr_test" in schema
        assert "relates member" in schema

    def test_roles_dict_populated(self) -> None:
        class Membership2(Relation):
            flags = TypeFlags(name="membership_sr_test2")
            member: Role[_PersonSR] = Role("member", _PersonSR)

        assert "member" in Membership2._roles
        assert "member" in Membership2.get_roles()
        assert "member" in Membership2.get_all_roles()


# ======================================================================
# Test 2: Multi-role relation
# ======================================================================
class TestMultiRoleRelation:
    """A relation with two or more roles emits all ``relates`` clauses."""

    def test_schema_contains_all_relates(self) -> None:
        class Employment(Relation):
            flags = TypeFlags(name="employment_mr_test")
            employee: Role[_PersonSR] = Role("employee", _PersonSR)
            employer: Role[_CompanySR] = Role("employer", _CompanySR)

        schema = Employment.to_schema_definition()
        assert schema is not None
        assert "relates employee" in schema
        assert "relates employer" in schema

    def test_roles_dict_has_both(self) -> None:
        class Employment2(Relation):
            flags = TypeFlags(name="employment_mr_test2")
            employee: Role[_PersonSR] = Role("employee", _PersonSR)
            employer: Role[_CompanySR] = Role("employer", _CompanySR)

        all_r = Employment2.get_all_roles()
        assert "employee" in all_r
        assert "employer" in all_r


# ======================================================================
# Test 3: Roles referencing the same entity type
# ======================================================================
class TestSameEntityTypeRoles:
    """Both roles reference the same entity class (self-referential)."""

    def test_schema_contains_both_relates(self) -> None:
        class Friendship(Relation):
            flags = TypeFlags(name="friendship_same_test")
            friend1: Role[_PersonSR] = Role("friend1", _PersonSR)
            friend2: Role[_PersonSR] = Role("friend2", _PersonSR)

        schema = Friendship.to_schema_definition()
        assert schema is not None
        assert "relates friend1" in schema
        assert "relates friend2" in schema


# ======================================================================
# Test 4: Role inheritance  (the ``get_all_roles`` fix)
# ======================================================================
class TestRoleInheritance:
    """Child relation inherits parent roles via ``get_all_roles()``."""

    def test_child_schema_only_has_own_relates(self) -> None:
        """TypeDB schema should only declare the child's own roles.

        Inherited roles are managed by TypeDB subtype inheritance, so
        ``to_schema_definition()`` must NOT re-emit them.
        """

        class BaseInteraction(Relation):
            flags = TypeFlags(name="base_interaction_inh", abstract=True)
            participant: Role[_PersonSR] = Role("participant", _PersonSR)
            rel_id: _TestRelId = Flag(Key)

        class DirectMessage(BaseInteraction):
            flags = TypeFlags(name="direct_message_inh")
            sender: Role[_PersonSR] = Role("sender", _PersonSR)
            receiver: Role[_PersonSR] = Role("receiver", _PersonSR)
            message: _TestMessage

        # Schema for child should only have its own roles
        dm_schema = DirectMessage.to_schema_definition()
        assert dm_schema is not None
        assert "relates sender" in dm_schema
        assert "relates receiver" in dm_schema
        # Inherited role should NOT be in child's schema definition
        assert "relates participant" not in dm_schema

        # But parent should have its own role
        parent_schema = BaseInteraction.to_schema_definition()
        assert parent_schema is not None
        assert "relates participant" in parent_schema

    def test_get_all_roles_includes_inherited(self) -> None:
        """``get_all_roles()`` must return both own and inherited roles."""

        class BaseInteraction2(Relation):
            flags = TypeFlags(name="base_interaction_inh2", abstract=True)
            participant: Role[_PersonSR] = Role("participant", _PersonSR)

        class DirectMessage2(BaseInteraction2):
            flags = TypeFlags(name="direct_message_inh2")
            sender: Role[_PersonSR] = Role("sender", _PersonSR)
            receiver: Role[_PersonSR] = Role("receiver", _PersonSR)

        # get_roles() (own only) should NOT include inherited
        own_roles = DirectMessage2.get_roles()
        assert "sender" in own_roles
        assert "receiver" in own_roles
        assert "participant" not in own_roles

        # get_all_roles() should include parent's roles too
        all_roles = DirectMessage2.get_all_roles()
        assert "sender" in all_roles
        assert "receiver" in all_roles
        assert "participant" in all_roles

    def test_multi_level_inheritance(self) -> None:
        """Three-level hierarchy: grandparent → parent → child."""

        class Interaction3(Relation):
            flags = TypeFlags(name="interaction_3lvl", abstract=True)
            participant: Role[_PersonSR] = Role("participant", _PersonSR)

        class Communication3(Interaction3):
            flags = TypeFlags(name="communication_3lvl", abstract=True)
            # No new roles, just attributes

        class DirectMessage3(Communication3):
            flags = TypeFlags(name="dm_3lvl")
            sender: Role[_PersonSR] = Role("sender", _PersonSR)

        # DirectMessage3's own roles
        own_roles = DirectMessage3.get_roles()
        assert "sender" in own_roles
        assert "participant" not in own_roles

        # All roles (including grandparent's)
        all_roles = DirectMessage3.get_all_roles()
        assert "sender" in all_roles
        assert "participant" in all_roles

        # Communication3 has no own roles
        assert len(Communication3.get_roles()) == 0
        # But get_all_roles finds the inherited one
        assert "participant" in Communication3.get_all_roles()


# ======================================================================
# Test 5: ``from __future__ import annotations`` (PEP 563)
# ======================================================================
class TestFutureAnnotationsSupport:
    """Roles must be detected even with ``from __future__ import annotations``.

    This entire file uses ``from __future__ import annotations``, so ALL
    the relation classes above are already testing the fix.  These tests
    make the coverage explicit.
    """

    def test_roles_detected_with_future_annotations(self) -> None:
        """Roles declared in a PEP-563 module must populate ``_roles``."""

        class TestEmployment(Relation):
            flags = TypeFlags(name="employment_future_test")
            employee: Role[_PersonSR] = Role("employee", _PersonSR)
            employer: Role[_CompanySR] = Role("employer", _CompanySR)

        assert len(TestEmployment._roles) == 2
        assert "employee" in TestEmployment._roles
        assert "employer" in TestEmployment._roles

    def test_schema_output_with_future_annotations(self) -> None:
        """Schema output must contain ``relates`` clauses under PEP 563."""

        class TestEmployment2(Relation):
            flags = TypeFlags(name="employment_future_test2")
            employee: Role[_PersonSR] = Role("employee", _PersonSR)
            employer: Role[_CompanySR] = Role("employer", _CompanySR)

        schema = TestEmployment2.to_schema_definition()
        assert schema is not None
        assert "relates employee" in schema
        assert "relates employer" in schema

    def test_roles_not_empty_under_pep563(self) -> None:
        """Regression guard: ``_roles`` must never be empty for a relation
        that explicitly declares Role annotations, regardless of PEP 563."""

        class OnlyRoles(Relation):
            flags = TypeFlags(name="only_roles_future")
            actor: Role[_PersonSR] = Role("actor", _PersonSR)

        assert len(OnlyRoles._roles) > 0, (
            "scan_roles() returned empty dict — likely reading string "
            "annotations without resolving them via get_type_hints()"
        )


# ======================================================================
# Test 6: Schema blocks — verify relates appear in correct definition
# ======================================================================
class TestSchemaBlockIntegrity:
    """Ensure relates clauses appear within the correct relation block,
    not spilling into other definitions."""

    def test_relates_in_correct_block(self) -> None:
        from type_bridge.migration.info import SchemaInfo

        class Hiring(Relation):
            flags = TypeFlags(name="hiring_block_test")
            hire: Role[_PersonSR] = Role("hire", _PersonSR)
            company: Role[_CompanySR] = Role("company_role", _CompanySR)

        info = SchemaInfo()
        info.entities.append(_PersonSR)
        info.entities.append(_CompanySR)
        info.relations.append(Hiring)

        # Collect attribute classes
        for model in [_PersonSR, _CompanySR, Hiring]:
            for attr_info in model.get_owned_attributes().values():
                info.attribute_classes.add(attr_info.typ)

        typeql = info.to_typeql()

        # The relates clauses must appear within the hiring_block_test block
        lines = typeql.split("\n")
        in_hiring_block = False
        found_hire = False
        found_company_role = False

        for line in lines:
            if "relation hiring_block_test" in line:
                in_hiring_block = True
            elif in_hiring_block:
                if "relates hire" in line:
                    found_hire = True
                if "relates company_role" in line:
                    found_company_role = True
                # End of block (semicolon or next definition)
                if line.strip().endswith(";") or (
                    line.strip().startswith("relation ") and "hiring_block_test" not in line
                ):
                    break

        assert found_hire, "relates hire not found in hiring_block_test block"
        assert found_company_role, "relates company_role not found in hiring_block_test block"

    def test_plays_clauses_generated(self) -> None:
        """Verify ``plays`` clauses are generated for each role player type."""
        from type_bridge.migration.info import SchemaInfo

        class Assignment(Relation):
            flags = TypeFlags(name="assignment_plays_test")
            assignee: Role[_PersonSR] = Role("assignee", _PersonSR)
            project: Role[_CompanySR] = Role("project_role", _CompanySR)

        info = SchemaInfo()
        info.entities.append(_PersonSR)
        info.entities.append(_CompanySR)
        info.relations.append(Assignment)

        for model in [_PersonSR, _CompanySR, Assignment]:
            for attr_info in model.get_owned_attributes().values():
                info.attribute_classes.add(attr_info.typ)

        typeql = info.to_typeql()

        assert "person_sr plays assignment_plays_test:assignee;" in typeql
        assert "company_sr plays assignment_plays_test:project_role;" in typeql
