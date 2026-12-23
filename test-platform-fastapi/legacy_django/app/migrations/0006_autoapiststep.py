from django.db import migrations, models
import django.db.models.deletion


def forwards(apps, schema_editor):
    Case = apps.get_model('app', 'AutoApiInfo')
    Step = apps.get_model('app', 'AutoApiStep')
    Row = apps.get_model('app', 'AutoApiAssertion')
    for case in Case.objects.all():
        step = Step.objects.create(
            case_id=case.id,
            seq=1,
            name='',
            host=case.host or '',
            uri=case.uri or '',
            method=case.method or 'GET',
            headers=case.headers or '',
            query=case.query or '',
            body=case.body or '',
            extracts='[]',
        )
        Row.objects.filter(case_id=case.id).update(step_id=step.id)


def backwards(apps, schema_editor):
    Step = apps.get_model('app', 'AutoApiStep')
    Row = apps.get_model('app', 'AutoApiAssertion')
    Row.objects.all().update(step_id=None)
    Step.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0005_autoapiinfo_stop_on_fail'),
    ]

    operations = [
        migrations.CreateModel(
            name='AutoApiStep',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('seq', models.PositiveIntegerField()),
                ('name', models.CharField(blank=True, default='', max_length=100)),
                ('host', models.CharField(max_length=256)),
                ('uri', models.CharField(max_length=256)),
                ('method', models.CharField(default='GET', max_length=16)),
                ('headers', models.TextField(blank=True, default='')),
                ('query', models.TextField(blank=True, default='')),
                ('body', models.TextField(blank=True, default='')),
                ('extracts', models.TextField(blank=True, default='[]')),
                ('updated_time', models.DateTimeField(auto_now=True)),
                (
                    'case',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='steps',
                        to='app.autoapiinfo',
                    ),
                ),
            ],
            options={
                'db_table': 'auto_api_step',
                'ordering': ['seq', 'id'],
                'unique_together': {('case', 'seq')},
            },
        ),
        migrations.AddField(
            model_name='autoapiassertion',
            name='step',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='assertion_rows',
                to='app.autoapistep',
            ),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.AlterUniqueTogether(
            name='autoapiassertion',
            unique_together={('step', 'seq')},
        ),
        migrations.AlterField(
            model_name='autoapiassertion',
            name='step',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='assertion_rows',
                to='app.autoapistep',
            ),
        ),
    ]
