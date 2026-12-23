from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0002_rename_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='autoapiinfo',
            name='assertions',
            field=models.TextField(blank=True, default=''),
        ),
    ]
