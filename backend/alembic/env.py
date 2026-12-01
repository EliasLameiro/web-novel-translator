from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401
from app.db import Base, engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def run_migrations_online() -> None:
    with engine.connect() as connection:
        # Reconstruir tablas con claves ajenas activas borraría en cascada.
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()
        violations = connection.exec_driver_sql("PRAGMA foreign_key_check").all()
        if violations:
            raise RuntimeError(f"Claves ajenas rotas tras migrar: {violations[:5]}")


run_migrations_online()
