"""Restoring a streak that ended on a day no devotional went out."""
import datetime
from unittest import mock

from django.test import TestCase
from rest_framework.test import APITestCase

from progress import services
from progress.models import (
    ActionType, GraceDayLedger, GraceReason, StreakRestore, StreakRestoreDay,
)

from .base import make_user

D = datetime.date
EVE = D(2026, 12, 31)
NEW_YEAR = D(2027, 1, 1)


class Base:
    def setUp(self):
        self.user = make_user()
        # The migration records the real 31 December; start each test with it.
        StreakRestoreDay.objects.get_or_create(day=EVE)
        self.today = NEW_YEAR
        patcher = mock.patch('progress.services.user_today', lambda user: self.today)
        patcher.start()
        self.addCleanup(patcher.stop)

    def act(self, *days):
        for day in days:
            services.record_action(
                self.user, ActionType.DEVOTIONAL_COMPLETED, occurred_on=day)

    def run_up_to(self, last, length):
        self.act(*[last - datetime.timedelta(days=n) for n in reversed(range(length))])
        # Seven active days earn a Grace Day, which would save the run by itself.
        GraceDayLedger.objects.all().delete()

    def reset_by_new_years_eve(self, length):
        """They came back on the 1st, before the day had been listed."""
        StreakRestoreDay.objects.all().delete()
        self.run_up_to(D(2026, 12, 30), length)
        self.act(NEW_YEAR)
        StreakRestoreDay.objects.create(day=EVE)

    def live(self):
        return services.live_streak_for(self.user).current_length


