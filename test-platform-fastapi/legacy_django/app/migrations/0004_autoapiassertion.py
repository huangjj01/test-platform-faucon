import json

from django.db import migrations, models


def _legacy_items(assertion, assertion_data):
    items = [{'type': 'status', 'expect': int(assertion or 200)}]
    if assertion_data:
        raw = str(assertion_data).strip()
        if raw:
            try:
                path, expect = raw.split(':', 1)
            except ValueError:
                items.append({'type': 'json', 'path': raw, 'expect': '*'})
            else:
                if ',' in expect:
                    expect = [part.strip() for part in expect.split(',') if part.strip()]
                items.append({'type': 'json', 'path': path, 'expect': expect})
    return items


def forwards(apps, schema_editor):
    Case = apps.get_model('app', 'AutoApiInfo')
    Row = apps.get_model('app', 'AutoApiAssertion')
    for case in Case.objects.all():
        items = None
        if case.assertions:
            try:
                parsed = json.loads(case.assertions)
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, dict):
                parsed = [parsed]
            if isinstance(parsed, list) and parsed:
                items = parsed
        if not items:
            items = _legacy_items(case.assertion, case.assertion_data)
        for seq, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            spec = {
                key: value
                for key, value in item.items()
                if key not in ('id', 'seq', 'type')
            }
            Row.objects.create(
                case_id=case.id,
                seq=seq,
                type=(item.get('type') or 'status'),
                spec=json.dumps(spec, ensure_ascii=False),
            )


def backwards(apps, schema_editor):
    Row = apps.get_model('app', 'AutoApiAssertion')
    Row.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0003_autoapiinfo_assertions'),
    ]

    operations = [
        migrations.CreateModel(
            name='AutoApiAssertion',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('seq', models.PositiveIntegerField()),
                ('type', models.CharField(max_length=16)),
                ('spec', models.TextField(blank=True, default='{}')),
                ('last_passed', models.BooleanField(blank=True, null=True)),
                ('last_actual', models.TextField(blank=True, default='')),
                ('last_message', models.CharField(blank=True, default='', max_length=500)),
                ('updated_time', models.DateTimeField(auto_now=True)),
                (
                    'case',
                    models.ForeignKey(
                        on_delete=models.CASCADE,
                        related_name='assertion_rows',
                        to='app.autoapiinfo',
                    ),
                ),
            ],
            options={
                'db_table': 'auto_api_assertion',
                'ordering': ['seq', 'id'],
                'unique_together': {('case', 'seq')},
            },
        ),
        migrations.RunPython(forwards, backwards),
    ]
