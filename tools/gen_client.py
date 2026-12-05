"""Generate a typed psycopg client from the output of `nagi lineage`.

    nagi lineage                      # writes build/lineage.json
    python tools/gen_client.py        # writes src/todo_app/db/_generated.py

nagi does not ship a Python generator yet; it writes a language-neutral JSON
document ("lineage") and leaves client generation to external tools. This
script is a small one (standard library only).

What it reads from the lineage document, per named query:
  - cardinality: the range of rows the query returns:
                 "zero" | "zero_or_one" | "one" | "zero_or_more"
  - parameters:  [{"type": "int4", "nullable"?: true}, ...]  (positional, $1..)
  - returns:     [{"name": "id", "type": "int4", "nullable"?: true}, ...]
  - path / span: where the statement lives, so the SQL text is copied from
                 the source file instead of being written twice.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CARDINALITIES = ("zero", "zero_or_one", "one", "zero_or_more")

# PostgreSQL type (as named by nagi) -> (Python annotation, import line or None)
TYPES: dict[str, tuple[str, str | None]] = {
    "bool": ("bool", None),
    "int2": ("int", None),
    "int4": ("int", None),
    "int8": ("int", None),
    "float4": ("float", None),
    "float8": ("float", None),
    "numeric": ("Decimal", "from decimal import Decimal"),
    "text": ("str", None),
    "varchar": ("str", None),
    "bpchar": ("str", None),
    "bytea": ("bytes", None),
    "date": ("date", "from datetime import date"),
    "time": ("time", "from datetime import time"),
    "timestamp": ("datetime", "from datetime import datetime"),
    "timestamptz": ("datetime", "from datetime import datetime"),
    "uuid": ("UUID", "from uuid import UUID"),
    "json": ("Any", "from typing import Any"),
    "jsonb": ("Any", "from typing import Any"),
}


def snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()


def pascal(name: str) -> str:
    return "".join(p[:1].upper() + p[1:] for p in snake(name).split("_") if p)


def singular(name: str) -> str:
    return name[:-1] if name.endswith("s") and not name.endswith("ss") else name


class Imports:
    def __init__(self) -> None:
        self.lines: set[str] = set()

    def py_type(self, col: dict) -> str:
        ann, imp = TYPES.get(col["type"], ("Any", "from typing import Any"))
        if imp:
            self.lines.add(imp)
        return f"{ann} | None" if col.get("nullable") else ann


def statement_sql(query: dict) -> str:
    """The statement text, with `$1` / `:name` rewritten to psycopg's `%(name)s`."""
    raw = Path(query["path"]).read_bytes()
    text = raw[query["span"]["start"] : query["span"]["end"]].decode()
    text = text.replace("%", "%%")
    text = re.sub(r"\$(\d+)", r"%(p\1)s", text)  # positional: $1
    return re.sub(r"(?<!:):([A-Za-z_]\w*)", r"%(\1)s", text)  # named: :id (not ::cast)


