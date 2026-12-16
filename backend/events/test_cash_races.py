"""
Cash at the venue racing an online checkout, on two real database connections.

A checkout is created under a lock on what it pays for (`payments.registrations
.start` locks the registration, `payments.batch_payments.start` the group).
Cash scans and retires open checkouts first, then takes that same lock
(`payments.cash`). These tests hold the lock in one thread while starting a
checkout, run the cash in another, and check that the cash waits for the lock
and is then refused because a checkout has just started.
"""
import threading
import time
from decimal import Decimal

from django.db import connection, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from events import applications, batches
from events.models import EventRegistration, RegistrationBatch
from events.test_applications import ApplicationTestCase
from payments.models import Payment

WAIT = 10  # seconds; a thread still waiting after this has deadlocked


class TwoConnections(TransactionTestCase):
    client_class = APIClient

    setUp = ApplicationTestCase.setUp
    register = ApplicationTestCase.register
    apply_as_guest = ApplicationTestCase.apply_as_guest

    def race(self, lock_target, start_checkout, take_cash):
        """
        Thread one locks the target and, once the cash is waiting on that lock,
        starts a checkout and commits. Thread two takes the cash. Returns what
        the cash raised, or None.
        """
        locked, go = threading.Event(), threading.Event()
        outcome = {}

        def checkout():
            try:
                with transaction.atomic():
                    lock_target()
                    locked.set()
                    go.wait(WAIT)
                    start_checkout()
            finally:
                connection.close()

        def cash():
            try:
                take_cash()
            except Exception as exc:  # noqa: BLE001 - the test inspects it
                outcome['error'] = exc
            finally:
                connection.close()

        first = threading.Thread(target=checkout)
        first.start()
        self.assertTrue(locked.wait(WAIT))
        second = threading.Thread(target=cash)
        second.start()
        time.sleep(0.5)
        # Still running: the cash is blocked on the checkout's lock.
        self.assertTrue(second.is_alive())
        go.set()
        first.join(WAIT)
        second.join(WAIT)
        self.assertFalse(first.is_alive() or second.is_alive(), 'deadlocked')
        return outcome.get('error')


class OneTicketTests(TwoConnections):
    def setUp(self):
        super().setUp()
        self.event.is_free = False
        self.event.price = Decimal('15000')
        self.event.save()
        self.registration = self.apply_as_guest()
        applications.approve(self.desk, self.registration)

    def lock(self):
        EventRegistration.objects.select_for_update().get(pk=self.registration.pk)

    def take_cash(self):
        applications.approve(self.desk, self.registration, paid_cash=True)

    def test_a_checkout_started_under_the_lock_stops_the_cash(self):
        def start_checkout():
            Payment.objects.create(
                registration=self.registration, amount=Decimal('15000'), reference='SQ-RACE',
                payer_email='visitor@example.com', description='Ticket',
                authorization_url='https://pay.example/x')
        error = self.race(self.lock, start_checkout, self.take_cash)
        self.assertIsInstance(error, applications.ApplicationError)
        self.assertIn('started just now', str(error))
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.payment_status, EventRegistration.PaymentStatus.PENDING)
        self.assertFalse(Payment.objects.filter(channel='cash').exists())

    def test_the_cash_goes_through_once_the_lock_is_let_go(self):
        error = self.race(self.lock, lambda: None, self.take_cash)
        self.assertIsNone(error)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.payment_status, EventRegistration.PaymentStatus.PAID)


class GroupTests(TwoConnections):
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
        self.batch = RegistrationBatch.objects.get(pk=response.data['id'])

    def lock(self):
        RegistrationBatch.objects.select_for_update().get(pk=self.batch.pk)

    def take_cash(self):
        batches.take_cash(self.desk, self.batch)

    def test_a_checkout_started_under_the_lock_stops_the_cash(self):
        def start_checkout():
            Payment.objects.create(
                batch=self.batch, amount=Decimal('14000'), reference='SQ-RACE',
                payer_email='coord@example.com', description='Group',
                authorization_url='https://pay.example/x')
        error = self.race(self.lock, start_checkout, self.take_cash)
        self.assertIsInstance(error, batches.BatchError)
        self.assertIn('started just now', str(error))
        self.assertFalse(Payment.objects.filter(channel='cash').exists())

    def test_the_cash_goes_through_once_the_lock_is_let_go(self):
        error = self.race(self.lock, lambda: None, self.take_cash)
        self.assertIsNone(error)
        self.assertTrue(Payment.objects.filter(channel='cash', batch=self.batch).exists())
