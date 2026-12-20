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

    def test_the_door_turns_away_an_application_nobody_confirmed(self):
        registration = self.apply()
        result = checkin.scan(self.event, registration.registration_id, self.desk)
        self.assertEqual(result['outcome'], checkin.NOT_APPROVED)
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.AWAITING)
        self.assertIsNone(registration.checked_in_at)

    def test_confirming_an_application_does_not_check_them_in(self):
        registration = self.apply()
        applications.approve(self.desk, registration)
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.CONFIRMED)
        self.assertIsNone(registration.checked_in_at)

        # Checking in is its own step, from the door or from the desk.
        self.client.force_authenticate(user=self.desk)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/checkin/')
        self.assertEqual(response.status_code, 200, response.data)
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.CHECKED_IN)
        self.assertEqual(registration.approval_status, Approval.APPROVED)

    def test_the_desk_cannot_check_in_an_unconfirmed_application(self):
        registration = self.apply_as_guest()
        self.client.force_authenticate(user=self.desk)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/checkin/')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['outcome'], checkin.NOT_APPROVED)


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


class CashAtTheVenueTests(ApplicationTestCase):
    def setUp(self):
        super().setUp()
        self.event.is_free = False
        self.event.price = Decimal('15000')
        self.event.save()

    def take_cash(self, registration, **extra):
        self.client.force_authenticate(user=self.desk)
        return self.client.post(
            f'{DESK}/registrations/{registration.id}/approve/',
            {'paid_cash': True, **extra}, format='json')

    def test_a_guest_who_pays_cash_is_confirmed_and_paid_but_not_checked_in(self):
        registration = self.apply_as_guest()
        response = self.take_cash(registration)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['can_check_in'])
        self.assertFalse(response.data['can_take_cash'])
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.APPROVED)
        self.assertEqual(registration.payment_status, EventRegistration.PaymentStatus.PAID)
        self.assertEqual(registration.status, Status.CONFIRMED)
        self.assertEqual(registration.amount_paid, Decimal('15000'))
        self.assertTrue(registration.payment_reference.startswith('CASH-'))
        self.assertIn('in cash at the venue', registration.internal_notes)
        self.assertIsNone(registration.checked_in_at)
        # Counted where the money is reconciled.
        from payments.models import Payment
        payment = Payment.objects.get(registration=registration, channel='cash')
        self.assertEqual(payment.amount, Decimal('15000'))
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        from payments import receipts
        treasurer = make_user('treasurer')
        grant(treasurer, 'regional_coordinator', self.tree['r1'])
        summary = receipts.summary(self.event, treasurer)
        self.assertEqual(summary['received_cash'], Decimal('15000'))

        result = checkin.scan(self.event, registration.registration_id, self.desk)
        self.assertEqual(result['outcome'], checkin.CHECKED_IN)

    def test_cash_for_someone_confirmed_earlier_who_never_paid(self):
        registration = self.apply()
        applications.approve(self.coordinator, registration)
        response = self.take_cash(registration, amount='15000')
        self.assertEqual(response.status_code, 200, response.data)
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.CONFIRMED)
        self.assertEqual(registration.amount_paid, Decimal('15000'))

    def test_cash_tops_up_what_was_paid_by_transfer(self):
        registration = self.apply_as_guest()
        applications.approve(self.desk, registration)
        EventRegistration.objects.filter(pk=registration.pk).update(amount_paid=Decimal('6000'))
        response = self.take_cash(registration, amount='9000')
        self.assertEqual(response.status_code, 200, response.data)
        registration.refresh_from_db()
        self.assertEqual(registration.amount_paid, Decimal('15000'))
        self.assertEqual(registration.payment_status, EventRegistration.PaymentStatus.PAID)

    def test_a_nonsense_amount_is_refused(self):
        registration = self.apply_as_guest()
        for amount in ('Infinity', 'NaN', '-5000', 'abc', '0', '99999999.995', '5000.001'):
            response = self.take_cash(registration, amount=amount)
            self.assertEqual(response.status_code, 400, (amount, response.data))
        registration.refresh_from_db()
        self.assertEqual(registration.payment_status, EventRegistration.PaymentStatus.PENDING)

    def test_a_group_seat_is_paid_with_its_group(self):
        registration = self.apply()
        from events.models import RegistrationBatch
        batch = RegistrationBatch.objects.create(
            event=self.event, created_by=self.coordinator, node=self.tree['prov'])
        EventRegistration.objects.filter(pk=registration.pk).update(batch=batch)
        response = self.take_cash(registration)
        self.assertEqual(response.status_code, 400)
        self.assertIn('group', response.data['detail'])

    def test_less_than_is_owed_is_refused(self):
        registration = self.apply_as_guest()
        response = self.take_cash(registration, amount='5000')
        self.assertEqual(response.status_code, 400)
        self.assertIn('full amount', response.data['detail'])
        registration.refresh_from_db()
        self.assertEqual(registration.payment_status, EventRegistration.PaymentStatus.PENDING)
        self.assertEqual(registration.approval_status, Approval.AWAITING)

    def test_without_cash_a_paid_application_still_owes(self):
        registration = self.apply_as_guest()
        self.client.force_authenticate(user=self.desk)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/approve/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['can_take_cash'])
        self.assertFalse(response.data['can_check_in'])
        result = checkin.scan(self.event, registration.registration_id, self.desk)
        self.assertEqual(result['outcome'], checkin.NOT_PAID)

    def test_nothing_to_pay_twice(self):
        registration = self.apply_as_guest()
        self.take_cash(registration)
        response = self.take_cash(registration)
        self.assertEqual(response.status_code, 400)

    def test_a_province_coordinator_cannot_take_cash_for_a_guest(self):
        registration = self.apply_as_guest()
        self.client.force_authenticate(user=self.coordinator)
        response = self.client.post(
            f'{DESK}/registrations/{registration.id}/approve/', {'paid_cash': True},
            format='json')
        self.assertEqual(response.status_code, 404)

    def test_no_cash_while_a_transfer_receipt_waits(self):
        registration = self.apply_as_guest()
        applications.approve(self.desk, registration)
        waiting_receipt(registration=registration)
        self.client.force_authenticate(user=self.desk)
        listed = self.client.get(f'{DESK}/registrations/', {'event': self.event.id})
        row = next(r for r in listed.data['results'] if str(r['id']) == str(registration.id))
        self.assertFalse(row['can_take_cash'])
        response = self.take_cash(registration)
        self.assertEqual(response.status_code, 400)
        self.assertIn('receipt', response.data['detail'])
        registration.refresh_from_db()
        self.assertEqual(registration.payment_status, EventRegistration.PaymentStatus.PENDING)

    def test_a_checkout_started_while_their_cash_is_taken_stops_it(self):
        from payments import cash
        from payments.models import Payment
        registration = self.apply_as_guest()
        applications.approve(self.desk, registration)
        real = cash.retire_checkouts

        def then_a_checkout_starts(payments, user):
            real(payments, user)
            Payment.objects.create(
                registration=registration, amount=registration.event.price or Decimal('1'),
                reference='SQ-LATE', payer_email='teen@example.com', description='Ticket',
                authorization_url='https://pay.example/x')
        with mock.patch('payments.registrations.check', return_value=False), \
                mock.patch('payments.cash.retire_checkouts', side_effect=then_a_checkout_starts):
            response = self.take_cash(registration)
        self.assertEqual(response.status_code, 400)
        self.assertIn('started just now', response.data['detail'])
        registration.refresh_from_db()
        self.assertEqual(registration.payment_status, EventRegistration.PaymentStatus.PENDING)

    @mock.patch('payments.registrations.check', return_value=False)
    def test_no_cash_while_their_own_checkout_may_be_paid(self, _check):
        from payments.models import Payment
        registration = self.apply_as_guest()
        applications.approve(self.desk, registration)
        Payment.objects.create(
            registration=registration, amount=registration.event.price or Decimal('1'),
            reference='SQ-OWN', payer_email='teen@example.com', description='Ticket',
            authorization_url='https://pay.example/x')
        response = self.take_cash(registration)
        self.assertEqual(response.status_code, 400)
        self.assertIn('online payment', response.data['detail'])
        registration.refresh_from_db()
        self.assertEqual(registration.payment_status, EventRegistration.PaymentStatus.PENDING)

    def test_only_the_registration_department_takes_cash(self):
        registration = self.apply()
        regional = make_user('regional')
        grant(regional, 'regional_coordinator', self.tree['r1'])
        for user in (self.coordinator, regional):
            self.client.force_authenticate(user=user)
            listed = self.client.get(f'{DESK}/registrations/', {'event': self.event.id})
            row = next(r for r in listed.data['results'] if str(r['id']) == str(registration.id))
            self.assertTrue(row['can_decide'], user)
            self.assertFalse(row['can_take_cash'], user)
            response = self.client.post(
                f'{DESK}/registrations/{registration.id}/approve/', {'paid_cash': True},
                format='json')
            self.assertEqual(response.status_code, 400, (user, response.data))
            self.assertIn('registration department', response.data['detail'])
            registration.refresh_from_db()
            # Refused outright: not half-confirmed without the money.
            self.assertEqual(registration.approval_status, Approval.AWAITING)
            self.assertEqual(registration.payment_status, EventRegistration.PaymentStatus.PENDING)
        # The coordinator can still confirm it; the teen then pays, or pays the desk.
        self.client.force_authenticate(user=self.coordinator)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/approve/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['can_take_cash'])
        self.client.force_authenticate(user=self.desk)
        listed = self.client.get(f'{DESK}/registrations/', {'event': self.event.id})
        row = next(r for r in listed.data['results'] if str(r['id']) == str(registration.id))
        self.assertTrue(row['can_take_cash'])
        self.assertEqual(self.take_cash(registration).status_code, 200)


