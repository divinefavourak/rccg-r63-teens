from django.db import migrations, models


def put_everyone_in_a_tribe(apps, schema_editor):
    """
    The people already registered, a tribe each, at random and evenly per event
    (`events.tribes`): taken in a random order, so neither when they came nor
    where they are from decides it.
    """
    import random

    from events.tribes import emptiest

    EventRegistration = apps.get_model('events', 'EventRegistration')
    counts = {}
    people = list(EventRegistration.objects.filter(tribe=''))
    random.shuffle(people)
    for registration in people:
        event = counts.setdefault(registration.event_id, {})
        tribe = emptiest(event)
        if registration.status != 'cancelled':
            event[tribe] = event.get(tribe, 0) + 1
        EventRegistration.objects.filter(pk=registration.pk).update(tribe=tribe)


class Migration(migrations.Migration):

    dependencies = [
        ('events', '0016_event_theme'),
    ]

    operations = [
        migrations.AddField(
            model_name='eventregistration',
            name='tribe',
            field=models.CharField(blank=True, default='', max_length=32),
        ),
        migrations.RunPython(put_everyone_in_a_tribe, migrations.RunPython.noop),
    ]
