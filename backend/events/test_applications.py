"""
Applying to come to an event, guests, and the registration desk
(`events/applications.py`, `events/desk_views.py`).
"""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from events import applications, checkin
from events.models import Event, EventRegistration
from events.test_registration_ownership import make_event, payload
from hierarchy import services
from hierarchy.models import NodeType
from identity import authorization as authz
from identity.models import Role
from identity.tests.base import build_tree, make_user, seed_rbac

Approval = EventRegistration.Approval
Status = EventRegistration.Status

DESK = '/api/v1/events/desk'


def grant(user, role_code, node):
    authz.assign_role(user, Role.objects.get(code=role_code), node)


def guest_payload(email):
    data = payload(email)
    data.pop('attendee_province')
    data.update(is_guest=True, guest_church='RCCG Region 12, Grace Parish',
                attendee_parish='Grace Parish')
    return data


class ApplicationTestCase(APITestCase):
    def setUp(self):
        seed_rbac()
        self.tree = build_tree()
        self.other_province = services.add_child(self.tree['r1'], NodeType.PROVINCE, 'Prov 28')
        self.event = make_event(
            title='Camp Out', scope_node=self.tree['r1'],
            applications_enabled=True, group_registration_only=True,
            group_registration_enabled=True)

        self.teen = make_user('ada')
        authz.set_membership(self.teen, self.tree['parish_a'], is_primary=True)
        self.guest = make_user('visitor')

        self.coordinator = make_user('coord')
        grant(self.coordinator, 'province_coordinator', self.tree['prov'])
        self.other_coordinator = make_user('coord28')
        grant(self.other_coordinator, 'province_coordinator', self.other_province)
        self.desk = make_user('desk')
        grant(self.desk, 'registration_officer', self.tree['r1'])

    def register(self, user, data, event=None):
        event = event or self.event
        self.client.force_authenticate(user=user)
        return self.client.post(
            f'/api/v1/events/events/{event.id}/register/', data, format='json')

    def apply(self, event=None):
        response = self.register(self.teen, payload('ada@example.com'), event)
        self.assertEqual(response.status_code, 201, response.data)
        return EventRegistration.objects.get(pk=response.data['id'])

    def apply_as_guest(self, event=None):
        response = self.register(self.guest, guest_payload('visitor@example.com'), event)
        self.assertEqual(response.status_code, 201, response.data)
        return EventRegistration.objects.get(pk=response.data['id'])


class ApplyingTests(ApplicationTestCase):
    def test_a_teen_can_apply_to_a_coordinators_only_event(self):
        registration = self.apply()
        self.assertEqual(registration.approval_status, Approval.AWAITING)
        self.assertEqual(registration.status, Status.PENDING)
        self.assertEqual(registration.node, self.tree['parish_a'])
        self.assertFalse(registration.is_guest)

    def test_without_applications_a_coordinators_only_event_still_refuses(self):
        event = make_event(title='Retreat', group_registration_only=True,
                           group_registration_enabled=True)
        response = self.register(self.teen, payload('ada@example.com'), event)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Coordinators register', str(response.data['event'][0]))

    def test_an_open_event_without_applications_takes_people_straight_in(self):
        event = make_event(title='Hangout')
        response = self.register(self.teen, payload('ada@example.com'), event)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['approval_status'], Approval.NOT_NEEDED)

    def test_a_guest_applies_with_their_church_and_no_province(self):
        registration = self.apply_as_guest()
        self.assertTrue(registration.is_guest)
        self.assertEqual(registration.attendee_province, EventRegistration.GUEST_PROVINCE)
        self.assertEqual(registration.guest_church, 'RCCG Region 12, Grace Parish')
        self.assertIsNone(registration.node)
        self.assertEqual(registration.approval_status, Approval.AWAITING)

    def test_a_guest_must_say_where_they_are_from(self):
        data = guest_payload('visitor@example.com')
        data['guest_church'] = '  '
        response = self.register(self.guest, data)
        self.assertEqual(response.status_code, 400)
        self.assertIn('guest_church', response.data)

    def test_someone_who_is_not_a_guest_must_give_a_province(self):
        data = payload('visitor@example.com')
        data.pop('attendee_province')
        response = self.register(self.guest, data)
        self.assertEqual(response.status_code, 400)
        self.assertIn('attendee_province', response.data)

    def test_an_unplaced_teen_is_routed_by_the_province_they_chose(self):
        named = services.add_child(self.tree['r1'], NodeType.PROVINCE, 'Lagos Province 9')
        response = self.register(self.guest, payload('visitor@example.com'))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(EventRegistration.objects.get(pk=response.data['id']).node, named)

    def test_the_im_coming_card_can_be_made_while_waiting(self):
        registration = self.apply()
        self.client.force_authenticate(user=self.teen)
        response = self.client.post(
            f'/api/v1/events/registrations/{registration.id}/coming-card/',
            {'photo_source': 'none'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['image'].startswith('data:image/jpeg'))


class WhoDecidesTests(ApplicationTestCase):
    def test_the_province_coordinator_decides_for_their_own_people(self):
        registration = self.apply()
        self.assertTrue(applications.can_decide(self.coordinator, registration))
        self.assertFalse(applications.can_decide(self.other_coordinator, registration))
        self.assertTrue(applications.can_decide(self.desk, registration))

    def test_the_registration_department_decides_for_guests(self):
        registration = self.apply_as_guest()
        self.assertTrue(applications.can_decide(self.desk, registration))
        self.assertFalse(applications.can_decide(self.coordinator, registration))

    def test_a_teen_cannot_decide(self):
        registration = self.apply()
        self.assertFalse(applications.can_decide(self.teen, registration))
        self.client.force_authenticate(user=self.teen)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/approve/')
        self.assertEqual(response.status_code, 403)

    def test_another_province_cannot_even_see_it(self):
        registration = self.apply()
        self.client.force_authenticate(user=self.other_coordinator)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/approve/')
        self.assertEqual(response.status_code, 404)
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.AWAITING)


