from django.core.management import call_command
from django.test import TestCase, override_settings

from hierarchy.models import NodeType
from identity import authorization as authz
from identity.models import Membership, RoleAssignment
from .base import make_user, seed_rbac


@override_settings(DEFAULT_REGION_NAME='Region 63')
class DeriveHierarchyTests(TestCase):
    def setUp(self):
        seed_rbac()
        make_user('funmi', role='admin', province='Lagos Province 9')
        make_user('chinedu', role='coordinator', province='Lagos Province 9',
                  zone='Zone 1', area='Area A')
        make_user('teacher_ok', role='teacher', province='Lagos Province 9',
                  zone='Zone 1', area='Area A', parish='Ikorodu')
        make_user('teacher_noparish', role='teacher', province='Lagos Province 9',
                  zone='Zone 1', area='Area A')
        make_user('tolu', role='teen', province='Lagos Province 9',
                  zone='Zone 1', area='Area A', parish='Ikorodu')
        make_user('nomap', role='teen')

    def test_memberships_and_roles(self):
        call_command('derive_hierarchy', '--region-name', 'Region 63', verbosity=0)

        # Everyone gets exactly one primary membership.
        self.assertEqual(Membership.objects.filter(is_primary=True).count(), 6)
        # Unmatched user in the Unassigned bucket.
        nomap = Membership.objects.get(user__username='nomap')
        self.assertEqual(nomap.organization_node.name, 'Unassigned')

        # Leaders mapped to the right role at the right level.
        self.assertTrue(RoleAssignment.objects.filter(
            user__username='funmi', role__code='regional_coordinator',
            node__node_type=NodeType.REGION).exists())
        self.assertTrue(RoleAssignment.objects.filter(
            user__username='chinedu', role__code='province_coordinator',
            node__node_type=NodeType.PROVINCE).exists())
        self.assertTrue(RoleAssignment.objects.filter(
            user__username='teacher_ok', role__code='teacher',
            node__node_type=NodeType.PARISH).exists())

        # Fail-closed: teacher with no parish gets NO role assignment.
        self.assertFalse(RoleAssignment.objects.filter(user__username='teacher_noparish').exists())
        # Teens get a membership but no leadership role.
        self.assertFalse(RoleAssignment.objects.filter(user__username='tolu').exists())

    def test_is_idempotent(self):
        call_command('derive_hierarchy', verbosity=0)
        memberships = Membership.objects.count()
        assignments = RoleAssignment.objects.count()
        call_command('derive_hierarchy', verbosity=0)
        self.assertEqual(Membership.objects.count(), memberships)
        self.assertEqual(RoleAssignment.objects.count(), assignments)

    def test_someone_moved_in_the_console_is_not_put_back(self):
        # It runs on every deploy. Their profile still says the old place.
        call_command('derive_hierarchy', verbosity=0)
        tolu = Membership.objects.get(user__username='tolu')
        elsewhere = Membership.objects.get(user__username='funmi').organization_node
        authz.transfer_primary_membership(tolu.user, elsewhere)
        Membership.objects.filter(pk=tolu.pk).update(is_active=False, is_primary=False)

        call_command('derive_hierarchy', verbosity=0)

        home = Membership.objects.get(user__username='tolu', is_active=True)
        self.assertEqual(home.organization_node, elsewhere)
        self.assertTrue(home.is_primary)

    def test_a_role_that_was_revoked_is_not_granted_again(self):
        call_command('derive_hierarchy', verbosity=0)
        authz.revoke_role(RoleAssignment.objects.get(user__username='chinedu'))

        call_command('derive_hierarchy', verbosity=0)

        self.assertFalse(RoleAssignment.objects.filter(
            user__username='chinedu', is_active=True).exists())

    def test_someone_new_is_still_placed(self):
        call_command('derive_hierarchy', verbosity=0)
        make_user('late', role='teen')

        call_command('derive_hierarchy', verbosity=0)

        self.assertEqual(
            Membership.objects.get(user__username='late').organization_node.name, 'Unassigned')
