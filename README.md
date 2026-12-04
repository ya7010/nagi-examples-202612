# nagi-examples-202612: python-postgres-todo

A todo CLI whose PostgreSQL client is generated from `nagi lineage` (nagi-sql 0.1.0a1).

```sh
uv sync
uv run task up                    # start PostgreSQL (or use your own via DATABASE_URL)

uv run nagi lineage               # SQL -> build/lineage.json
uv run python tools/gen_client.py # lineage.json -> src/todo_app/db/_generated.py

uv run todo init
uv run todo add "write an example"
uv run todo list
uv run todo done 1
uv run todo rename 1 "write the example"
uv run todo rm 1

uv run task test
```
