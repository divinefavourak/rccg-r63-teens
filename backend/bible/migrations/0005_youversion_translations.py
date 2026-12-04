"""
The licensed translations read through the YouVersion Platform (bible/youversion.py).

Online only (`is_offline_capable=False`): the terms for keeping licensed text on
a device are not settled. Each copyright line is the one YouVersion's API gives
for the version, and is shown wherever its text is (docs/08 §11, rule 2).
They are offered only while the server has `YVP_APP_KEY`.
"""
from django.db import migrations

LICENSED = [
    # code, YouVersion id, name, full name, copyright
    ('NIV', '111', 'New International Version', 'New International Version (2011)',
     'The Holy Bible, New International Version® NIV® Copyright © 1973, 1978, 1984, 2011 by '
     'Biblica, Inc.® Used by Permission of Biblica, Inc.® All rights reserved worldwide.'),
    ('AMP', '1588', 'Amplified Bible', 'Amplified Bible (2015)',
     'Amplified® Bible Copyright © 2015 by The Lockman Foundation, La Habra, CA 90631 '
     'All rights reserved. http://www.lockman.org'),
    ('NASB', '2692', 'New American Standard Bible', 'New American Standard Bible (2020)',
     'NEW AMERICAN STANDARD BIBLE® NASB® Copyright © 1960, 1971, 1977, 1995, 2020 by '
     'The Lockman Foundation A Corporation Not for Profit La Habra, CA All Rights Reserved '
     'www.lockman.org'),
    ('TPT', '1849', 'The Passion Translation', 'The Passion Translation',
     'The Passion Translation® is a registered trademark of Passion & Fire Ministries, Inc. '
     'Copyright © 2020 Passion & Fire Ministries, Inc.'),
]


def add(apps, schema_editor):
    BibleTranslation = apps.get_model('bible', 'BibleTranslation')
    for order, (code, remote_id, name, full_name, notice) in enumerate(LICENSED):
        BibleTranslation.objects.update_or_create(
            code=code,
            defaults=dict(
                name=name,
                full_name=full_name,
                language_code='en',
                language_name='English',
                source_type='remote',
                remote_id=remote_id,
                is_public_domain=False,
                copyright_notice=notice,
                license_source='YouVersion Platform',
                attribution_required=True,
                is_offline_capable=False,
                is_default=False,
                is_active=True,
                sort_order=100 + order,
            ),
        )


def remove(apps, schema_editor):
    BibleTranslation = apps.get_model('bible', 'BibleTranslation')
    BibleTranslation.objects.filter(
        code__in=[row[0] for row in LICENSED], source_type='remote').delete()


class Migration(migrations.Migration):

    dependencies = [
        ("bible", "0004_bibletranslation_remote_id"),
    ]

    operations = [
        migrations.RunPython(add, remove),
    ]
