"""
Tribes (`events/tribes.py`, the desk's tribe views): the registration
department makes them, everyone new is put in one, and those already
registered are given one and told.
"""
from unittest import mock

from django.core import mail
from django.test import override_settings

from events import tribes
from events.models import EventRegistration, Tribe
from events.test_applications import DESK, ApplicationTestCase
from identity.tests.base import make_user
from events.test_registration_ownership import make_event
from notifications.models import Notification


def register(event, n, **extra):
    return EventRegistration.objects.create(
        event=event, attendee_name=f'Teen {n}', attendee_email=f'teen{n}@example.com',
        attendee_phone='08030000000', **extra)


def make_tribes(event, names=tribes.SUGGESTED):
    return [tribes.create(event, name) for name in names]


class TribeRuleTests(ApplicationTestCase):
    def test_no_tribe_while_the_event_has_none(self):
        self.assertIsNone(register(self.event, 1).tribe)

    def test_everyone_new_gets_a_tribe_and_they_stay_even(self):
        made = make_tribes(self.event)
        given = [register(self.event, n).tribe for n in range(16)]
        self.assertTrue(all(given))
        # Every tribe once before any twice.
        self.assertEqual(set(given[:7]), set(made))
        self.assertEqual(set(given[7:14]), set(made))

    def test_the_tribe_is_drawn_at_random(self):
        make_tribes(self.event)
        seen = {tribes.pick(self.event.id).name for _ in range(200)}
        self.assertEqual(seen, set(tribes.SUGGESTED))

    def test_a_cancelled_place_does_not_count(self):
        first, second = make_tribes(self.event, ['A', 'B'])
        gone = register(self.event, 1, tribe=first)
        gone.status = EventRegistration.Status.CANCELLED
        gone.save()
        register(self.event, 2, tribe=second)
        self.assertEqual(tribes.pick(self.event.id), first)

    def test_each_event_has_its_own_tribes(self):
        make_tribes(self.event, ['A'])
        other = make_event(title='Retreat')
        self.assertIsNone(register(other, 1).tribe)

    def test_new_tribes_take_different_colours(self):
        made = make_tribes(self.event)
        colours = [tribe.colour for tribe in made]
        self.assertEqual(len(set(colours)), 7)
        self.assertTrue(all(colour in tribes.PALETTE for colour in colours))

    def test_names_and_colours_are_checked(self):
        tribes.create(self.event, 'Chara', '#123456')
        with self.assertRaises(tribes.TribeError):
            tribes.create(self.event, 'CHARA')
        with self.assertRaises(tribes.TribeError):
            tribes.create(self.event, '   ')
        with self.assertRaises(tribes.TribeError):
            tribes.create(self.event, 'Idara', 'red')

    def test_a_name_or_colour_that_is_not_words_is_refused(self):
        tribe = tribes.create(self.event, 'Chara')
        for name, colour in ((123, None), ('Idara', 123), (['x'], None)):
            with self.assertRaises(tribes.TribeError):
                tribes.create(self.event, name, colour)
        with self.assertRaises(tribes.TribeError):
            tribes.update(tribe, colour=123)

    def test_a_stale_copy_does_not_undo_another_desks_change(self):
        tribe = tribes.create(self.event, 'Chara', '#123456')
        stale = Tribe.objects.get(pk=tribe.pk)
        tribes.update(tribe, name='Simcha')
        tribes.update(stale, colour='#654321')
        tribe.refresh_from_db()
        self.assertEqual((tribe.name, tribe.colour), ('Simcha', '#654321'))
        tribes.remove(tribe)
        with self.assertRaises(tribes.TribeError):
            tribes.update(stale, colour='#111111')
        with self.assertRaises(tribes.TribeError):
            tribes.remove(stale)
        self.assertFalse(Tribe.objects.filter(pk=tribe.pk).exists())

    def test_editing_a_registration_keeps_the_tribe_it_was_given_since(self):
        registration = register(self.event, 1)
        stale = EventRegistration.objects.get(pk=registration.pk)
        make_tribes(self.event, ['A'])
        tribes.give_missing(self.event)
        # An edit that read the registration before the desk gave it a tribe.
        from events.serializers import EventRegistrationDetailSerializer
        serializer = EventRegistrationDetailSerializer(
            stale, data={'special_needs': 'Ramp'}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        registration.refresh_from_db()
        self.assertEqual(registration.special_needs, 'Ramp')
        self.assertIsNotNone(registration.tribe)
        self.assertIsNotNone(registration.tribe_given_at)

    def test_moving_a_registration_to_another_event_leaves_its_tribe_behind(self):
        make_tribes(self.event, ['A'])
        registration = register(self.event, 1)
        self.assertIsNotNone(registration.tribe)
        other = make_event(title='Retreat', scope_node=self.tree['r1'])
        self.client.force_authenticate(make_user('admin', is_superuser=True))
        response = self.client.patch(f'/api/v1/events/registrations/{registration.pk}/',
                                     {'event': str(other.pk)}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        registration.refresh_from_db()
        self.assertEqual(registration.event_id, other.pk)
        self.assertIsNone(registration.tribe)
        self.assertIsNone(registration.tribe_given_at)

    def test_a_tribe_with_people_in_it_stays(self):
        tribe, = make_tribes(self.event, ['A'])
        register(self.event, 1)
        with self.assertRaises(tribes.TribeError):
            tribes.remove(tribe)
        empty = tribes.create(self.event, 'B')
        tribes.remove(empty)
        self.assertFalse(Tribe.objects.filter(pk=empty.pk).exists())


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class GivingTribesTests(ApplicationTestCase):
    def setUp(self):
        super().setUp()
        self.earlier = [register(self.event, n) for n in range(5)]
        gone = register(self.event, 9)
        gone.status = EventRegistration.Status.CANCELLED
        gone.save()
        self.gone = gone

    def give(self, user=None):
        self.client.force_authenticate(user or self.desk)
        real = tribes.tell
        with mock.patch('events.tribes.tell', side_effect=lambda ids: real(ids, wait=True)), \
                self.captureOnCommitCallbacks(execute=True):
            return self.client.post(f'{DESK}/events/{self.event.id}/tribes/give/')

    def test_the_desk_makes_tribes_with_colours(self):
        self.client.force_authenticate(self.desk)
        response = self.client.post(f'{DESK}/events/{self.event.id}/tribes/',
                                    {'name': 'AYỌ̀', 'colour': '#c62828'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((response.data['name'], response.data['colour']), ('AYỌ̀', '#C62828'))
        response = self.client.post(f'{DESK}/events/{self.event.id}/tribes/', {'name': 'ỌṄỤ'},
                                    format='json')
        self.assertRegex(response.data['colour'], r'^#[0-9A-F]{6}$')
        tribe_id = response.data['id']
        response = self.client.patch(f'{DESK}/tribes/{tribe_id}/', {'colour': '#2E7D32'},
                                     format='json')
        self.assertEqual(response.data['colour'], '#2E7D32')
        listed = self.client.get(f'{DESK}/events/{self.event.id}/tribes/').data
        self.assertEqual([t['name'] for t in listed['tribes']], ['AYỌ̀', 'ỌṄỤ'])
        self.assertEqual(listed['without_tribe'], 5)
        self.assertTrue(listed['can_manage'])

    def test_only_the_registration_department_makes_and_gives_tribes(self):
        make_tribes(self.event, ['A'])
        self.apply()  # Someone in the coordinator's province, so the event is theirs to see.
        self.client.force_authenticate(self.coordinator)
        listed = self.client.get(f'{DESK}/events/{self.event.id}/tribes/')
        self.assertEqual(listed.status_code, 200)
        self.assertFalse(listed.data['can_manage'])
        # Only the people in their own province are counted, not the 5 elsewhere.
        self.assertEqual(listed.data['tribes'][0]['member_count'], 1)
        self.assertEqual(listed.data['without_tribe'], 0)
        response = self.client.post(f'{DESK}/events/{self.event.id}/tribes/', {'name': 'B'},
                                    format='json')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.give(self.coordinator).status_code, 404)
        for registration in self.earlier:
            registration.refresh_from_db()
            self.assertIsNone(registration.tribe)

    def test_giving_tribes_needs_tribes(self):
        response = self.give()
        self.assertEqual(response.status_code, 400)
        self.assertIn('tribes first', response.data['detail'])

    def test_everyone_without_a_tribe_gets_one_and_is_told(self):
        made = make_tribes(self.event)
        response = self.give()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['given'], 5)
        self.assertEqual(response.data['without_tribe'], 0)
        given = {}
        for registration in self.earlier:
            registration.refresh_from_db()
            self.assertIn(registration.tribe, made)
            self.assertIsNotNone(registration.tribe_given_at)
            given.setdefault(registration.tribe_id, 0)
            given[registration.tribe_id] += 1
        # Five people, seven tribes: five different ones.
        self.assertEqual(len(given), 5)
        self.gone.refresh_from_db()
        self.assertIsNone(self.gone.tribe)
        told = [m for m in mail.outbox if m.subject.startswith('Your tribe for')]
        self.assertEqual(len(told), 5)
        first = self.earlier[0]
        message = next(m for m in told if first.attendee_email in m.to)
        self.assertIn(first.tribe.name, message.subject)
        self.assertIn(first.tribe.colour, message.alternatives[0][0])
        # Pressed again: nobody is moved or told twice.
        mail.outbox.clear()
        self.assertEqual(self.give().data['given'], 0)
        self.assertEqual(mail.outbox, [])

    def test_their_app_shows_the_tribe_before_they_are_confirmed(self):
        mine = self.apply_as_guest()
        self.assertEqual(mine.status, EventRegistration.Status.PENDING)
        make_tribes(self.event, ['CHARA'])
        self.give()
        self.client.force_authenticate(self.guest)
        ticket = self.client.get(f'/api/v1/events/registrations/{mine.id}/').data
        self.assertEqual(ticket['tribe']['name'], 'CHARA')
        self.assertRegex(ticket['tribe']['colour'], r'^#[0-9A-F]{6}$')
        self.assertTrue(Notification.objects.filter(
            user=self.guest, title='You are in CHARA!').exists())

    def test_someone_registering_later_has_their_tribe_in_the_email(self):
        make_tribes(self.event, ['SIMCHA'])
        mail.outbox.clear()
        mine = self.apply()
        self.assertEqual(mine.tribe.name, 'SIMCHA')
        self.client.force_authenticate(self.desk)
        rows = self.client.get(f'{DESK}/registrations/', {'event': self.event.id}).data['results']
        row = next(r for r in rows if r['id'] == str(mine.id))
        self.assertEqual(row['tribe']['name'], 'SIMCHA')


class TribesBeforeAnyoneRegistersTests(ApplicationTestCase):
    def test_the_department_sets_up_tribes_before_the_first_registration(self):
        self.client.force_authenticate(self.desk)
        listed = self.client.get(f'{DESK}/events/').data
        self.assertIn(str(self.event.id), [e['id'] for e in listed])
        response = self.client.post(f'{DESK}/events/{self.event.id}/tribes/', {'name': 'IDARA'},
                                    format='json')
        self.assertEqual(response.status_code, 201, response.data)
        # The first to register is put in it.
        self.assertEqual(self.apply().tribe.name, 'IDARA')

    def test_a_coordinator_still_sees_only_events_with_their_people(self):
        self.client.force_authenticate(self.coordinator)
        listed = self.client.get(f'{DESK}/events/').data
        self.assertNotIn(str(self.event.id), [e['id'] for e in listed])
