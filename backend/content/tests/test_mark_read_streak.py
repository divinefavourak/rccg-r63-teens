"""
mark_read returns the streak from before the read as well as after it, so a
client celebrates what this read achieved: a second devotional on a day
already counted unlocks nothing again, whatever the client knew beforehand.
"""
import datetime

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from common.dates import app_today
from content.models import Devotional
from profiles.models import TeenProfile

LOCAL_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@override_settings(CACHES=LOCAL_CACHE)
class MarkReadStreakBeforeTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='reader', email='reader@example.com', password='x-pass-12345'
        )
        self.profile = TeenProfile.objects.create(user=self.user, gender='female')
        self.client.force_authenticate(self.user)
        self.first, self.second = (
            Devotional.objects.create(
                date=datetime.date(2026, 7, d),
                title=f'Day {d}',
                content='Message body.',
                status=Devotional.Status.PUBLISHED,
            )
            for d in (9, 10)
        )

    def yesterday_at(self, days):
        # The profile the request reads is this same instance (cached on the user).
        self.profile.streak_days = days
        self.profile.last_devotional_date = app_today() - datetime.timedelta(days=1)
        self.profile.save()

    def mark(self, devotional):
        response = self.client.post(f'/api/v1/content/devotionals/{devotional.id}/mark_read/')
        self.assertEqual(200, response.status_code)
        return response.json()

    def test_a_read_that_extends_the_run_reports_the_step(self):
        self.yesterday_at(9)
        body = self.mark(self.first)
        self.assertEqual(9, body['streak_before'])
        self.assertEqual(10, body['streak_days'])

    def test_a_second_devotional_the_same_day_changes_nothing(self):
        self.yesterday_at(9)
        self.mark(self.first)
        body = self.mark(self.second)
        self.assertEqual(10, body['streak_before'])
        self.assertEqual(10, body['streak_days'])

    def test_reading_the_same_devotional_again_changes_nothing(self):
        self.mark(self.first)
        body = self.mark(self.first)
        self.assertTrue(body['already_read'])
        self.assertEqual(body['streak_days'], body['streak_before'])
