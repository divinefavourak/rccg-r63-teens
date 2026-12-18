"""
Tribes (December 2026): an event's tribes, each with a colour, made by the
registration department (`events.tribes`), and the tribe each registration is
in. Nobody is put in a tribe here: the department gives those already
registered theirs from the desk, and they are told then.
"""

import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0016_event_theme"),
    ]

    operations = [
        migrations.AddField(
            model_name="eventregistration",
            name="tribe_given_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="Tribe",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("name", models.CharField(max_length=40)),
                ("colour", models.CharField(max_length=7)),
                (
                    "event",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tribes",
                        to="events.event",
                    ),
                ),
            ],
            options={
                "ordering": ["created_at"],
            },
        ),
        migrations.AddField(
            model_name="eventregistration",
            name="tribe",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="members",
                to="events.tribe",
            ),
        ),
        migrations.AddConstraint(
            model_name="tribe",
            constraint=models.UniqueConstraint(
                fields=("event", "name"), name="one_tribe_name_per_event"
            ),
        ),
    ]
