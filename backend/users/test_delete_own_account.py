"""Deleting your own account (`POST /auth/me/delete/`): confirmation, places, what is kept."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from events.models import EventRegistration
from events.test_registration_counters import make_event, make_registration
from users.models import AuditLog, User

Status = EventRegistration.Status
Payment = EventRegistration.PaymentStatus
URL = '/api/v1/auth/me/delete/'


class DeleteOwnAccountTests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username='ada', email='ada@example.com', password='right-pass-1')
        self.client.force_authenticate(self.user)

    def gone(self):
        return not User.objects.filter(pk=self.user.pk).exists()

    def test_the_right_password_deletes_the_account(self):
        response = self.client.post(URL, {'password': 'right-pass-1'}, format='json')
        self.assertEqual(response.status_code, 204)
        self.assertTrue(self.gone())

    def test_a_wrong_or_missing_password_is_refused(self):
        for body in ({'password': 'wrong'}, {}, {'confirm': 'DELETE'}):
            response = self.client.post(URL, body, format='json')
            self.assertEqual(response.status_code, 400, body)
        self.assertFalse(self.gone())

    def test_an_account_without_a_password_types_delete(self):
        self.user.set_unusable_password()
        self.user.save()
        self.assertEqual(
            self.client.post(URL, {'confirm': 'nope'}, format='json').status_code, 400)
        self.assertFalse(self.gone())
        self.assertEqual(
            self.client.post(URL, {'confirm': 'delete'}, format='json').status_code, 204)
        self.assertTrue(self.gone())

    def test_has_password_says_which_confirmation_to_ask_for(self):
        self.assertTrue(self.client.get('/api/v1/auth/me/').data['has_password'])
        self.user.set_unusable_password()
        self.user.save()
        self.assertFalse(self.client.get('/api/v1/auth/me/').data['has_password'])

    def test_signed_out_is_refused(self):
        self.client.force_authenticate(None)
        self.assertIn(
            self.client.post(URL, {'password': 'right-pass-1'}, format='json').status_code,
            (401, 403))
        self.assertFalse(self.gone())

    def test_a_superuser_cannot_delete_itself(self):
        self.user.is_superuser = True
        self.user.save()
        response = self.client.post(URL, {'password': 'right-pass-1'}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.gone())

    def test_a_free_place_is_cancelled_and_the_row_kept(self):
        registration = make_registration(
            make_event(), email=self.user.email, user=self.user, status=Status.CONFIRMED)
        self.client.post(URL, {'password': 'right-pass-1'}, format='json')
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.CANCELLED)
        self.assertIsNone(registration.user)

    def test_a_place_at_an_event_that_has_ended_keeps_its_status(self):
        past = make_event(
            start_datetime=timezone.now() - timedelta(days=3),
            end_datetime=timezone.now() - timedelta(days=2),
        )
        registration = make_registration(
            past, email=self.user.email, user=self.user, status=Status.CONFIRMED)
        self.client.post(URL, {'password': 'right-pass-1'}, format='json')
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.CONFIRMED)
        self.assertIsNone(registration.user)

    def test_a_paid_place_stays_booked_under_its_name_and_email(self):
        event = make_event(is_free=False, price=5000)
        registration = make_registration(
            event, email=self.user.email, user=self.user,
            status=Status.CONFIRMED, payment_status=Payment.PAID)
        self.assertEqual(
            self.client.post(URL, {'password': 'right-pass-1'}, format='json').status_code, 204)
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.CONFIRMED)
        self.assertEqual(registration.payment_status, Payment.PAID)
        self.assertEqual(registration.attendee_email, 'ada@example.com')
        self.assertIsNone(registration.user)

    def test_a_place_whose_payment_is_on_its_way_is_kept(self):
        event = make_event(is_free=False, price=5000)
        registration = make_registration(
            event, email=self.user.email, user=self.user,
            status=Status.PENDING, payment_status=Payment.PENDING)
        self.client.post(URL, {'password': 'right-pass-1'}, format='json')
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.PENDING)

    def test_a_place_whose_payment_failed_is_kept_for_a_retry(self):
        # A failed payment can be retried in a new checkout that settles later,
        # so only free places are ever cancelled.
        event = make_event(is_free=False, price=5000)
        registration = make_registration(
            event, email=self.user.email, user=self.user,
            status=Status.PENDING, payment_status=Payment.FAILED)
        self.client.post(URL, {'password': 'right-pass-1'}, format='json')
        registration.refresh_from_db()
        self.assertEqual(registration.status, Status.PENDING)
        self.assertEqual(registration.attendee_email, 'ada@example.com')

    def test_the_audit_log_keeps_no_personal_details(self):
        user_id = str(self.user.pk)
        self.client.post(URL, {'password': 'right-pass-1'}, format='json')
        entry = AuditLog.objects.get(entity_type='User', entity_id=user_id)
        self.assertEqual(entry.action, AuditLog.ActionType.DELETE)
        self.assertIsNone(entry.old_values)
        self.assertNotIn('ada', str(entry.new_values))
