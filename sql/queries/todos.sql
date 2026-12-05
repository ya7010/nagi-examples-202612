-- nagi: query createTodo
INSERT INTO todos (title, due_date)
VALUES
  (:title, :due_date)
RETURNING
  id,
  title,
  done,
  due_date,
  created_at;

-- nagi: query getTodo
SELECT
  id,
  title,
  done,
  due_date,
  created_at
FROM
  todos
WHERE
  id = :id;

-- Every filter is optional: pass NULL (None) to skip it.
-- nagi: query searchTodos
SELECT
  id,
  title,
  done,
  due_date,
  created_at
FROM
  todos
WHERE
  (:title::TEXT IS NULL OR title = :title)
  AND (:done::BOOLEAN IS NULL OR done = :done)
  AND (:due_before::DATE IS NULL OR due_date < :due_before)
ORDER BY
  id;

-- nagi: query renameTodo
UPDATE todos
SET
  title = :title
WHERE
  id = :id
RETURNING
  id,
  title,
  done,
  due_date,
  created_at;

-- nagi: query setTodoDone
UPDATE todos
SET
  done = :done
WHERE
  id = :id
RETURNING
  id,
  title,
  done,
  due_date,
  created_at;

-- nagi: query deleteTodo
DELETE FROM todos
WHERE
  id = :id
RETURNING
  id;

-- nagi: query countTodos
SELECT
  COUNT(*) AS total,
  COUNT(*) FILTER (WHERE done) AS done
FROM
  todos;
