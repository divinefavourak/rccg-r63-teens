"""
Celery configuration for the RCCG R63 Teens backend.

This module configures Celery for async task processing and periodic tasks.
"""
import os
from celery import Celery
from celery.schedules import crontab

# Set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')

app = Celery('backend')

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django apps.
app.autodiscover_tasks()


# Celery Beat schedule for periodic tasks
app.conf.beat_schedule = {
    'scrape-daily-devotional': {
        'task': 'content.tasks.daily_devotional_scrape',
        'schedule': crontab(hour=0, minute=10),  # Run at 00:10 daily
        'options': {'queue': 'default'},
    },

    # A second try at 05:00, before teens wake. The source does not always have
    # the day's devotional up by 00:10 (18 November 2026 had none at 00:10).
    # The task skips a day that already has one, so on most days this does
    # nothing; it never replaces a devotional published by hand or at 00:10.
    'scrape-daily-devotional-retry': {
        'task': 'content.tasks.daily_devotional_scrape',
        'schedule': crontab(hour=5, minute=0),
        'options': {'queue': 'default'},
    },

    # The habit reminder ladder (docs/12-gamification.md). A periodic sweep, not
    # four scheduled per-user jobs: each rung is evaluated against completion state
    # at the moment it would fire, so completing the devotional cancels every
    # remaining rung by construction — there is nothing queued to revoke and no
    # race to lose. See notifications/ladder.py.
    #
    # This interval MUST match notifications.ladder.TICK_MINUTES: a beat slower
    # than the window silently drops rungs that fell into the gap.
    'habit-reminder-ladder': {
        'task': 'notifications.tasks.dispatch_habit_ladder',
        'schedule': crontab(minute='*/5'),
        'options': {'queue': 'default'},
    },

    # Step-down accounting. 22:00 Lagos — after the default quiet-hours start
    # (21:30), so no further rung can fire and the day's outcome is final.
    'close-out-reminder-day': {
        'task': 'notifications.tasks.close_out_reminder_day',
        'schedule': crontab(hour=22, minute=0),
        'options': {'queue': 'default'},
    },

    # Day-before reminders for confirmed attendees. Daily; the task's window
    # matches the interval and every reminder is deduped per registration.
    'event-reminders': {
        'task': 'events.tasks.send_event_reminders',
        'schedule': crontab(hour=9, minute=0),
        'options': {'queue': 'default'},
    },

    # "Pending unpaid registrations expire after 24h, releasing capacity"
    # (docs/07 §9). Often enough that a released place is back on offer within
    # minutes; the task does nothing while Squad is not set up.
    'expire-unpaid-registrations': {
        'task': 'payments.tasks.expire_unpaid_registrations',
        'schedule': crontab(minute='*/15'),
        'options': {'queue': 'default'},
    },

    # "no-devotional-scheduled-within-48h pages the admin" (docs/07 §5). Morning,
    # so the console team gets it at the start of a working day with time to fix it.
    'alert-devotional-gaps': {
        'task': 'content.tasks.alert_devotional_gaps',
        'schedule': crontab(hour=8, minute=0),
        'options': {'queue': 'default'},
    },

    # A day that ended with no devotional breaks no streaks. Just after midnight,
    # then hourly until morning in case the worker was down; it lists a day once.
    'excuse-day-without-devotional': {
        'task': 'content.tasks.excuse_day_without_devotional',
        'schedule': crontab(hour='0-6', minute=2),
        'options': {'queue': 'default'},
    },

    # Two Grace Days each on the 1st (docs/12-gamification.md). Hourly, so a new
    # account has them long before it could miss a day; it never grants a month
    # twice.
    'monthly-grace-days': {
        'task': 'progress.tasks.grant_monthly_grace',
        'schedule': crontab(minute=5),
        'options': {'queue': 'default'},
    },

    # Happy New Year, 1 January 2027 only (the task checks the year). Every few
    # minutes because each call greets as many as it can and the next carries
    # on; nobody is greeted twice. See notifications/new_year.py.
    'new-year-greetings': {
        'task': 'notifications.tasks.send_new_year_greetings',
        'schedule': crontab(hour='8-11', minute='*/5', day_of_month=1, month_of_year=1),
        'options': {'queue': 'default'},
    },
}

app.conf.timezone = 'Africa/Lagos'


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    """Debug task for testing Celery."""
    print(f'Request: {self.request!r}')
