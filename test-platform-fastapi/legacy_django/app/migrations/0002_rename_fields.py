from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0001_initial_core'),
    ]

    operations = [
        migrations.RenameField(
            model_name='autoapiinfo',
            old_name='assertionData',
            new_name='assertion_data',
        ),
        migrations.RenameField(
            model_name='autoapiinfo',
            old_name='apiRespones',
            new_name='last_response',
        ),
        migrations.RenameField(
            model_name='benchmarktesting',
            old_name='retard',
            new_name='qps',
        ),
    ]
