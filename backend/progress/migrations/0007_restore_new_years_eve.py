"""
No teens' devotional was published for 31 December 2026 (the source had none),
so streaks ended through no fault of the teen. Offer them back.
"""
import datetime

from django.db import migrations

DAY = datetime.date(2026, 12, 31)


def add(apps, schema_editor):
    apps.get_model('progress', 'StreakRestoreDay').objects.get_or_create(
        day=DAY, defaults={'note': 'No devotional was published'},
    )


class Migration(migrations.Migration):

    dependencies = [('progress', '0006_streak_restore')]

    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
