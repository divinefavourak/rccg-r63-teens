"""Tribes (`events.tribes`) and migration 0017, which put those already registered in one."""
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.test import TestCase

from events import tribes
from events.models import EventRegistration
from events.test_registration_ownership import make_event


def register(event, n, **extra):
    return EventRegistration.objects.create(
        event=event, attendee_name=f'Teen {n}', attendee_email=f'teen{n}@example.com',
        attendee_phone='08030000000', **extra)


class TribeTests(TestCase):
    def setUp(self):
        self.event = make_event(title='Camp Out')

    def test_the_tribes_fill_evenly(self):
        given = [register(self.event, n).tribe for n in range(16)]
        # Every tribe once before any twice, and so on.
        self.assertEqual(sorted(given[:7]), sorted(tribes.TRIBES))
        self.assertEqual(sorted(given[7:14]), sorted(tribes.TRIBES))
        self.assertEqual(len(set(given[14:])), 2)

    def test_the_tribe_is_drawn_at_random(self):
        seen = {tribes.emptiest({}) for _ in range(200)}
        self.assertEqual(seen, set(tribes.TRIBES))
        # Only from those with the fewest people.
        full = {tribe: 1 for tribe in tribes.TRIBES if tribe != 'IDARA'}
        self.assertEqual({tribes.emptiest(full) for _ in range(50)}, {'IDARA'})

    def test_each_event_has_its_own_tribes(self):
        for n in range(7):
            register(self.event, n)
        other = make_event(title='Retreat')
        for n in range(7, 14):
            register(other, n)
        for event in (self.event, other):
            given = EventRegistration.objects.filter(event=event).values_list('tribe', flat=True)
            self.assertEqual(sorted(given), sorted(tribes.TRIBES))

    def test_a_cancelled_place_frees_its_tribe(self):
        first = register(self.event, 1)
        first.status = EventRegistration.Status.CANCELLED
        first.save()
        with mock.patch('events.tribes.random.choice', side_effect=lambda options: options[0]):
            self.assertEqual(register(self.event, 2).tribe, 'AYỌ̀')

    def test_a_tribe_is_kept_when_a_registration_changes(self):
        registration = register(self.event, 1, tribe='CHARA')
        registration.attendee_name = 'Someone Else'
        registration.save()
        registration.refresh_from_db()
        self.assertEqual(registration.tribe, 'CHARA')

    def test_the_migration_puts_those_already_registered_in_tribes(self):
        people = [register(self.event, n) for n in range(3)]
        EventRegistration.objects.update(tribe='')
        migration = import_module('events.migrations.0017_registration_tribe')
        migration.put_everyone_in_a_tribe(apps, None)
        given = [EventRegistration.objects.get(pk=r.pk).tribe for r in people]
        self.assertEqual(len(set(given)), 3)
        self.assertTrue(set(given) <= set(tribes.TRIBES))
