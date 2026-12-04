"""
NLT, NKJV and The Message, read through API.Bible (bible/apibible.py).

YouVersion does not offer these to outside apps; API.Bible licenses them on the
free Starter plan (three copyrighted Bibles, non-commercial). Online only, with
the copyright line API.Bible gives for each, as the YouVersion translations in
0005 and 0006. Offered only while the server has `API_BIBLE_KEY`.

Also adds `remote_provider`: blank means YouVersion, so the rows 0005 and 0006
made keep working unchanged.
"""
from django.db import migrations, models

LICENSED = [
    # code, API.Bible id, name, full name, sort order, copyright
    ('NKJV', '63097d2a0a2f7db3-01', 'New King James Version', 'New King James Version', 99,
     'New King James Version®, Copyright © 1982, Thomas Nelson. All rights reserved.'),
    ('NLT', 'd6e14a625393b4da-01', 'New Living Translation', 'New Living Translation', 104,
     'Holy Bible, New Living Translation, copyright © 1996, 2004, 2015 by Tyndale House '
     'Foundation. Used by permission of Tyndale House Publishers, Carol Stream, Illinois '
     '60188. All rights reserved.'),
    ('MSG', '6f11a7de016f942e-01', 'The Message', 'The Message: The Bible in Contemporary Language',
     105,
     'THE MESSAGE: The Bible in Contemporary Language copyright © 1993, 2002, 2018 by '
     'Eugene H. Peterson. All rights reserved. Used by permission of NavPress. Represented '
     'by Tyndale House Publishers.'),
]


def add(apps, schema_editor):
    BibleTranslation = apps.get_model('bible', 'BibleTranslation')
    for code, remote_id, name, full_name, order, notice in LICENSED:
        taken = BibleTranslation.objects.filter(code__iexact=code).exclude(
            source_type='remote', remote_provider='api_bible').exists()
        if taken:
            # A translation someone imported or made under this code is theirs:
            # it is left as it is (and so is never deleted on the way back).
            continue
        BibleTranslation.objects.update_or_create(
            code=code,
            defaults=dict(
                name=name,
                full_name=full_name,
                language_code='en',
                language_name='English',
                source_type='remote',
                remote_provider='api_bible',
                remote_id=remote_id,
                is_public_domain=False,
                copyright_notice=notice,
                license_source='API.Bible',
                attribution_required=True,
                is_offline_capable=False,
                is_default=False,
                is_active=True,
                sort_order=order,
            ),
        )


def remove(apps, schema_editor):
    BibleTranslation = apps.get_model('bible', 'BibleTranslation')
    BibleTranslation.objects.filter(
        code__in=[row[0] for row in LICENSED], remote_provider='api_bible').delete()


class Migration(migrations.Migration):

    dependencies = [
        ("bible", "0006_youversion_nirv"),
    ]

    operations = [
        migrations.AddField(
            model_name='bibletranslation',
            name='remote_provider',
            field=models.CharField(
                blank=True,
                choices=[('youversion', 'YouVersion Platform'), ('api_bible', 'API.Bible')],
                max_length=20,
            ),
        ),
        migrations.RunPython(add, remove),
    ]
