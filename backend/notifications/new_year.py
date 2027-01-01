"""
One message to everybody: Happy New Year, on the morning of 1 January 2027.

An announcement like any other, sent through `services.send`, so a muted type,
quiet hours and the one-announcement-a-day cap all still apply. Beat calls it
every few minutes that morning and each call carries on from the last: pushes
go out one at a time, and a single long run would hold the only worker past a
tick of the habit ladder, which would then lose its reminders.
"""
import time
from datetime import date

from django.contrib.auth import get_user_model

from common.dates import app_today

from .models import Notification, NotificationType
from .services import send

DAY = date(2027, 1, 1)
KEY = 'announcement:new-year-2027'
# Well inside the five minutes between calls.
RUN_SECONDS = 120


def send_greetings():
    """Greet whoever has not been greeted yet. Returns how many were, this call."""
    if app_today() != DAY:
        return 0

    greeted = Notification.objects.filter(dedupe_key=KEY).values('user_id')
    waiting = get_user_model().objects.filter(is_active=True).exclude(pk__in=greeted)
    stop_at = time.monotonic() + RUN_SECONDS
    sent = 0
    for user in waiting.order_by('pk').iterator():
        if time.monotonic() > stop_at:
            break
        name = (user.first_name or '').strip()
        if send(
            user,
            NotificationType.ANNOUNCEMENT,
            f'Happy New Year, {name}! 🎉' if name else 'Happy New Year! 🎉',
            'Welcome to 2027. What do you want to work towards this year?',
            # Today, where the New Year banner is. Every version of the app knows it.
            deep_link='/',
            dedupe_key=KEY,
        ):
            sent += 1
    return sent