class DecidingTests(ApplicationTestCase):
    def test_approving_a_free_application_confirms_the_place(self):
        registration = self.apply()
        self.client.force_authenticate(user=self.coordinator)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/approve/')
        self.assertEqual(response.status_code, 200, response.data)
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.APPROVED)
        self.assertEqual(registration.status, Status.CONFIRMED)
        self.assertEqual(registration.approved_by, self.coordinator)

    def test_the_desk_approves_a_guest(self):
        registration = self.apply_as_guest()
        self.client.force_authenticate(user=self.desk)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/approve/')
        self.assertEqual(response.status_code, 200, response.data)
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.CONFIRMED)

    def test_declining_gives_the_place_back(self):
        registration = self.apply()
        self.client.force_authenticate(user=self.coordinator)
        response = self.client.post(
            f'{DESK}/registrations/{registration.id}/decline/', {'reason': 'Not in our province'})
        self.assertEqual(response.status_code, 200, response.data)
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.DECLINED)
        self.assertEqual(registration.status, Status.CANCELLED)
        self.assertEqual(registration.cancellation_reason, 'Not in our province')

    def test_a_decided_application_cannot_be_decided_the_other_way(self):
        registration = self.apply()
        applications.approve(self.coordinator, registration)
        with self.assertRaises(applications.ApplicationError):
            applications.decline(self.coordinator, registration)

    def test_confirming_from_the_events_screen_settles_the_application(self):
        registration = self.apply()
        registration.confirm(self.coordinator)
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.APPROVED)

    def test_checking_in_at_the_door_settles_the_application(self):
        registration = self.apply()
        result = checkin.scan(self.event, registration.registration_id, self.desk)
        self.assertEqual(result['outcome'], checkin.CHECKED_IN)
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.APPROVED)


@override_settings(UNPAID_REGISTRATION_HOLD_HOURS=24, SQUAD_SECRET_KEY='sandbox_sk_test')
class PaidApplicationTests(ApplicationTestCase):
    def setUp(self):
        super().setUp()
        self.event.is_free = False
        self.event.price = Decimal('15000')
        self.event.save()

    def test_an_application_cannot_be_paid_for_until_it_is_confirmed(self):
        from payments import registrations as registration_payments
        registration = self.apply()
        self.assertIn('not been confirmed', registration_payments.refusal(registration))
        self.assertIsNone(registration_payments.pay_by(registration))

        applications.approve(self.coordinator, registration)
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.PENDING)
        self.assertIsNone(registration_payments.refusal(registration))
        self.assertEqual(
            registration_payments.pay_by(registration),
            registration.approved_at + timedelta(hours=24))

    def test_a_waiting_application_is_never_released_for_not_paying(self):
        from payments import registrations as registration_payments
        registration = self.apply()
        EventRegistration.objects.filter(pk=registration.pk).update(
            created_at=timezone.now() - timedelta(days=5))
        self.assertEqual(registration_payments.expire_unpaid(), 0)

        # Confirmed yesterday and still unpaid: the clock ran out from then.
        applications.approve(self.coordinator, registration)
        EventRegistration.objects.filter(pk=registration.pk).update(
            approved_at=timezone.now() - timedelta(hours=2))
        self.assertEqual(registration_payments.expire_unpaid(), 0)
        EventRegistration.objects.filter(pk=registration.pk).update(
            approved_at=timezone.now() - timedelta(hours=30))
        with mock.patch('payments.registrations._announce_released'):
            self.assertEqual(registration_payments.expire_unpaid(), 1)