class ChildrenInAGroupTests(ApplicationTestCase):
    """
    A coordinator registers children as a group on an event that takes
    applications: no application to confirm, names on the seats, the group paid
    once (in cash at the venue by the registration department), then the door.
    """

    def setUp(self):
        super().setUp()
        self.event.is_free = False
        self.event.price = Decimal('7000')
        self.event.save()
        self.client.force_authenticate(self.coordinator)
        response = self.client.post('/api/v1/events/batches/', {
            'event': str(self.event.id), 'node': str(self.tree['prov'].id),
            'male_count': 1, 'female_count': 1, 'consent_attested': True,
            'contact_email': 'coord@example.com', 'contact_phone': '08031234567',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.batch_id = response.data['id']
        tickets = [seat['registration_id'] for seat in response.data['seats']]
        response = self.client.patch(f'/api/v1/events/batches/{self.batch_id}/seats/', {'seats': [
            {'registration_id': tickets[0], 'name': 'Tobi Ade', 'age': 9,
             'guardian_name': 'Mrs Ade', 'guardian_phone': '08030000001'},
            {'registration_id': tickets[1], 'name': 'Kemi Ade', 'age': 7,
             'guardian_name': 'Mrs Ade', 'guardian_phone': '08030000001'},
        ]}, format='json')
        self.assertEqual(response.data['updated'], 2, response.data)
        self.seats = list(EventRegistration.objects.filter(batch_id=self.batch_id))

    def desk_rows(self, user):
        self.client.force_authenticate(user)
        listed = self.client.get(f'{DESK}/registrations/', {'event': self.event.id})
        return {str(r['id']): r for r in listed.data['results']}

    def test_the_children_skip_the_application_queue_and_show_at_the_desk(self):
        for seat in self.seats:
            self.assertEqual(seat.approval_status, Approval.NOT_NEEDED)
            self.assertEqual(seat.status, Status.PENDING)
        for user in (self.coordinator, self.desk):
            rows = self.desk_rows(user)
            for seat in self.seats:
                row = rows[str(seat.id)]
                self.assertFalse(row['can_decide'])
                self.assertFalse(row['can_take_cash'])
                self.assertFalse(row['can_check_in'])
                self.assertEqual(row['group_balance'], '14000.00')
        self.assertFalse(self.desk_rows(self.coordinator)[str(self.seats[0].id)]['can_take_group_cash'])
        self.assertTrue(self.desk_rows(self.desk)[str(self.seats[0].id)]['can_take_group_cash'])
        self.assertNotIn(str(self.seats[0].id), self.desk_rows(self.other_coordinator))

    def test_the_registration_department_takes_the_groups_cash(self):
        seat = self.seats[0]
        self.client.force_authenticate(self.desk)
        short = self.client.post(f'{DESK}/registrations/{seat.id}/group-cash/',
                                 {'amount': '7000'}, format='json')
        self.assertEqual(short.status_code, 400)
        self.assertIn('full amount', short.data['detail'])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f'{DESK}/registrations/{seat.id}/group-cash/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['status'], 'paid')
        self.assertEqual(response.data['seats'], 2)
        self.assertTrue(response.data['registration']['can_check_in'])
        self.assertIsNone(response.data['registration']['group_balance'])
        for seat in self.seats:
            seat.refresh_from_db()
            self.assertEqual(seat.status, Status.CONFIRMED)
            self.assertEqual(seat.payment_status, EventRegistration.PaymentStatus.PAID)
        from payments import receipts
        treasurer = make_user('treasurer')
        grant(treasurer, 'regional_coordinator', self.tree['r1'])
        self.assertEqual(receipts.summary(self.event, treasurer)['received_cash'], Decimal('14000'))
        again = self.client.post(f'{DESK}/registrations/{seat.id}/group-cash/')
        self.assertEqual(again.status_code, 400)
        result = checkin.scan(self.event, self.seats[1].registration_id, self.desk)
        self.assertEqual(result['outcome'], checkin.CHECKED_IN)

    def test_a_coordinator_cannot_take_cash_for_their_own_group(self):
        self.client.force_authenticate(self.coordinator)
        response = self.client.post(f'{DESK}/registrations/{self.seats[0].id}/group-cash/')
        self.assertEqual(response.status_code, 403)
        self.seats[0].refresh_from_db()
        self.assertEqual(self.seats[0].payment_status, EventRegistration.PaymentStatus.PENDING)

    def test_no_group_cash_while_a_transfer_receipt_waits(self):
        from events.models import RegistrationBatch
        waiting_receipt(batch=RegistrationBatch.objects.get(pk=self.batch_id))
        self.assertFalse(self.desk_rows(self.desk)[str(self.seats[0].id)]['can_take_group_cash'])
        self.client.force_authenticate(self.desk)
        response = self.client.post(f'{DESK}/registrations/{self.seats[0].id}/group-cash/')
        self.assertEqual(response.status_code, 400)
        self.assertIn('receipt', response.data['detail'])
        from payments.models import Payment
        self.assertFalse(Payment.objects.filter(channel='cash').exists())

    def test_a_childs_seat_keeps_its_code(self):
        from events import batches
        response = self.client.get(f'/api/v1/events/batches/{self.batch_id}/')
        for seat in response.data['seats']:
            self.assertNotIn('claim_code', seat)
        seat = self.seats[0]
        teen = make_user('teen-claims')
        with self.assertRaisesMessage(batches.BatchError, 'kept for a child'):
            batches.claim(teen, seat.registration_id, seat.claim_code)
        seat.refresh_from_db()
        self.assertIsNone(seat.claimed_at)

    def test_clearing_a_childs_age_and_parent(self):
        seat = self.seats[0]
        response = self.client.patch(f'/api/v1/events/batches/{self.batch_id}/seats/', {'seats': [
            {'registration_id': seat.registration_id, 'name': 'Tobi Ade', 'age': None,
             'guardian_name': '', 'guardian_phone': ''},
        ]}, format='json')
        self.assertEqual(response.data['updated'], 1, response.data)
        seat.refresh_from_db()
        self.assertIsNone(seat.attendee_age)
        self.assertEqual((seat.guardian_name, seat.guardian_phone), ('', ''))

    def open_checkout(self, minutes_ago):
        from payments.models import Payment
        from events.models import RegistrationBatch
        payment = Payment.objects.create(
            batch=RegistrationBatch.objects.get(pk=self.batch_id), payer_email='coord@example.com',
            description='Group',
            amount=Decimal('14000'), reference=f'SQ-{minutes_ago}', status=Payment.Status.PENDING,
            authorization_url='https://pay.example/x')
        Payment.objects.filter(pk=payment.pk).update(
            initiated_at=timezone.now() - timedelta(minutes=minutes_ago))
        return payment

    def take_group_cash(self):
        self.client.force_authenticate(self.desk)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(f'{DESK}/registrations/{self.seats[0].id}/group-cash/')

    @mock.patch('payments.registrations.check', return_value=False)
    def test_no_group_cash_while_a_checkout_may_still_be_paid(self, _check):
        from payments.models import Payment
        self.open_checkout(minutes_ago=5)
        response = self.take_group_cash()
        self.assertEqual(response.status_code, 400)
        self.assertIn('online payment', response.data['detail'])
        self.assertFalse(Payment.objects.filter(channel='cash').exists())

    @mock.patch('payments.registrations.check', return_value=False)
    @override_settings(SQUAD_SECRET_KEY='sandbox_sk_dummy')
    def test_cash_retires_an_old_checkout_and_a_late_capture_is_flagged(self, _check):
        from payments.models import Payment
        from payments.services import PaymentService
        old = self.open_checkout(minutes_ago=45)
        response = self.take_group_cash()
        self.assertEqual(response.status_code, 200, response.data)
        old.refresh_from_db()
        self.assertEqual(old.status, Payment.Status.CANCELLED)
        self.assertTrue(old.metadata['superseded_by_cash'])
        # Squad says it was paid after all: kept, flagged, nothing settled twice.
        with mock.patch('events.batches.refresh') as refresh:
            payment, completed = PaymentService()._complete(
                old.reference, {'amount': 1400000, 'raw': {}, 'channel': 'card'})
        self.assertFalse(completed)
        refresh.assert_not_called()
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertTrue(payment.metadata['late_after_cash'])

    def test_a_checkout_started_while_cash_is_taken_stops_the_cash(self):
        from payments import cash
        from payments.models import Payment
        real = cash.retire_checkouts

        def then_a_checkout_starts(payments, user):
            real(payments, user)
            # What a coordinator's "Pay now" does between the scan and the lock.
            self.open_checkout(minutes_ago=0)
        with mock.patch('payments.registrations.check', return_value=False), \
                mock.patch('payments.cash.retire_checkouts', side_effect=then_a_checkout_starts):
            response = self.take_group_cash()
        self.assertEqual(response.status_code, 400)
        self.assertIn('started just now', response.data['detail'])
        self.assertFalse(Payment.objects.filter(channel='cash').exists())

    def test_cash_asks_about_every_open_checkout(self):
        for minutes in (40, 80, 120, 160, 200, 240, 280):
            self.open_checkout(minutes_ago=minutes)
        with mock.patch('payments.registrations.check', return_value=False) as check:
            response = self.take_group_cash()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(check.call_count, 7)

    @override_settings(SQUAD_SECRET_KEY='sandbox_sk_dummy')
    def test_a_checkout_already_paid_is_recorded_before_cash(self):
        from payments.models import Payment
        from payments.services import PaymentService
        paid = self.open_checkout(minutes_ago=2)

        def squad_says_paid(payment):
            PaymentService()._complete(payment.reference,
                                       {'amount': 1400000, 'raw': {}, 'channel': 'card'})
            return True
        with mock.patch('payments.registrations.check', side_effect=squad_says_paid):
            response = self.take_group_cash()
        self.assertEqual(response.status_code, 400)
        paid.refresh_from_db()
        self.assertEqual(paid.status, Payment.Status.SUCCESS)
        self.assertFalse(Payment.objects.filter(channel='cash').exists())

    def test_a_seat_of_no_group_is_not_found(self):
        registration = self.apply()
        self.client.force_authenticate(self.desk)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/group-cash/')
        self.assertEqual(response.status_code, 404)


def waiting_receipt(**target):
    """A transfer receipt sent and not yet checked."""
    from datetime import date
    from payments.models import PaymentReceipt
    return PaymentReceipt.objects.create(
        amount_claimed=Decimal('7000'), paid_on=date(2026, 12, 1), file='receipts/x.pdf',
        file_sha256='0' * 64, **target)


class WholeEventTests(ApplicationTestCase):
    """The registration department and the regional coordinator see everyone."""

    def setUp(self):
        super().setUp()
        self.mine = self.apply()
        self.visitor = self.apply_as_guest()
        # A teen from another region who did not tick "guest".
        outsider = make_user('outsider')
        far = services.add_child(self.tree['r2'], NodeType.PROVINCE, 'Prov 30')
        authz.set_membership(outsider, far, is_primary=True)
        response = self.register(outsider, payload('outsider@example.com'))
        self.assertEqual(response.status_code, 201, response.data)
        self.outsider = EventRegistration.objects.get(pk=response.data['id'])
        self.regional = make_user('regional')
        grant(self.regional, 'regional_coordinator', self.tree['r1'])

    def ids(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(f'{DESK}/registrations/', {'event': self.event.id})
        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        return {row['id']: row for row in rows}

    def test_the_registration_department_sees_every_registration(self):
        rows = self.ids(self.desk)
        self.assertEqual(set(rows), {str(self.mine.id), str(self.visitor.id),
                                     str(self.outsider.id)})
        self.assertTrue(all(row['can_decide'] for row in rows.values()))

    def test_the_regional_coordinator_sees_every_registration(self):
        rows = self.ids(self.regional)
        self.assertEqual(len(rows), 3)
        self.client.force_authenticate(user=self.regional)
        response = self.client.get(f'{DESK}/events/{self.event.id}/')
        self.assertTrue(response.data['whole_event'])
        # The teen from Region 30 comes as a guest, ticked or not.
        self.assertEqual(response.data['totals']['guests'], 2)
        self.outsider.refresh_from_db()
        self.assertTrue(self.outsider.is_guest)
        self.assertIsNone(self.outsider.node)

    def test_the_province_coordinator_sees_only_their_province(self):
        self.assertEqual(set(self.ids(self.coordinator)), {str(self.mine.id)})
        self.client.force_authenticate(user=self.coordinator)
        response = self.client.get(f'{DESK}/events/{self.event.id}/')
        self.assertFalse(response.data['whole_event'])

    def test_an_event_owned_by_nobody(self):
        event = make_event(title='Open Day', applications_enabled=True)
        response = self.register(self.guest, guest_payload('visitor@example.com'), event)
        self.assertEqual(response.status_code, 201, response.data)
        self.client.force_authenticate(user=self.desk)
        rows = self.client.get(f'{DESK}/registrations/', {'event': event.id}).data
        rows = rows['results'] if isinstance(rows, dict) else rows
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]['can_decide'])
        # A province coordinator does not look after a whole-church event.
        self.client.force_authenticate(user=self.coordinator)
        rows = self.client.get(f'{DESK}/registrations/', {'event': event.id}).data
        rows = rows['results'] if isinstance(rows, dict) else rows
        self.assertEqual(rows, [])


class ScopeRuleTests(ApplicationTestCase):
    def test_a_neighbouring_province_in_the_same_region_is_not_a_guest(self):
        event = make_event(title='Province Rally', scope_node=self.other_province,
                           applications_enabled=True)
        registration = EventRegistration.objects.get(pk=self.register(
            self.teen, payload('ada@example.com'), event).data['id'])
        self.assertFalse(registration.is_guest)
        self.assertEqual(registration.node, self.tree['parish_a'])

    def test_a_manager_elsewhere_still_applies(self):
        boss = make_user('boss')
        grant(boss, 'regional_coordinator', self.tree['r2'])
        response = self.register(boss, payload('boss@example.com'))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['approval_status'], Approval.AWAITING)

    def test_confirming_from_the_events_screen_needs_the_right_to_decide(self):
        registration = self.apply()
        manager = make_user('manager')
        grant(manager, 'province_coordinator', self.other_province)
        self.client.force_authenticate(user=manager)
        response = self.client.post(
            f'/api/v1/events/registrations/{registration.id}/update_status/',
            {'status': 'confirmed'}, format='json')
        self.assertIn(response.status_code, (403, 404))
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.AWAITING)

    def test_a_teen_cannot_use_the_managers_actions_on_their_own_place(self):
        registration = self.apply()
        self.client.force_authenticate(user=self.teen)
        base = f'/api/v1/events/registrations/{registration.id}'
        for path, body in (
            ('update_status/', {'status': 'confirmed'}),
            ('update_status/', {'status': 'checked_in'}),
            ('check_in/', {}),
        ):
            response = self.client.post(f'{base}/{path}', body, format='json')
            self.assertEqual(response.status_code, 403, (path, body, response.data))
        registration.refresh_from_db()
        self.assertEqual(registration.approval_status, Approval.AWAITING)
        self.assertIsNone(registration.checked_in_at)
        # Their own ticket still opens.
        self.assertEqual(self.client.get(f'{base}/').status_code, 200)

    def test_the_desk_checks_in_only_where_the_scanner_would(self):
        registration = self.apply()
        applications.approve(self.desk, registration)
        # Placed in Region 30; view and check-in only at Prov 9.
        door = make_user('door')
        authz.set_membership(door, self.tree['r2'], is_primary=True)
        grant(door, 'province_coordinator', self.tree['prov'])
        self.client.force_authenticate(user=door)
        rows = self.client.get(f'{DESK}/registrations/', {'event': self.event.id}).data
        rows = rows['results'] if isinstance(rows, dict) else rows
        self.assertEqual([row['id'] for row in rows], [str(registration.id)])
        self.assertFalse(rows[0]['can_check_in'])
        response = self.client.post(f'{DESK}/registrations/{registration.id}/checkin/')
        self.assertEqual(response.status_code, 403)
        # The registration department, at the region, may.
        self.client.force_authenticate(user=self.desk)
        response = self.client.post(f'{DESK}/registrations/{registration.id}/checkin/')
        self.assertEqual(response.status_code, 200, response.data)

    def test_an_approved_place_with_no_time_still_expires(self):
        from payments import registrations as registration_payments
        self.event.is_free = False
        self.event.price = Decimal('15000')
        self.event.save()
        registration = self.apply()
        applications.approve(self.coordinator, registration)
        EventRegistration.objects.filter(pk=registration.pk).update(
            approved_at=None, created_at=timezone.now() - timedelta(days=3))
        with override_settings(UNPAID_REGISTRATION_HOLD_HOURS=24,
                               SQUAD_SECRET_KEY='sandbox_sk_test'), \
                mock.patch('payments.registrations._announce_released'):
            self.assertEqual(registration_payments.expire_unpaid(), 1)


