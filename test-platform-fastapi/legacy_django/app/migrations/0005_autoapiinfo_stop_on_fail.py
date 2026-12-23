from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0004_autoapiassertion'),
    ]

    operations = [
        migrations.AddField(
            model_name='autoapiinfo',
            name='stop_on_fail',
            field=models.BooleanField(default=False),
        ),
    ]
