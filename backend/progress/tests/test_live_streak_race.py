"""
`live_streak_for` racing a backdated action, on two real database connections.

A backdated action can spend Grace and move the run in one transaction. Read
without the writer's lock, the live streak could pair the balance from before
that action with the state from after it, and report a run as live when it is
ended both before and after the action. Here a writer holds an uncommitted
backdated action; the reader must wait for it, then see the action's result.
"""
import datetime
import threading
import time
from unittest import mock

from django.db import connection, transaction
from django.test import TransactionTestCase

from progress import services
from progress.models import ActionType, GraceReason

from .base import make_user

D = datetime.date
WAIT = 10  # seconds; a thread still waiting after this has deadlocked


class LiveStreakRaceTests(TransactionTestCase):
    def setUp(self):
        self.user = make_user()
        # A five-day run ending on the 5th, and two Grace Days.
        for day in range(1, 6):
            services.record_action(self.user, ActionType.DEVOTIONAL_COMPLETED, occurred_on=D(2026, 7, day))
        services.grant_grace(self.user, 2, GraceReason.WEEKLY_EARNED)

    def test_reader_waits_for_a_backdated_action_and_sees_its_result(self):
        # Today is the 10th. Before the action the run ended on the 5th (four
        # missed days); after a backdated action on the 7th (one Grace Day for
        # the 6th) it ends on the 7th with two missed days and one Grace Day
        # left. Either way it reads 0. The old balance (2) with the new state
        # would wrongly read it as live.
        written, go = threading.Event(), threading.Event()
        result = {}

        def writer():
            try:
                with transaction.atomic():
                    services.record_action(
                        self.user, ActionType.DEVOTIONAL_COMPLETED, occurred_on=D(2026, 7, 7))
                    written.set()
                    go.wait(WAIT)
            finally:
                connection.close()

        def reader():
            try:
                result['state'] = services.live_streak_for(self.user)
            finally:
                connection.close()

        with mock.patch.object(services, 'user_today', return_value=D(2026, 7, 10)):
            first = threading.Thread(target=writer)
            first.start()
            self.assertTrue(written.wait(WAIT))
            second = threading.Thread(target=reader)
            second.start()
            time.sleep(0.5)
            # Still running: the reader is waiting on the writer's lock.
            self.assertTrue(second.is_alive())
            go.set()
            first.join(WAIT)
            second.join(WAIT)
        self.assertFalse(first.is_alive() or second.is_alive(), 'deadlocked')

        state = result['state']
        self.assertEqual(D(2026, 7, 7), state.last_active_on)  # saw the action
        self.assertEqual(1, services.grace_balance(self.user))
        self.assertEqual(0, state.current_length)
