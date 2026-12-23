from alembic import context

from app.dma.db import Base as DmaBase
from app.models.native import Base
from app.native_db import engine

target_metadata = [Base.metadata, DmaBase.metadata]


def run_migrations_offline():
    context.configure(
        url=str(engine.url),
        target_metadata=target_metadata,
        literal_binds=True,
        version_table='dma_migration_version',
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table='dma_migration_version',
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
