"""
mark_read and my_reads report the Progress streak, the one the app shows, and
mark_read also returns it from just before the read, so a client celebrates
what this read achieved: a second devotional on a day already counted unlocks
nothing again, whatever the client knew beforehand.
"""
import datetime

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from common.dates import user_today
from content.models import Devotional
from profiles.models import TeenProfile
from progress import services as progress
from progress.models import ActionType, GraceReason, StreakRestoreDay

LOCAL_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@override_settings(CACHES=LOCAL_CACHE)
class MarkReadStreakTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='reader', email='reader@example.com', password='x-pass-12345'
        )
        TeenProfile.objects.create(user=self.user, gender='female')
        self.client.force_authenticate(self.user)
        self.today = user_today(self.user)
        # A migration lists 31 December 2026, which these days, counted back from
        # today, can land on.
        StreakRestoreDay.objects.all().delete()
        self.first, self.second = (
            Devotional.objects.create(
                date=datetime.date(2026, 7, d),
                title=f'Day {d}',
                content='Message body.',
                status=Devotional.Status.PUBLISHED,
            )
            for d in (9, 10)
        )

    def run_ending(self, days_ago, length):
        """A Progress run of `length` days whose last day was `days_ago` days ago."""
        last = self.today - datetime.timedelta(days=days_ago)
        for n in range(length):
            progress.record_action(
                self.user, ActionType.CHAPTER_READ,
                occurred_on=last - datetime.timedelta(days=length - 1 - n),
            )

    def mark(self, devotional):
        response = self.client.post(f'/api/v1/content/devotionals/{devotional.id}/mark_read/')
        self.assertEqual(200, response.status_code)
        return response.json()

    def test_a_read_that_extends_the_run_reports_the_step(self):
        self.run_ending(days_ago=1, length=9)
        body = self.mark(self.first)
        self.assertEqual(9, body['streak_before'])
        self.assertEqual(10, body['streak_days'])

    def test_grace_carries_the_run_as_the_app_does(self):
        # Nine days, then one missed day: Grace bridges it, 9 -> 11.
        progress.grant_grace(self.user, 2, GraceReason.WEEKLY_EARNED)
        self.run_ending(days_ago=2, length=9)
        body = self.mark(self.first)
        self.assertEqual(9, body['streak_before'])
        self.assertEqual(11, body['streak_days'])

    def test_a_second_devotional_the_same_day_changes_nothing(self):
        self.run_ending(days_ago=1, length=9)
        self.mark(self.first)
        body = self.mark(self.second)
        self.assertEqual(10, body['streak_before'])
        self.assertEqual(10, body['streak_days'])

    def test_reading_the_same_devotional_again_changes_nothing(self):
        self.mark(self.first)
        body = self.mark(self.first)
        self.assertTrue(body['already_read'])
        self.assertEqual(body['streak_days'], body['streak_before'])

    def test_a_run_that_ended_reads_zero_before_and_one_after(self):
        self.run_ending(days_ago=5, length=9)
        body = self.mark(self.first)
        self.assertEqual(0, body['streak_before'])
        self.assertEqual(1, body['streak_days'])

    def test_my_reads_reports_the_same_streak(self):
        self.run_ending(days_ago=1, length=9)
        body = self.client.get('/api/v1/content/devotionals/my_reads/').json()
        self.assertEqual(9, body['streak_days'])
        self.assertEqual(9, body['longest_streak'])

    def test_my_reads_shows_an_ended_run_as_zero(self):
        self.run_ending(days_ago=5, length=9)
        body = self.client.get('/api/v1/content/devotionals/my_reads/').json()
        self.assertEqual(0, body['streak_days'])
        self.assertEqual(9, body['longest_streak'])
