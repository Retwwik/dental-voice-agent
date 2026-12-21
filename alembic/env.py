"""The database URL comes from app.config, so the app and migrations always agree."""

from alembic import context

from app.db import owner_engine
from app.models import Base

if context.is_offline_mode():
    context.configure(url=owner_engine().url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with owner_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