def render(doc: dict, source: str) -> str:
    src = doc["sources"][source]
    queries: dict[str, dict] = src["queries"]
    imports = Imports()

    # Row types that equal a table's columns reuse one model (like sqlc does).
    tables: dict[tuple, str] = {}
    for db in src["databases"].values():
        for schema in db["schemas"].values():
            for table, t in schema["tables"].items():
                cols = tuple(
                    (n, c["type"], bool(c.get("nullable"))) for n, c in t["columns"].items()
                )
                tables[cols] = pascal(singular(table))

    classes: dict[str, list[tuple[str, str]]] = {}  # class name -> [(field, annotation)]
    funcs: list[str] = []
    seen: dict[str, str] = {}
    sqls: list[str] = []

    for name in sorted(queries):
        q = queries[name]
        fn = snake(name)
        if fn in seen:
            sys.exit(f"query names {seen[fn]!r} and {name!r} both become `{fn}()`")
        seen[fn] = name
        const = f"_{fn.upper()}"
        sqls.append(f'{const} = """\\\n{statement_sql(q)}\n"""\n')

        # Named parameters (`:id`) come as an object, positional ones ($1) as a list.
        raw = q.get("parameters") or {}
        params = raw if isinstance(raw, dict) else {f"p{i}": p for i, p in enumerate(raw, 1)}
        required = [(n, p) for n, p in params.items() if not p.get("nullable")]
        optional = [(n, p) for n, p in params.items() if p.get("nullable")]
        # NOT NULL parameters are required; nullable ones are keyword-only, default None.
        sig = "".join(f", {n}: {imports.py_type(p)}" for n, p in required)
        if optional:
            sig += ", *" + "".join(f", {n}: {imports.py_type(p)} = None" for n, p in optional)
        args = "{" + ", ".join(f'"{n}": {n}' for n in params) + "}"

        returns = q.get("returns", [])
        row = None
        if returns:
            key = tuple((r["name"], r["type"], bool(r.get("nullable"))) for r in returns)
            row = tables.get(key) or f"{pascal(name)}Row"
            fields = [(r["name"], imports.py_type(r)) for r in returns]
            if classes.setdefault(row, fields) != fields:
                sys.exit(f"row class `{row}` is defined with different columns by two queries")

        card = q["cardinality"]
        if card not in CARDINALITIES:
            sys.exit(
                f"query {name!r}: unknown cardinality {card!r}. This generator reads the "
                f"{'/'.join(CARDINALITIES)} names; upgrade nagi if it wrote exec/many/one."
            )
        head = f"def {fn}(conn: Connection{sig})"
        if card == "zero":
            funcs.append(f"{head} -> None:\n    conn.execute({const}, {args})\n")
            continue
        cursor = (
            f"    with conn.cursor(row_factory=class_row({row})) as cur:\n"
            f"        cur.execute({const}, {args})\n"
        )
        if card == "zero_or_more":  # 0 or more rows
            funcs.append(f"{head} -> list[{row}]:\n{cursor}        return cur.fetchall()\n")
        elif card == "zero_or_one":  # 0 or 1 row
            funcs.append(f"{head} -> {row} | None:\n{cursor}        return cur.fetchone()\n")
        else:  # "one": nagi proved there is exactly one row
            funcs.append(
                f"{head} -> {row}:\n{cursor}        row = cur.fetchone()\n"
                f"    if row is None:\n"
                f'        raise RuntimeError("{fn}: expected exactly one row")\n'
                f"    return row\n"
            )

    out = [
        '"""Generated by tools/gen_client.py from `nagi lineage`. DO NOT EDIT.',
        '"""\n',
        "from __future__ import annotations\n",
        "from dataclasses import dataclass",
        *sorted(imports.lines),
        "",
        "from psycopg import Connection",
        "from psycopg.rows import class_row\n",
    ]
    for cls, fields in classes.items():
        body = "\n".join(f"    {n}: {t}" for n, t in fields)
        out.append(f"\n@dataclass(frozen=True, slots=True)\nclass {cls}:\n{body}\n")
    exported = [*classes, *seen]

    out.append("\n__all__ = [\n" + "".join(f'    "{n}",\n' for n in exported) + "]\n")
    out.append("\n" + "\n".join(sqls))
    out.append("\n" + "\n\n".join(funcs))
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lineage", type=Path, default=ROOT / "build/lineage.json")
    ap.add_argument("--source", default="app", help="source name in nagi.toml")
    ap.add_argument("--out", type=Path, default=ROOT / "src/todo_app/db/_generated.py")
    args = ap.parse_args()

    if not args.lineage.exists():
        sys.exit(f"{args.lineage} not found: run `nagi lineage` first")
    doc = json.loads(args.lineage.read_text())
    if doc.get("completeness") != "ready":
        sys.exit(f"lineage is not complete ({doc.get('completeness')!r}): fix `nagi check` errors")

    code = render(doc, args.source)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(code)
    print(f"wrote {args.out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
