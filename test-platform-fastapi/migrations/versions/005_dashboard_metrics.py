"""Add dashboard history and Mock call rollup tables."""
from alembic import op
import sqlalchemy as sa

revision = '005'
down_revision = '004'


def upgrade():
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if 'benchmark_execution' not in tables:
        op.create_table(
            'benchmark_execution',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('benchmark_id', sa.String(length=64), nullable=True),
            sa.Column('run_id', sa.String(length=64), nullable=False, server_default=''),
            sa.Column('case_name', sa.String(length=64), nullable=False, server_default=''),
            sa.Column('bench_type', sa.String(length=64), nullable=False, server_default='http'),
            sa.Column('status', sa.String(length=32), nullable=False, server_default='running'),
            sa.Column('started_at', sa.DateTime(), nullable=False),
            sa.Column('finished_at', sa.DateTime(), nullable=True),
            sa.Column('duration_seconds', sa.Float(), nullable=True),
            sa.Column('requests', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('rps', sa.Float(), nullable=True),
            sa.Column('latency_avg_ms', sa.Float(), nullable=True),
            sa.Column('latency_p95_ms', sa.Float(), nullable=True),
            sa.Column('error_count', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('result_json', sa.Text(), nullable=False),
            sa.Column('created_by', sa.String(length=64), nullable=False, server_default=''),
            sa.Column('created_at', sa.DateTime(), nullable=False),
        )
    if 'mock_call_minute' not in tables:
        op.create_table(
            'mock_call_minute',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('bucket_start', sa.DateTime(), nullable=False),
            sa.Column('path', sa.String(length=256), nullable=False),
            sa.Column('method', sa.String(length=16), nullable=False, server_default='GET'),
            sa.Column('source', sa.String(length=32), nullable=False, server_default='manual'),
            sa.Column('status_code', sa.Integer(), nullable=False, server_default='200'),
            sa.Column('request_count', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('error_count', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('total_latency_ms', sa.Float(), nullable=False, server_default='0'),
            sa.Column('max_latency_ms', sa.Float(), nullable=False, server_default='0'),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                'bucket_start', 'path', 'method', 'source', 'status_code',
                name='mock_call_minute_bucket_path_source_status_uniq',
            ),
        )
    inspector = sa.inspect(op.get_bind())
    existing_indexes = set()
    for table in ('benchmark_execution', 'mock_call_minute'):
        if table in set(inspector.get_table_names()):
            existing_indexes.update(item['name'] for item in inspector.get_indexes(table))
    for name, table, columns in (
        ('benchmark_execution_started_idx', 'benchmark_execution', ['started_at']),
        ('benchmark_execution_type_status_idx', 'benchmark_execution', ['bench_type', 'status']),
        ('benchmark_execution_run_idx', 'benchmark_execution', ['run_id']),
        ('mock_call_minute_bucket_idx', 'mock_call_minute', ['bucket_start']),
        ('mock_call_minute_path_idx', 'mock_call_minute', ['path']),
    ):
        if name not in existing_indexes:
            op.create_index(name, table, columns)


def downgrade():
    op.drop_index('mock_call_minute_path_idx', table_name='mock_call_minute')
    op.drop_index('mock_call_minute_bucket_idx', table_name='mock_call_minute')
    op.drop_table('mock_call_minute')
    op.drop_index('benchmark_execution_type_status_idx', table_name='benchmark_execution')
    op.drop_index('benchmark_execution_started_idx', table_name='benchmark_execution')
    op.drop_index('benchmark_execution_run_idx', table_name='benchmark_execution')
    op.drop_table('benchmark_execution')
