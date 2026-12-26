import app.models  # noqa: F401  (registers the tables)
from alembic import context
from app.database.session import Base, get_engine

target_metadata = Base.metadata

if context.is_offline_mode():
    context.configure(url=get_engine().url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with get_engine().connect() as connection:
        if connection.dialect.name == "sqlite":
            # SQLite rebuilds a table to alter it. With foreign keys on, dropping the old
            # copy would cascade and delete the rows that refer to it.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()
        if connection.dialect.name == "sqlite":
            connection.commit()
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
