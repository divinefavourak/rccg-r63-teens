"""A day with no devotional is excused by itself, with nobody listing it."""
from datetime import timedelta

from django.test import TestCase

from backend.celery import app
from common.dates import app_today, day_bounds
from content.models import Devotional
from content.tasks import excuse_day_without_devotional
from identity.tests.base import make_user
from progress import services as progress
from progress.models import ActionType, StreakRestoreDay


class ExcusedDayTests(TestCase):
    def setUp(self):
        StreakRestoreDay.objects.all().delete()
        self.yesterday = app_today() - timedelta(days=1)
        self.midnight = day_bounds(self.yesterday)[1]

    def devotional(self, **kwargs):
        return Devotional.objects.create(
            date=self.yesterday, title='Yesterday', content='Body.', **kwargs)

    def excused(self):
        excuse_day_without_devotional()
        return StreakRestoreDay.objects.filter(day=self.yesterday).exists()

    def test_it_is_scheduled(self):
        self.assertIn('content.tasks.excuse_day_without_devotional',
                      {entry['task'] for entry in app.conf.beat_schedule.values()})

    def test_nothing_published(self):
        self.assertTrue(self.excused())
        self.assertFalse(excuse_day_without_devotional())        # once only
        self.assertEqual(1, StreakRestoreDay.objects.count())

    def test_a_draft_nobody_could_read(self):
        self.devotional(status=Devotional.Status.DRAFT)
        self.assertTrue(self.excused())

    def test_published_in_time_even_at_the_last_minute(self):
        self.devotional(status=Devotional.Status.PUBLISHED,
                        published_at=self.midnight - timedelta(minutes=1))
        self.assertFalse(self.excused())

    def test_backfilled_after_the_day_was_over(self):
        self.devotional(status=Devotional.Status.PUBLISHED,
                        published_at=self.midnight + timedelta(minutes=10))
        self.assertTrue(self.excused())

    def test_a_day_staff_listed_keeps_their_note(self):
        StreakRestoreDay.objects.create(day=self.yesterday, note='Theirs')
        excuse_day_without_devotional()
        self.assertEqual('Theirs', StreakRestoreDay.objects.get().note)

    def test_the_streak_carries_on_and_spends_no_grace(self):
        teen = make_user('teen')
        for ago in (4, 3, 2):
            progress.record_action(teen, ActionType.DEVOTIONAL_COMPLETED,
                                   occurred_on=app_today() - timedelta(days=ago))
        progress.grant_monthly_allocation(teen)
        excuse_day_without_devotional()
        progress.record_action(teen, ActionType.DEVOTIONAL_COMPLETED, occurred_on=app_today())
        self.assertEqual(4, progress.live_streak_for(teen).current_length)
        self.assertEqual(2, progress.grace_balance(teen))
