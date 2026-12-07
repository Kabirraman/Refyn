from alembic import context
from backend.refyn.database import configured_engine


def migrate():
    engine = configured_engine(migrations=True)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


migrate()
