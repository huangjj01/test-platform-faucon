"""Platform baseline for existing business tables.

New databases receive the full schema. Existing databases keep their tables;
this revision only creates missing ones and then records the version.
"""
from alembic import op
import sqlalchemy as sa

revision = '002'
down_revision = '001'


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    from app.models.native import Base

    for table in Base.metadata.sorted_tables:
        if table.name not in existing:
            table.create(bind, checkfirst=True)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    from app.models.native import Base

    for table in reversed(Base.metadata.sorted_tables):
        if table.name in existing:
            table.drop(bind, checkfirst=True)