class PushTests(ApplicationTestCase):
    def notes(self, user, **filters):
        from notifications.models import Notification
        return Notification.objects.filter(user=user, **filters)

    def test_the_province_coordinator_is_told_of_a_new_application(self):
        registration = self.apply()
        note = self.notes(self.coordinator, title='New application').get()
        self.assertIn('Ada Obi', note.body)
        self.assertEqual(note.deep_link, f'/console/desk/{self.event.id}')
        # Not the whole region for one teen in one province.
        self.assertFalse(self.notes(self.desk, title='New application').exists())
        self.assertFalse(self.notes(self.other_coordinator).exists())
        self.assertEqual(registration.approval_status, Approval.AWAITING)

    def test_the_registration_department_is_told_of_a_guest(self):
        self.apply_as_guest()
        note = self.notes(self.desk, title='New application').get()
        self.assertIn('a guest from RCCG Region 12', note.body)
        self.assertFalse(self.notes(self.coordinator, title='New application').exists())

    def test_the_teen_is_told_when_confirmed_or_declined(self):
        registration = self.apply()
        with self.captureOnCommitCallbacks(execute=True):
            applications.approve(self.coordinator, registration)
        self.assertTrue(self.notes(self.teen, title='You are in!').exists())

        visitor = self.apply_as_guest()
        with self.captureOnCommitCallbacks(execute=True):
            applications.decline(self.desk, visitor, 'The camp is for Region 63 only')
        self.assertTrue(self.notes(self.guest, title='About your application').exists())

    def test_an_event_no_area_owns_still_reaches_the_desk(self):
        event = make_event(
            title='Open Night', scope_node=None,
            applications_enabled=True, group_registration_only=True,
            group_registration_enabled=True)
        self.apply_as_guest(event)
        self.assertTrue(self.notes(self.desk, title='New application').exists())
        self.assertFalse(self.notes(self.coordinator, title='New application').exists())

    def test_no_one_is_told_when_nothing_waits(self):
        event = make_event(title='Hangout')
        self.register(self.teen, payload('ada@example.com'), event)
        self.assertFalse(self.notes(self.coordinator, title='New application').exists())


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

    def test_one_province_at_a_time(self):
        self.client.force_authenticate(user=self.desk)

        def ids(**params):
            response = self.client.get(
                f'{DESK}/registrations/', {'event': self.event.id, **params})
            rows = response.data['results'] if isinstance(response.data, dict) else response.data
            return {row['id'] for row in rows}

        self.assertEqual(ids(province='lagos_province_9'), {str(self.mine.id)})
        self.assertEqual(ids(province='lagos_province_28'), {str(self.theirs.id)})
        self.assertEqual(ids(province='guest'), {str(self.visitor.id)})
        # Combines with the other filters.
        self.assertEqual(ids(province='lagos_province_28', show='awaiting'), {str(self.theirs.id)})
        self.assertEqual(ids(province='lagos_province_28', search='nobody'), set())
        # "Not given": an older registration with no province.
        EventRegistration.objects.filter(pk=self.theirs.pk).update(attendee_province='')
        self.assertEqual(ids(province='none'), {str(self.theirs.id)})

    def test_a_coordinator_cannot_reach_another_province_through_the_filter(self):
        self.client.force_authenticate(user=self.coordinator)
        response = self.client.get(
            f'{DESK}/registrations/', {'event': self.event.id, 'province': 'lagos_province_28'})
        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        self.assertEqual(rows, [])

    def test_export_one_province(self):
        self.client.force_authenticate(user=self.desk)
        response = self.client.get(
            f'{DESK}/registrations/export/', {'event': self.event.id, 'province': 'guest'})
        self.assertEqual(response.status_code, 200)
        body = response.content.decode('utf-8-sig')
        self.assertEqual(len(body.strip().splitlines()), 2)  # the heading and the guest

    def test_a_teen_has_no_desk(self):
        self.client.force_authenticate(user=self.teen)
        self.assertEqual(self.client.get(f'{DESK}/events/').status_code, 403)

    def test_by_province(self):
        self.client.force_authenticate(user=self.desk)
        response = self.client.get(f'{DESK}/events/{self.event.id}/')
        names = {row['province']: row['count'] for row in response.data['by_province']}
        self.assertEqual(names, {'lagos_province_9': 1, 'lagos_province_28': 1, 'guest': 1})
        self.assertTrue(response.data['can_approve'])

    def test_a_province_with_nobody_coming_can_still_be_picked(self):
        # Everyone from province 28 was cancelled: it still has a row, with 0,
        # so the desk can pick it and see them under Declined or Everyone.
        EventRegistration.objects.filter(pk=self.theirs.pk).update(
            status=EventRegistration.Status.CANCELLED)
        self.client.force_authenticate(user=self.desk)
        response = self.client.get(f'{DESK}/events/{self.event.id}/')
        rows = {row['province']: (row['count'], row['awaiting'])
                for row in response.data['by_province']}
        self.assertEqual(rows['lagos_province_28'], (0, 0))
        self.assertEqual(rows['lagos_province_9'][0], 1)
        # The ones with people coming come first.
        self.assertEqual(response.data['by_province'][-1]['province'], 'lagos_province_28')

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
        self.assertIn('registrations.cash', role.permission_codes())
        for coordinator in ('province_coordinator', 'regional_coordinator',
                            'national_coordinator'):
            self.assertNotIn('registrations.cash',
                             Role.objects.get(code=coordinator).permission_codes())

    def test_an_event_says_it_takes_applications(self):
        self.client.force_authenticate(user=self.teen)
        response = self.client.get(f'/api/v1/events/events/{self.event.id}/')
        self.assertTrue(response.data['applications_enabled'])
        self.assertIsInstance(self.event, Event)
