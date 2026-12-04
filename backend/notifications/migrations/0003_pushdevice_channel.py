from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('notifications', '0002_pushdevice'),
    ]

    operations = [
        migrations.AddField(
            model_name='pushdevice',
            name='channel',
            field=models.CharField(blank=True, max_length=40),
        ),
    ]
