"""
Celery tasks for notifications.

Both tasks are thin: they exist to be scheduled, and delegate immediately to
`notifications.ladder` so the logic is testable without a broker.
"""
import logging

from celery import shared_task

from . import ladder

logger = logging.getLogger(__name__)


@shared_task(name='notifications.tasks.dispatch_habit_ladder', ignore_result=True)
def dispatch_habit_ladder():
    """
    One tick of the habit ladder. Scheduled every `ladder.TICK_MINUTES` minutes.

    Safe to run twice: every rung carries a per-(user, day, rung) dedupe key, so a
    duplicated beat or a retried worker cannot buzz a teen twice.
    """
    sent = ladder.dispatch()
    logger.info('Habit ladder tick: %s reminder(s) sent.', sent)
    return sent


@shared_task(name='notifications.tasks.close_out_reminder_day', ignore_result=True)
def close_out_reminder_day(on=None):
    """
    End-of-day step-down accounting. Runs once, after quiet hours begin, when no
    further rung can fire.

    `on` is the day to close, as an ISO date. Beat leaves it out and gets
    today. A caller running this late (`common.scheduler`, catching up after
    midnight) names the day it was scheduled for, or it would close the new
    day and never count the one that just ended.
    """
    from datetime import date

    from django.core.cache import cache

    from common.dates import app_today

    # Closing a day adds one to each teen's run of ignored days, so doing it
    # twice (a duplicated beat, a retried worker) steps a teen down early.
    # `add` only succeeds for the first caller of the day.
    day = date.fromisoformat(on) if on else app_today()
    key = f'notifications:closed_out:{day.isoformat()}'
    if not cache.add(key, 1, 36 * 60 * 60):
        logger.info('Reminder day %s was already closed; nothing done.', day)
        return None

    try:
        result = ladder.close_out_day(on=day)
    except Exception:
        # Not closed after all: let a retry in. Teens counted before the
        # failure are counted again by that retry, which is the smaller harm
        # next to the rest never being counted.
        cache.delete(key)
        raise
    logger.info('Reminder day closed: %s', result)
    return result


@shared_task(name='notifications.tasks.send_new_year_greetings', ignore_result=True)
def send_new_year_greetings():
    """Happy New Year, once each, on 1 January 2027 (`notifications.new_year`)."""
    from . import new_year

    sent = new_year.send_greetings()
    logger.info('New Year greetings: %s sent.', sent)
    return sent
