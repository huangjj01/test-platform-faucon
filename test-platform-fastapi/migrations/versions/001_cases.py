from alembic import op
import sqlalchemy as sa

revision = "001"
down_revision = None


def upgrade():
    op.create_table("dma_case", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("owner", sa.Integer, nullable=False, index=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("data", sa.JSON, nullable=False))
    op.create_table("dma_run", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("owner", sa.Integer, nullable=False, index=True),
        sa.Column("created", sa.DateTime, server_default=sa.func.now()),
        sa.Column("state", sa.String(20), nullable=False, index=True),
        sa.Column("snapshot", sa.JSON, nullable=False),
        sa.Column("results", sa.JSON, nullable=False))


def downgrade():
    op.drop_table("dma_run")
    op.drop_table("dma_case")