class RestoreTests(Base, TestCase):
    def test_migration_offers_new_years_eve(self):
        from importlib import import_module
        module = import_module('progress.migrations.0007_restore_new_years_eve')
        self.assertEqual(EVE, module.DAY)

    def test_before_acting_again(self):
        self.run_up_to(D(2026, 12, 30), 12)
        # Not theirs to miss, so there is nothing to ask for.
        self.assertEqual(12, self.live())
        self.assertIsNone(services.restore_offer(self.user))
        self.act(NEW_YEAR)
        self.assertEqual(13, self.live())

    def test_after_a_new_run_began(self):
        self.reset_by_new_years_eve(12)
        self.assertEqual(1, self.live())
        self.assertEqual(13, services.restore_streak(self.user))
        state = services.streak_for(self.user)
        self.assertEqual((13, 13), (state.current_length, state.longest_length))
        self.assertEqual(D(2026, 12, 19), state.started_on)
        self.act(D(2027, 1, 2))
        self.assertEqual(14, services.streak_for(self.user).current_length)

    def test_second_tap_changes_nothing(self):
        self.reset_by_new_years_eve(5)
        services.restore_streak(self.user)
        self.assertIsNone(services.restore_offer(self.user))
        self.assertIsNone(services.restore_streak(self.user))
        self.assertEqual(6, self.live())
        self.assertEqual(1, StreakRestore.objects.count())

    def test_no_offer_when_nothing_was_lost(self):
        self.assertIsNone(services.restore_offer(self.user))     # never active
        self.run_up_to(EVE, 5)                                   # read the Bible instead
        self.assertIsNone(services.restore_offer(self.user))
        self.act(NEW_YEAR)
        self.assertIsNone(services.restore_offer(self.user))

    def test_it_costs_no_grace_day(self):
        self.run_up_to(D(2026, 12, 30), 5)
        services.grant_grace(self.user, 2, GraceReason.WEEKLY_EARNED)
        self.act(NEW_YEAR)
        self.assertEqual(6, self.live())
        self.assertEqual(2, services.grace_balance(self.user))
        self.assertIsNone(services.restore_offer(self.user))

    def test_no_offer_for_a_run_that_ended_earlier(self):
        self.run_up_to(D(2026, 12, 28), 5)
        self.assertIsNone(services.restore_offer(self.user))
        self.act(NEW_YEAR)
        self.assertIsNone(services.restore_offer(self.user))

    def test_another_missed_day_still_needs_grace(self):
        self.run_up_to(D(2026, 12, 29), 5)                       # missed the 30th too
        self.act(NEW_YEAR)
        self.assertIsNone(services.restore_offer(self.user))
        services.grant_grace(self.user, 1, GraceReason.WEEKLY_EARNED)
        self.assertEqual(7, services.restore_streak(self.user))  # 5 + graced 30th + 1st
        self.assertEqual(0, services.grace_balance(self.user))

    def test_grace_beside_a_restored_day_when_acting_later(self):
        self.run_up_to(D(2026, 12, 29), 5)
        services.grant_grace(self.user, 1, GraceReason.WEEKLY_EARNED)
        self.today = D(2027, 1, 1)
        # Away two days, but only the 30th was theirs to miss.
        self.act(NEW_YEAR)
        self.assertEqual(7, self.live())
        self.assertEqual(0, services.grace_balance(self.user))

    def test_two_restore_days_in_a_row(self):
        StreakRestoreDay.objects.all().delete()
        self.run_up_to(D(2026, 12, 30), 5)
        self.today = D(2027, 1, 2)
        self.act(self.today)
        for day in (EVE, NEW_YEAR):
            StreakRestoreDay.objects.create(day=day)
        self.assertEqual(6, services.restore_streak(self.user))
        self.assertEqual(2, StreakRestore.objects.count())

    def test_a_later_reset_keeps_a_run_that_crossed_a_listed_day(self):
        self.run_up_to(D(2026, 12, 30), 5)
        self.act(NEW_YEAR)
        self.today = D(2027, 1, 3)
        self.act(self.today)                                     # reset by the 2nd
        StreakRestoreDay.objects.create(day=D(2027, 1, 2))
        self.assertEqual(7, services.restore_streak(self.user))

    def test_old_run_length_includes_grace_and_pauses(self):
        self.act(D(2026, 12, 20), D(2026, 12, 21))
        services.pause_streak(self.user, D(2026, 12, 22), 2)
        self.act(D(2026, 12, 24))
        services.grant_grace(self.user, 1, GraceReason.WEEKLY_EARNED)
        self.act(*[D(2026, 12, d) for d in (26, 27, 28, 29, 30)])
        before = services.streak_for(self.user).current_length
        self.assertEqual(9, before)
        StreakRestoreDay.objects.all().delete()
        self.act(NEW_YEAR)
        StreakRestoreDay.objects.create(day=EVE)
        self.assertEqual(before + 1, services.restore_streak(self.user))

    def test_offer_closes(self):
        self.reset_by_new_years_eve(5)
        self.act(*[NEW_YEAR + datetime.timedelta(days=n) for n in range(1, 15)])
        self.today = D(2027, 1, 14)
        self.assertIsNotNone(services.restore_offer(self.user))
        self.today = D(2027, 1, 15)
        self.assertIsNone(services.restore_offer(self.user))

    def test_costs_one_query_when_no_day_is_open(self):
        self.today = D(2027, 3, 1)
        with self.assertNumQueries(1):
            services.restore_offer(self.user)


class RestoreApiTests(Base, APITestCase):
    url = '/api/v1/progress/restore/'

    def test_offer_then_restore(self):
        self.reset_by_new_years_eve(4)
        self.client.force_authenticate(self.user)
        self.assertEqual({'length': 5, 'days': [EVE]}, self.client.get(self.url).data)
        self.assertEqual({'restored': True, 'current_length': 5},
                         self.client.post(self.url).data)
        self.assertEqual({'length': None, 'days': []}, self.client.get(self.url).data)
        self.assertEqual({'restored': False, 'current_length': 5},
                         self.client.post(self.url).data)

    def test_needs_sign_in(self):
        self.assertIn(self.client.get(self.url).status_code, (401, 403))
        self.assertIn(self.client.post(self.url).status_code, (401, 403))
