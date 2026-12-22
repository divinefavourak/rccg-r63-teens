"""
During an event (`events/programme.py`): the timetable, the Bible study
outlines with their teacher's edition, and the organisers' updates.
"""
import json
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest import mock

from django.utils import timezone

from events import notifications as event_notifications
from events import programme
from events.models import (
    Event, EventRegistration, EventSession, EventUpdate, SessionOutline,
)
from events.test_applications import ApplicationTestCase, grant
from events.test_registration_ownership import make_event
from identity import authorization as authz
from identity.tests.base import make_user
from notifications.models import Notification

API = '/api/v1/events'
SECRET = 'Answer: abide means to stay.'
Status = EventRegistration.Status


class ProgrammeTestCase(ApplicationTestCase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.camp = make_event(
            title='Camp', scope_node=self.tree['r1'],
            start_datetime=now - timedelta(days=1), end_datetime=now + timedelta(days=2))
        self.study = EventSession.objects.create(
            event=self.camp, title='Bible Study 1', starts_at=now)
        for section in ('children', 'teens'):
            SessionOutline.objects.create(
                session=self.study, section=section, title=f'Abide ({section})',
                body='Stay in the vine.', teacher_notes=SECRET, is_published=True)

        self.teacher = make_user('teacher')
        authz.set_membership(self.teacher, self.tree['parish_a'], is_primary=True)
        grant(self.teacher, 'teacher', self.tree['parish_a'])
        self.manager = make_user('manager')
        grant(self.manager, 'regional_coordinator', self.tree['r1'])

    def place(self, who, age=15, status=Status.CHECKED_IN, **extra):
        return EventRegistration.objects.create(**{
            'event': self.camp, 'user': who, 'attendee_name': who.username,
            'attendee_email': who.email, 'attendee_phone': '0803', 'attendee_age': age,
            'status': status, **extra})

    def live(self, user=None, event=None):
        self.client.force_authenticate(user=user)
        response = self.client.get(f'{API}/live/{(event or self.camp).id}/')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def sections(self, body):
        return [o['section'] for o in body['sessions'][0]['outlines']]


class WhoGetsWhatTests(ProgrammeTestCase):
    def test_a_teen_gets_the_teens_outline_without_the_teachers_notes(self):
        self.place(self.teen)
        body = self.live(self.teen)
        self.assertEqual(self.sections(body), ['teens'])
        self.assertFalse(body['can_teach'])
        self.assertNotIn('teacher_notes', json.dumps(body))
        self.assertNotIn(SECRET, json.dumps(body))

    def test_ages_fall_in_two_sections(self):
        registration = self.place(self.teen)
        for age, expected in ((6, ['children']), (12, ['children']), (13, ['teens']),
                              (25, ['teens']), (30, ['children', 'teens']),
                              (None, ['children', 'teens'])):
            registration.attendee_age = age
            self.assertEqual(programme.sections_for(self.teen, registration), expected, age)

    def test_a_teacher_gets_both_with_the_notes_registered_or_not(self):
        body = self.live(self.teacher)
        self.assertTrue(body['can_teach'])
        self.assertEqual(self.sections(body), ['children', 'teens'])
        self.assertEqual(body['sessions'][0]['outlines'][0]['teacher_notes'], SECRET)

    def test_the_registration_desk_does_not_get_the_teachers_edition(self):
        self.assertNotIn(SECRET, json.dumps(self.live(self.desk)))

    def test_someone_not_registered_gets_the_timetable_only(self):
        EventUpdate.objects.create(event=self.camp, title='Lunch at 2')
        for user in (None, self.teen):
            body = self.live(user)
            self.assertEqual(body['sessions'][0]['title'], 'Bible Study 1')
            self.assertEqual(self.sections(body), [])
            self.assertEqual(body['updates'], [])

    def test_a_cancelled_or_waiting_place_does_not_open_the_outlines(self):
        for status in (Status.CANCELLED, Status.WAITLISTED):
            registration = self.place(self.teen, status=status)
            self.assertEqual(self.sections(self.live(self.teen)), [])
            registration.delete()

    def test_a_guest_from_another_region_who_is_registered_gets_in(self):
        authz.set_membership(self.guest, self.tree['r2'], is_primary=True)
        self.client.force_authenticate(user=self.guest)
        url = f'{API}/live/{self.camp.id}/'
        self.assertEqual(self.client.get(url).status_code, 404)
        self.place(self.guest)
        self.assertEqual(self.sections(self.client.get(url).json()), ['teens'])

    def test_a_draft_outline_shows_to_nobody_until_published(self):
        SessionOutline.objects.update(is_published=False)
        self.place(self.teen)
        self.assertEqual(self.sections(self.live(self.teen)), [])
        self.assertEqual(self.sections(self.live(self.teacher)), [])

    def test_a_draft_event_is_not_found(self):
        Event.objects.filter(pk=self.camp.pk).update(status='draft')
        self.client.force_authenticate(user=self.manager)
        self.assertEqual(self.client.get(f'{API}/live/{self.camp.id}/').status_code, 404)


class TimeZoneTests(ProgrammeTestCase):
    def test_times_are_given_in_the_events_own_zone(self):
        self.study.starts_at = datetime(2026, 12, 22, 23, 30, tzinfo=dt_timezone.utc)
        self.study.save()
        for name, expected in (('Africa/Lagos', '2026-12-23T00:30:00+01:00'),
                               ('Asia/Dubai', '2026-12-23T03:30:00+04:00'),
                               ('Not/AZone', '2026-12-23T00:30:00+01:00')):
            Event.objects.filter(pk=self.camp.pk).update(timezone_name=name)
            self.assertEqual(self.live()['sessions'][0]['starts_at'], expected)


class WritingTests(ProgrammeTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(user=self.manager)

    def add(self, **data):
        return self.client.post(
            f'{API}/programme/{self.camp.id}/sessions/',
            {'title': 'Worship', 'starts_at': '2026-12-23T09:00', **data}, format='json')

    def test_a_time_typed_is_the_time_at_the_camp(self):
        response = self.add(ends_at='2026-12-23T10:30')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['starts_at'], '2026-12-23T09:00:00+01:00')
        session = EventSession.objects.get(pk=response.json()['id'])
        self.assertEqual(session.starts_at, datetime(2026, 12, 23, 8, tzinfo=dt_timezone.utc))

    def test_it_cannot_end_before_it_starts(self):
        self.assertEqual(self.add(ends_at='2026-12-23T08:00').status_code, 400)
        made = self.add(ends_at='2026-12-23T10:00').json()
        response = self.client.patch(
            f"{API}/programme/sessions/{made['id']}/", {'starts_at': '2026-12-23T11:00'},
            format='json')
        self.assertEqual(response.status_code, 400)

    def test_an_outline_is_written_then_rewritten(self):
        url = f'{API}/programme/sessions/{self.study.id}/outlines/teens/'
        for title in ('The vine', 'The true vine'):
            response = self.client.put(
                url, {'title': title, 'is_published': True}, format='json')
            self.assertEqual(response.status_code, 200, response.content)
        outline = self.study.outlines.get(section='teens')
        self.assertEqual(outline.title, 'The true vine')
        self.assertEqual(
            self.client.put(url.replace('teens', 'adults'), {'title': 'x'}).status_code, 404)

    def test_only_whoever_runs_this_event_may_write(self):
        elsewhere = make_user('elsewhere')
        grant(elsewhere, 'regional_coordinator', self.tree['r2'])
        update = EventUpdate.objects.create(event=self.camp, title='Hello')
        calls = [
            ('get', f'{API}/programme/{self.camp.id}/', None),
            ('post', f'{API}/programme/{self.camp.id}/sessions/',
             {'title': 'x', 'starts_at': '2026-12-23T09:00'}),
            ('post', f'{API}/programme/{self.camp.id}/updates/', {'title': 'x'}),
            ('patch', f'{API}/programme/sessions/{self.study.id}/', {'title': 'x'}),
            ('delete', f'{API}/programme/sessions/{self.study.id}/', None),
            ('put', f'{API}/programme/sessions/{self.study.id}/outlines/teens/', {'title': 'x'}),
            ('delete', f'{API}/programme/sessions/{self.study.id}/outlines/teens/', None),
            ('delete', f'{API}/programme/updates/{update.id}/', None),
        ]
        for user in (self.teen, self.teacher, elsewhere):
            self.client.force_authenticate(user=user)
            for method, url, data in calls:
                response = getattr(self.client, method)(url, data, format='json')
                self.assertEqual(response.status_code, 403, (user.username, method, url))


class UpdateTests(ProgrammeTestCase):
    def post(self, **data):
        real = programme.tell
        self.client.force_authenticate(user=self.manager)
        with mock.patch('events.programme.tell', side_effect=lambda pk: real(pk, wait=True)), \
                self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                f'{API}/programme/{self.camp.id}/updates/',
                {'title': 'Lunch has moved to 2pm', **data}, format='json')

    def test_everyone_with_a_place_is_told_once(self):
        self.place(self.teen)
        # Registered by a leader: no account on it, and the email in capitals.
        self.place(self.guest, user=None, attendee_email='VISITOR@example.com',
                   status=Status.CONFIRMED)
        gone = make_user('gone')
        self.place(gone, status=Status.CANCELLED)

        self.assertEqual(self.post().status_code, 201)
        told = Notification.objects.filter(title='Lunch has moved to 2pm')
        self.assertEqual({n.user for n in told}, {self.teen, self.guest})
        self.assertEqual(told[0].deep_link, f'/events/{self.camp.id}')
        self.assertEqual(self.live(self.teen)['updates'][0]['title'], 'Lunch has moved to 2pm')

    def test_no_update_for_an_event_nobody_can_open(self):
        Event.objects.filter(pk=self.camp.pk).update(status='draft')
        self.assertEqual(self.post().status_code, 409)

    def test_a_change_to_the_event_reaches_those_already_checked_in(self):
        self.place(self.teen, status=Status.CHECKED_IN)
        self.assertEqual(event_notifications.notify_event_changed(self.camp, 'New hall.'), 1)
