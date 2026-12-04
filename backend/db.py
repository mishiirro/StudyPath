from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import JSON, Column, ForeignKey, Integer, MetaData, String, Table, create_engine, event
from sqlalchemy.engine import URL

metadata = MetaData()
sessions = Table(
    "sessions",
    metadata,
    Column("session_id", String, primary_key=True),
    Column("snapshot", JSON, nullable=False),
)
history = Table(
    "history",
    metadata,
    Column("session_id", ForeignKey("sessions.session_id"), primary_key=True),
    Column("seq", Integer, primary_key=True),
    Column("event", JSON, nullable=False),
)
receipts = Table(
    "receipts",
    metadata,
    Column("scope", String, primary_key=True),
    Column("request_id", String, primary_key=True),
    Column("operation", String, nullable=False),
    Column("payload", JSON, nullable=False),
    Column("response_status", Integer, nullable=False),
    Column("response_body", JSON, nullable=False),
)


class Database:
    def __init__(self, path: Path):
        self.engine = create_engine(
            URL.create("sqlite", database=str(path)),
            connect_args={"timeout": 10, "isolation_level": None},
        )
        event.listen(self.engine, "connect", self.enable_foreign_keys)
        with self.transaction(write=True) as connection:
            metadata.create_all(connection)

    @staticmethod
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")

    @contextmanager
    def transaction(self, *, write=False):
        with self.engine.connect() as connection, connection.begin():
            # Lock before loading the state and checking its revision.
            connection.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection

    def close(self):
        self.engine.dispose()
