"""Round-trips the generated client against a real PostgreSQL.

Needs a database: `make up`, or set DATABASE_URL.
"""

from datetime import date

import psycopg
import pytest

from todo_app import db
from todo_app.db.connection import connect, migrate


@pytest.fixture
def conn():
    try:
        c = connect()
    except psycopg.OperationalError as e:
        pytest.skip(f"no database: {e}")
    with c:
        migrate(c)
        c.execute("TRUNCATE todos RESTART IDENTITY")
        yield c


def test_crud(conn):
    todo = db.create_todo(conn, "write docs")
    assert todo and todo.title == "write docs" and not todo.done

    assert db.get_todo(conn, todo.id) == todo
    assert db.get_todo(conn, 999) is None

    renamed = db.rename_todo(conn, id=todo.id, title="write more docs")
    assert renamed and renamed.title == "write more docs"

    done = db.set_todo_done(conn, id=todo.id, done=True)
    assert done and done.done

    stats = db.count_todos(conn)
    assert stats and (stats.total, stats.done) == (1, 1)
    assert db.search_todos(conn) == [done]

    assert db.delete_todo(conn, todo.id) is not None
    assert db.delete_todo(conn, todo.id) is None
    assert db.search_todos(conn) == []


def test_null_handling(conn):
    # A nullable column comes back as None, and passing nothing stores NULL.
    no_due = db.create_todo(conn, "no deadline")
    assert no_due and no_due.due_date is None
    due = db.create_todo(conn, "soon", due_date=date(2026, 12, 31))
    assert due and due.due_date == date(2026, 12, 31)

    # Optional filters: None means "do not filter on this".
    assert db.search_todos(conn) == [no_due, due]
    assert db.search_todos(conn, title="soon") == [due]
    assert db.search_todos(conn, due_before=date(2027, 1, 1)) == [due]
    assert db.search_todos(conn, done=True) == []
    assert db.search_todos(conn, title="soon", done=False) == [due]
