"""Small adapter for the application's fixed SQL; never expose a generic SQL tool."""
import sqlite3
from pathlib import Path


def is_postgres(target):
    return str(target).startswith(("postgresql://", "postgres://"))


class HybridRow(dict):
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def hybrid_factory(cursor):
    names = [column.name for column in cursor.description] if cursor.description else []
    return lambda values: HybridRow(zip(names, values))


class PostgresConnection:
    def __init__(self, target, readonly=False, named=False):
        import psycopg
        from psycopg.rows import tuple_row
        self.raw = psycopg.connect(target, connect_timeout=10,
                                   row_factory=hybrid_factory if named else tuple_row)
        self.raw.read_only = readonly
        self.raw.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ if readonly else psycopg.IsolationLevel.READ_COMMITTED

    def execute(self, sql, params=()):
        if sql == 'BEGIN IMMEDIATE':
            # Shared DB-wide transaction lock for seed, cart writes and feedback updates.
            return self.raw.execute('SELECT pg_advisory_xact_lock(725812349)')
        if sql == 'BEGIN':
            return self.raw.execute('SELECT 1')
        return self.raw.execute(sql.replace('?', '%s'), params)

    def executemany(self, sql, params):
        with self.raw.cursor() as cursor:
            cursor.executemany(sql.replace('?', '%s'), params)

    def executescript(self, sql):
        for statement in sql.split(';'):
            if statement.strip():
                self.execute(statement)

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        try:
            if kind is None:
                self.raw.commit()
            else:
                self.raw.rollback()
        finally:
            self.raw.close()


def connect(target, readonly=False, named=False):
    if is_postgres(target):
        return PostgresConnection(target, readonly, named)
    path = Path(target).resolve()
    if not readonly:
        path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=10) if readonly else sqlite3.connect(path,timeout=10)
    if named:
        db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    if readonly:
        db.execute('PRAGMA query_only=ON')
    return db
