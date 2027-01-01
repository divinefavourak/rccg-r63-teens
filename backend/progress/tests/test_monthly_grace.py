"""The monthly Grace Days actually reaching people."""
import datetime
from unittest import mock

from django.test import TestCase

from backend.celery import app
from progress import services
from progress.models import ActionType
from progress.tasks import grant_monthly_grace

from .base import make_user

D = datetime.date


class MonthlyGraceTests(TestCase):
    def setUp(self):
        self.today = D(2027, 2, 1)
        for name in ('app_today', 'user_today'):
            patcher = mock.patch(f'progress.services.{name}', lambda *a: self.today)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_it_is_scheduled(self):
        self.assertIn('progress.tasks.grant_monthly_grace',
                      {entry['task'] for entry in app.conf.beat_schedule.values()})

    def test_two_each_once_a_month(self):
        teen = make_user()
        make_user('closed', is_active=False)
        self.assertEqual(1, grant_monthly_grace())
        self.assertEqual(0, grant_monthly_grace())
        self.assertEqual(2, services.grace_balance(teen))
        self.today = D(2027, 3, 1)
        grant_monthly_grace()
        self.assertEqual(4, services.grace_balance(teen))

    def test_someone_who_joins_later_in_the_month(self):
        grant_monthly_grace()
        teen = make_user()
        self.assertEqual(1, grant_monthly_grace())
        self.assertEqual(2, services.grace_balance(teen))

    def test_one_failure_does_not_stop_the_rest(self):
        make_user('a')
        make_user('b')
        real = services.grant_monthly_allocation
        with mock.patch('progress.services.grant_monthly_allocation',
                        side_effect=[RuntimeError('x'), 2]):
            self.assertEqual(1, grant_monthly_grace())
        self.assertIs(real, services.grant_monthly_allocation)

    def test_a_missed_day_no_longer_ends_the_streak(self):
        teen = make_user()
        for day in (1, 2, 3):
            services.record_action(teen, ActionType.DEVOTIONAL_COMPLETED,
                                   occurred_on=D(2027, 2, day))
        self.today = D(2027, 2, 5)
        self.assertEqual(0, services.live_streak_for(teen).current_length)
        grant_monthly_grace()
        self.assertEqual(3, services.live_streak_for(teen).current_length)
        services.record_action(teen, ActionType.DEVOTIONAL_COMPLETED, occurred_on=self.today)
        self.assertEqual(5, services.live_streak_for(teen).current_length)
        self.assertEqual(1, services.grace_balance(teen))
