"""Provinces come from the tree, so a second region's provinces work everywhere."""
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from hierarchy import services
from hierarchy.models import HierarchyNode, NodeType
from hierarchy.provinces import clean_province, rename_province
from identity.models import Membership
from identity.tests.base import build_tree, make_user, seed_rbac


class CleanProvinceTests(TestCase):
    def test_with_no_provinces_anything_is_accepted(self):
        self.assertEqual(clean_province('  Lagos   Province 9 '), 'Lagos Province 9')

    def test_a_legacy_slug_reads_as_its_name(self):
        self.assertEqual(clean_province('lagos_province_69'), 'Lagos Province 69')

    def test_blank_is_blank(self):
        self.assertEqual(clean_province(None), '')

    def test_a_name_comes_back_spelled_as_the_tree_spells_it(self):
        tree = build_tree()
        services.add_child(tree['r2'], NodeType.PROVINCE, 'Ogun Province 3')
        self.assertEqual(clean_province('ogun province 3'), 'Ogun Province 3')
        self.assertEqual(clean_province('Prov 9'), 'Prov 9')

    def test_a_province_the_tree_does_not_have_is_refused(self):
        build_tree()
        with self.assertRaises(ValidationError):
            clean_province('Lagos Province 999')


class UniqueNameTests(TestCase):
    def setUp(self):
        self.tree = build_tree()

    def test_the_same_name_cannot_be_used_in_another_region(self):
        with self.assertRaises(ValidationError):
            services.add_child(self.tree['r2'], NodeType.PROVINCE, 'prov 9')

    def test_nor_by_renaming(self):
        other = services.add_child(self.tree['r2'], NodeType.PROVINCE, 'Prov 30')
        other.name = 'Prov 9'
        with self.assertRaises(ValidationError):
            other.full_clean(exclude=['path', 'depth', 'numchild', 'slug'])


class RenameTests(TestCase):
    def setUp(self):
        seed_rbac()
        self.tree = build_tree()
        self.teen = make_user('ada', province='Prov 9')

    def test_renaming_moves_stored_values_along(self):
        self.assertEqual(rename_province('Prov 9', 'Lagos Province 9'), 1)
        self.teen.refresh_from_db()
        self.assertEqual(self.teen.province, 'Lagos Province 9')

    def test_renaming_in_the_console_does_too(self):
        admin = make_user('boss', is_superuser=True, is_staff=True)
        client = APIClient()
        client.force_authenticate(admin)
        response = client.patch(f'/api/v1/hierarchy/nodes/{self.tree["prov"].id}/',
                                {'name': 'Prov Nine'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.teen.refresh_from_db()
        self.assertEqual(self.teen.province, 'Prov Nine')


class AddRegionTests(TestCase):
    def test_a_superuser_adds_a_region_under_national(self):
        tree = build_tree()
        client = APIClient()
        client.force_authenticate(make_user('boss', is_superuser=True, is_staff=True))
        response = client.post('/api/v1/hierarchy/nodes/',
                               {'parent': str(tree['national'].id), 'name': 'Region 12'},
                               format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['node_type'], 'region')

    def test_the_sign_up_picker_lists_every_regions_provinces(self):
        tree = build_tree()
        services.add_child(tree['r2'], NodeType.PROVINCE, 'Prov 30')
        response = APIClient().get('/api/v1/hierarchy/public/children/?type=province')
        names = [row['name'] for row in response.data['results']]
        self.assertEqual(names, ['Prov 30', 'Prov 9'])


class DeriveAcrossRegionsTests(TestCase):
    def setUp(self):
        seed_rbac()
        self.tree = build_tree()
        self.other = services.add_child(self.tree['r2'], NodeType.PROVINCE, 'Prov 30')

    def test_a_province_in_another_region_is_used_where_it_is(self):
        user = make_user('ola', province='Prov 30')
        call_command('derive_hierarchy', '--region-name', 'Region 63', verbosity=0)
        self.assertEqual(Membership.objects.get(user=user).organization_node, self.other)

    def test_with_several_regions_and_no_default_nobody_is_guessed_into_one(self):
        user = make_user('nobody')
        call_command('derive_hierarchy', verbosity=0)
        self.assertFalse(Membership.objects.filter(user=user).exists())
        self.assertFalse(HierarchyNode.objects.filter(name='Unassigned').exists())

    @override_settings(DEFAULT_REGION_NAME='Region 30')
    def test_the_setting_names_the_default_region(self):
        user = make_user('nobody')
        call_command('derive_hierarchy', verbosity=0)
        node = Membership.objects.get(user=user).organization_node
        self.assertEqual((node.name, node.get_parent()), ('Unassigned', self.tree['r2']))
