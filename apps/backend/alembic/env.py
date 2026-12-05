from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from alembic import context
from arena.config import Settings
from arena.database import Base

settings = Settings.from_env()

if context.is_offline_mode():
    context.configure(
        url=settings.database_url, target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(
        settings.database_url, poolclass=NullPool
    ).connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
