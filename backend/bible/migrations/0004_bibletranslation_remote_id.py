from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("bible", "0003_bibletranslation_max_consecutive_verses"),
    ]

    operations = [
        migrations.AddField(
            model_name="bibletranslation",
            name="remote_id",
            field=models.CharField(blank=True, max_length=40),
        ),
    ]
