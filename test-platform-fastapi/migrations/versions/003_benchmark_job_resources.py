"""Add explicit Kubernetes Job resources to benchmark cases."""
from alembic import op
import sqlalchemy as sa

revision = '003'
down_revision = '002'


def upgrade():
    op.add_column(
        'benchmark_testing',
        sa.Column('job_cpu_request', sa.String(length=32), nullable=False, server_default='100m'),
    )
    op.add_column(
        'benchmark_testing',
        sa.Column('job_cpu_limit', sa.String(length=32), nullable=False, server_default='1'),
    )
    op.add_column(
        'benchmark_testing',
        sa.Column('job_memory_request', sa.String(length=32), nullable=False, server_default='128Mi'),
    )
    op.add_column(
        'benchmark_testing',
        sa.Column('job_memory_limit', sa.String(length=32), nullable=False, server_default='512Mi'),
    )


def downgrade():
    op.drop_column('benchmark_testing', 'job_memory_limit')
    op.drop_column('benchmark_testing', 'job_memory_request')
    op.drop_column('benchmark_testing', 'job_cpu_limit')
    op.drop_column('benchmark_testing', 'job_cpu_request')
