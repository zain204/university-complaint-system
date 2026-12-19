"""One-time transfer of the original SQLite data into local PostgreSQL."""

from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import psycopg
from psycopg import sql
from psycopg.errors import DuplicateDatabase

from server import DB_DIR, DB_SCHEMA, DB_SETTINGS

SOURCE = Path(DB_DIR, "campus_complaints.db")
BACKUP = Path(DB_DIR, "campus_complaints.sqlite-backup.db")
TABLE_KEYS = {
    "users": "user_id",
    "categories": "category_id",
    "complaints": "complaint_id",
    "complaint_history": "history_id",
}


def read_snapshot(path: Path) -> tuple[dict, dict]:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("BEGIN")
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError(f"{path.name} failed SQLite integrity checks.")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError(f"{path.name} contains broken foreign keys.")

        tables = {}
        for table, key in TABLE_KEYS.items():
            cursor = conn.execute(f"SELECT * FROM {table} ORDER BY {key}")
            tables[table] = (tuple(column[0] for column in cursor.description), cursor.fetchall())
        sequences = dict(conn.execute("SELECT name, seq FROM sqlite_sequence"))
    return tables, sequences


def create_backup() -> None:
    if BACKUP.exists():
        return

    with BACKUP.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(SOURCE.resolve().as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(BACKUP)) as backup:
                source.backup(backup)
        read_snapshot(BACKUP)
    except BaseException:
        BACKUP.unlink()
        raise


def create_database() -> None:
    name = DB_SETTINGS["dbname"]
    with psycopg.connect(**{**DB_SETTINGS, "dbname": "postgres"}, autocommit=True) as conn:
        try:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        except DuplicateDatabase:
            pass


def migrate() -> None:
    create_backup()
    tables, sequences = read_snapshot(BACKUP)
    if (tables, sequences) != read_snapshot(SOURCE):
        raise ValueError("The SQLite source and saved backup differ. Migration stopped without overwriting either file.")

    create_database()
    schema = Path(DB_SCHEMA).read_text(encoding="utf-8")
    with psycopg.connect(**DB_SETTINGS) as conn:
        conn.execute(schema)
        conn.execute(
            sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
                sql.SQL(", ").join(map(sql.Identifier, TABLE_KEYS))
            )
        )
        selects = {
            table: sql.SQL("SELECT {} FROM {} ORDER BY {}").format(
                sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.Identifier(table),
                sql.Identifier(TABLE_KEYS[table]),
            )
            for table, (columns, _) in tables.items()
        }
        existing = {table: conn.execute(query).fetchall() for table, query in selects.items()}
        if any(existing.values()):
            if any(existing[table] != rows for table, (_, rows) in tables.items()):
                raise ValueError("PostgreSQL already contains different data. Migration stopped without overwriting it.")
        else:
            for table, (columns, rows) in tables.items():
                table_name = sql.Identifier(table)
                if rows:
                    with conn.cursor() as cursor:
                        cursor.executemany(
                            sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                                table_name,
                                sql.SQL(", ").join(map(sql.Identifier, columns)),
                                sql.SQL(", ").join(sql.Placeholder() for _ in columns),
                            ),
                            rows,
                        )
                key = TABLE_KEYS[table]
                key_index = columns.index(key)
                max_id = max((row[key_index] for row in rows), default=0)
                next_id = max(0, sequences.get(table, 0), max_id) + 1
                conn.execute(
                    sql.SQL("ALTER TABLE {} ALTER COLUMN {} RESTART WITH {}").format(
                        table_name, sql.Identifier(key), sql.Literal(next_id)
                    )
                )

        for table, (_, rows) in tables.items():
            if conn.execute(selects[table]).fetchall() != rows:
                raise ValueError(f"Data verification failed for {table}. The migration was rolled back.")

    print(f"Verified SQLite backup at {BACKUP}")
    for table, (_, rows) in tables.items():
        print(f"{table}: {len(rows)} rows matched in SQLite and PostgreSQL")


if __name__ == "__main__":
    try:
        migrate()
    except (OSError, sqlite3.Error, psycopg.Error, ValueError) as exc:
        sys.exit(f"Migration failed: {exc}")
