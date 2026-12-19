"""
`live_length`: the streak as it stands today. The stored state only moves when
an action arrives, so a run that ended must read 0 from the day it can no
longer be continued, not keep its old length until the teen comes back.
"""
import datetime
from unittest import mock


from django.test import TestCase

from progress import services
from progress.models import ActionType, GraceReason

from .base import make_user

D = datetime.date


class LiveLengthTests(TestCase):
    def setUp(self):
        self.user = make_user()
        # A five-day run ending on the 5th.
        for day in range(1, 6):
            services.record_action(self.user, ActionType.DEVOTIONAL_COMPLETED, occurred_on=D(2026, 7, day))
        self.state = services.streak_for(self.user)

    def live(self, day):
        return services.live_length(self.user, self.state, today=D(2026, 7, day))

    def test_no_streak_yet_is_zero(self):
        other = make_user(username='other')
        self.assertEqual(0, services.live_length(other, services.streak_for(other), today=D(2026, 7, 5)))

    def test_active_today_or_yesterday_keeps_the_run(self):
        self.assertEqual(5, self.live(5))
        self.assertEqual(5, self.live(6))

    def test_a_missed_day_without_grace_ends_it(self):
        self.assertEqual(0, self.live(7))

    def test_grace_that_could_bridge_the_gap_keeps_it(self):
        services.grant_grace(self.user, 2, GraceReason.WEEKLY_EARNED)
        self.assertEqual(5, self.live(7))   # one missed day
        self.assertEqual(5, self.live(8))   # two missed days
        self.assertEqual(0, self.live(9))   # three: grace never bridges that

    def test_not_enough_grace_ends_it(self):
        services.grant_grace(self.user, 1, GraceReason.WEEKLY_EARNED)
        self.assertEqual(5, self.live(7))
        self.assertEqual(0, self.live(8))

    def test_a_pause_keeps_it(self):
        services.pause_streak(self.user, D(2026, 7, 6), 5)
        self.assertEqual(5, self.live(10))

    def test_live_streak_for_never_changes_the_stored_state(self):
        services.live_streak_for(self.user)
        self.state.refresh_from_db()
        self.assertEqual(5, self.state.current_length)

    def test_live_streak_for_reads_under_the_progress_lock(self):
        # The state and the Grace balance must come from the same moment as
        # the writer's, so the lock is taken before either is read.
        order = []
        real_lock, real_balance = services.lock_progress, services.grace_balance
        with mock.patch.object(services, 'lock_progress', side_effect=lambda u: (order.append('lock'), real_lock(u))), \
             mock.patch.object(services, 'grace_balance', side_effect=lambda u: (order.append('balance'), real_balance(u))[1]):
            services.live_streak_for(self.user)
        self.assertEqual(['lock', 'balance'], order)
