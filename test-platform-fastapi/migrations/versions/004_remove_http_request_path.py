"""Clear the obsolete HTTP request path stored in the shared benchmark key column."""
from alembic import op
import sqlalchemy as sa

revision = '004'
down_revision = '003'


def upgrade():
    benchmark_testing = sa.table(
        'benchmark_testing',
        sa.column('key'),
        sa.column('bench_type'),
    )
    op.execute(
        sa.update(benchmark_testing)
        .where(benchmark_testing.c.bench_type == 'http')
        .values({'key': None})
    )


def downgrade():
    # The old HTTP path values are not recoverable from the complete URL.
    pass