class DeskTests(ApplicationTestCase):
    def setUp(self):
        super().setUp()
        self.mine = self.apply()
        self.visitor = self.apply_as_guest()
        stranger = make_user('stranger')
        authz.set_membership(stranger, self.other_province, is_primary=True)
        data = payload('stranger@example.com')
        data['attendee_province'] = 'lagos_province_28'
        response = self.register(stranger, data)
        self.assertEqual(response.status_code, 201, response.data)
        self.theirs = EventRegistration.objects.get(pk=response.data['id'])

    def test_the_desk_sees_everyone_and_the_totals(self):
        self.client.force_authenticate(user=self.desk)
        response = self.client.get(f'{DESK}/events/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        totals = response.data[0]['totals']
        self.assertEqual(totals['total'], 3)
        self.assertEqual(totals['awaiting'], 3)
        self.assertEqual(totals['guests'], 1)

        response = self.client.get(f'{DESK}/registrations/', {'event': self.event.id})
        self.assertEqual(response.status_code, 200)
        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row['can_decide'] for row in rows))

    def test_a_coordinator_sees_only_their_own_people(self):
        self.client.force_authenticate(user=self.coordinator)
        response = self.client.get(f'{DESK}/registrations/', {'event': self.event.id})
        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        self.assertEqual([row['id'] for row in rows], [str(self.mine.id)])

        response = self.client.get(f'{DESK}/events/{self.event.id}/')
        self.assertEqual(response.data['totals']['total'], 1)

    def test_filters(self):
        self.client.force_authenticate(user=self.desk)
        applications.approve(self.desk, self.mine)

        def ids(**params):
            response = self.client.get(
                f'{DESK}/registrations/', {'event': self.event.id, **params})
            rows = response.data['results'] if isinstance(response.data, dict) else response.data
            return {row['id'] for row in rows}

        self.assertEqual(ids(show='awaiting'), {str(self.visitor.id), str(self.theirs.id)})
        self.assertEqual(ids(show='guests'), {str(self.visitor.id)})
        self.assertEqual(ids(show='confirmed'), {str(self.mine.id)})
        self.assertEqual(ids(search='stranger'), {str(self.theirs.id)})

    def test_a_teen_has_no_desk(self):
        self.client.force_authenticate(user=self.teen)
        self.assertEqual(self.client.get(f'{DESK}/events/').status_code, 403)

    def test_by_province(self):
        self.client.force_authenticate(user=self.desk)
        response = self.client.get(f'{DESK}/events/{self.event.id}/')
        names = {row['province']: row['count'] for row in response.data['by_province']}
        self.assertEqual(names, {'lagos_province_9': 1, 'lagos_province_28': 1, 'guest': 1})
        self.assertTrue(response.data['can_approve'])

    def test_export(self):
        self.client.force_authenticate(user=self.desk)
        response = self.client.get(f'{DESK}/registrations/export/', {'event': self.event.id})
        self.assertEqual(response.status_code, 200)
        body = response.content.decode('utf-8-sig')
        self.assertIn('Ticket,Name', body)
        self.assertIn('RCCG Region 12, Grace Parish', body)
        self.assertEqual(len(body.strip().splitlines()), 4)


class RoleTests(ApplicationTestCase):
    def test_the_registration_department_role_is_seeded(self):
        role = Role.objects.get(code='registration_officer')
        self.assertEqual(role.label, 'Registration Department')
        self.assertTrue({'registrations.view', 'registrations.approve', 'events.checkin'}
                        <= role.permission_codes())
        self.assertNotIn('events.manage', role.permission_codes())

    def test_an_event_says_it_takes_applications(self):
        self.client.force_authenticate(user=self.teen)
        response = self.client.get(f'/api/v1/events/events/{self.event.id}/')
        self.assertTrue(response.data['applications_enabled'])
        self.assertIsInstance(self.event, Event)
