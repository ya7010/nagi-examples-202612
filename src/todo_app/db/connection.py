import os
from pathlib import Path

import psycopg

DEFAULT_URL = "postgresql://postgres:postgres@localhost:5432/app"
MIGRATIONS = Path(__file__).resolve().parents[3] / "sql" / "migrations"


def connect() -> psycopg.Connection:
    return psycopg.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))


def migrate(conn: psycopg.Connection) -> None:
    """Apply sql/migrations/*.sql, the same files `nagi` reads as the schema."""
    for path in sorted(MIGRATIONS.glob("*.sql")):
        conn.execute(path.read_text())
    conn.commit()
