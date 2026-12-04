"""A tiny todo CLI. All SQL access goes through the generated `db`."""

import argparse
import sys
from datetime import date

from todo_app import db
from todo_app.db.connection import connect, migrate


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="todo")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="apply migrations")
    sub.add_parser("list", help="list todos")
    sub.add_parser("stats", help="count todos")
    p = sub.add_parser("add", help="create a todo")
    p.add_argument("title")
    p.add_argument("--due", type=date.fromisoformat, help="YYYY-MM-DD (optional)")
    p = sub.add_parser("search", help="filter todos; every option is optional")
    p.add_argument("--title")
    p.add_argument("--done", action=argparse.BooleanOptionalAction)
    p.add_argument("--due-before", type=date.fromisoformat)
    p = sub.add_parser("show", help="show a todo")
    p.add_argument("id", type=int)
    p = sub.add_parser("rename", help="change a title")
    p.add_argument("id", type=int)
    p.add_argument("title")
    for name in ("done", "undone"):
        p = sub.add_parser(name, help=f"mark a todo as {name}")
        p.add_argument("id", type=int)
    p = sub.add_parser("rm", help="delete a todo")
    p.add_argument("id", type=int)
    args = ap.parse_args(argv)

    with connect() as conn:
        match args.cmd:
            case "init":
                migrate(conn)
                print("migrated")
            case "add":
                print(fmt(db.create_todo(conn, args.title, due_date=args.due)))
            case "list":
                for todo in db.search_todos(conn):
                    print(fmt(todo))
            case "search":
                # Options left out are None, which the SQL treats as "no filter".
                for todo in db.search_todos(
                    conn, title=args.title, done=args.done, due_before=args.due_before
                ):
                    print(fmt(todo))
            case "show":
                return report(db.get_todo(conn, args.id), args.id)
            case "rename":
                return report(db.rename_todo(conn, id=args.id, title=args.title), args.id)
            case "done" | "undone":
                return report(db.set_todo_done(conn, id=args.id, done=args.cmd == "done"), args.id)
            case "rm":
                deleted = db.delete_todo(conn, args.id)
                if deleted is None:
                    return not_found(args.id)
                print(f"deleted #{deleted.id}")
            case "stats":
                s = db.count_todos(conn)
                print(f"{s.done}/{s.total} done")
    return 0


def fmt(todo: db.Todo | None) -> str:
    assert todo is not None
    due = f" (due {todo.due_date})" if todo.due_date else ""  # due_date: date | None
    return f"#{todo.id} [{'x' if todo.done else ' '}] {todo.title}{due}"


def report(todo: db.Todo | None, id: int) -> int:
    if todo is None:
        return not_found(id)
    print(fmt(todo))
    return 0


def not_found(id: int) -> int:
    print(f"todo #{id} not found", file=sys.stderr)
    return 1
