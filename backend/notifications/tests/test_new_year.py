"""The Happy New Year message: everybody, once, and only on the day."""
from datetime import date
from unittest import mock

from django.test import TestCase

from notifications import new_year, services
from notifications.models import Notification

from .test_services import DaytimeMixin, make_user, subscribe


class NewYearGreetingTests(DaytimeMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.today = mock.patch.object(new_year, 'app_today', return_value=new_year.DAY).start()
        self.push = mock.patch.object(services, 'push_backend').start()
        self.addCleanup(mock.patch.stopall)

    def test_everybody_once(self):
        teen, other = make_user('tobi'), make_user('ada')
        teen.first_name = 'Tobi'
        teen.save()
        subscribe(teen)
        self.assertEqual(2, new_year.send_greetings())
        self.assertEqual(0, new_year.send_greetings())
        self.assertEqual('Happy New Year, Tobi! 🎉', Notification.objects.get(user=teen).title)
        self.assertEqual('Happy New Year! 🎉', Notification.objects.get(user=other).title)
        self.assertEqual(1, self.push.return_value.send.call_count)

    def test_muted_announcements_are_not_pushed(self):
        teen = make_user()
        subscribe(teen, 'https://push.example/muted')
        preference = services.preferences_for(teen)
        preference.announcements_enabled = False
        preference.save()
        new_year.send_greetings()
        self.push.return_value.send.assert_not_called()

    def test_closed_accounts_and_other_days_get_nothing(self):
        gone = make_user('gone')
        gone.is_active = False
        gone.save()
        self.assertEqual(0, new_year.send_greetings())
        make_user('later')
        for day in (date(2027, 1, 2), date(2028, 1, 1)):
            self.today.return_value = day
            self.assertEqual(0, new_year.send_greetings())

    def test_a_long_list_is_finished_by_the_next_call(self):
        for name in ('a', 'b', 'c'):
            make_user(name)
        with mock.patch.object(new_year.time, 'monotonic', side_effect=[0, 1, 999]):
            self.assertEqual(1, new_year.send_greetings())
        self.assertEqual(2, new_year.send_greetings())
