"""
The NIrV (New International Reader's Version), read through YouVersion like the
licensed translations in 0005: the NIV in simpler words, for younger readers.

Listed beside the NIV (same `sort_order`; the codes sort NIV then NIrV).
Online only and with its copyright line shown, as the others.
"""
from django.db import migrations

CODE = 'NIrV'


def add(apps, schema_editor):
    BibleTranslation = apps.get_model('bible', 'BibleTranslation')
    BibleTranslation.objects.update_or_create(
        code=CODE,
        defaults=dict(
            name="New International Reader's Version",
            full_name="New International Reader's Version (2014)",
            language_code='en',
            language_name='English',
            source_type='remote',
            remote_id='110',
            is_public_domain=False,
            # As YouVersion's API gives it for version 110.
            copyright_notice=(
                'Holy Bible, New International Reader’s Version®, NIrV® Copyright © 1995, '
                '1996, 1998, 2014 by Biblica, Inc.® Used by permission. All rights reserved '
                'worldwide.'
            ),
            license_source='YouVersion Platform',
            attribution_required=True,
            is_offline_capable=False,
            is_default=False,
            is_active=True,
            sort_order=100,
        ),
    )


def remove(apps, schema_editor):
    BibleTranslation = apps.get_model('bible', 'BibleTranslation')
    BibleTranslation.objects.filter(code=CODE, source_type='remote').delete()


class Migration(migrations.Migration):

    dependencies = [
        ("bible", "0005_youversion_translations"),
    ]

    operations = [
        migrations.RunPython(add, remove),
    ]
