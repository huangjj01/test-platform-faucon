from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings


def forwards(apps, schema_editor):
    Team = apps.get_model('app', 'Team')
    Case = apps.get_model('app', 'AutoApiInfo')
    default_team = Team.objects.create(code='default', name='默认团队')
    Case.objects.filter(team__isnull=True).update(team_id=default_team.id)


def backwards(apps, schema_editor):
    Case = apps.get_model('app', 'AutoApiInfo')
    Case.objects.all().update(team_id=None)
    Team = apps.get_model('app', 'Team')
    Team.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('app', '0006_autoapiststep'),
    ]

    operations = [
        migrations.CreateModel(
            name='Team',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('code', models.CharField(max_length=64, unique=True)),
                ('name', models.CharField(max_length=100)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                (
                    'owner',
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='owned_teams',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                'db_table': 'team',
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='UserProfile',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('role', models.CharField(choices=[('developer', 'developer'), ('tester', 'tester')], max_length=16)),
                ('is_team_owner', models.BooleanField(default=False)),
                ('updated_time', models.DateTimeField(auto_now=True)),
                (
                    'team',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name='members',
                        to='app.team',
                    ),
                ),
                (
                    'user',
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='profile',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                'db_table': 'user_profile',
            },
        ),
        migrations.AddField(
            model_name='autoapiinfo',
            name='team',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='cases',
                to='app.team',
            ),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name='autoapiinfo',
            name='team',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='cases',
                to='app.team',
            ),
        ),
        migrations.AlterField(
            model_name='autoapiinfo',
            name='name',
            field=models.CharField(max_length=100),
        ),
        migrations.AlterUniqueTogether(
            name='autoapiinfo',
            unique_together={('team', 'name')},
        ),
        migrations.CreateModel(
            name='AutoApiExecuteRequest',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('request_type', models.CharField(choices=[('single', 'single'), ('group', 'group')], max_length=16)),
                ('case_name', models.CharField(blank=True, default='', max_length=100)),
                ('group', models.CharField(blank=True, default='', max_length=100)),
                ('stop_on_fail', models.BooleanField(blank=True, null=True)),
                ('remark', models.CharField(blank=True, default='', max_length=500)),
                (
                    'status',
                    models.CharField(
                        choices=[
                            ('pending', 'pending'),
                            ('approved', 'approved'),
                            ('rejected', 'rejected'),
                            ('cancelled', 'cancelled'),
                        ],
                        default='pending',
                        max_length=16,
                    ),
                ),
                ('review_message', models.CharField(blank=True, default='', max_length=500)),
                ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                (
                    'applicant',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='auto_api_execute_requests',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'reviewer',
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='reviewed_execute_requests',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'run',
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='execute_requests',
                        to='app.autoapirun',
                    ),
                ),
                (
                    'team',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='execute_requests',
                        to='app.team',
                    ),
                ),
            ],
            options={
                'db_table': 'auto_api_execute_request',
                'ordering': ['-created_at'],
            },
        ),
    ]
