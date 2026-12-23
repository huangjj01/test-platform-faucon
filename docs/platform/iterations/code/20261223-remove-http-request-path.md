# Remove HTTP Request Path Field

状态：done  
目标：HTTP benchmark cases use one complete target URL and no separate request path field.  
范围：Benchmark editor, HTTP case payload handling, and HTTP case serialization. Kafka `key` remains because it is a Kafka message key.  
验收条件：The editor has no Request Path control, HTTP saves ignore `path`, and HTTP case responses do not expose `key` as a path compatibility field.

## 设计

- Keep `urls` as the complete HTTP URL, including the path.
- Remove the HTTP-only `path` form state and payload field.
- Stop mapping HTTP `path` to the shared `BenchmarkTesting.key` column and omit the key from HTTP runtime details.
- Keep `BenchmarkTesting.key` and its API field for Kafka cases.
- Do not change the database schema because `key` is still required by Kafka cases.

## 测试用例

1. The frontend source does not contain a Request Path form item or HTTP `path` submission.
2. An HTTP case submitted with a legacy `path` value does not persist or return `key`.
3. Kafka cases continue to accept and return `key`.
4. Existing benchmark regression tests continue to pass.

## 开发记录

- Removed the HTTP `path` form state, edit mapping, and submit payload field.
- HTTP defaults no longer map legacy `path` to `BenchmarkTesting.key`.
- HTTP case responses omit `key`. Kafka responses continue to expose it.
- Added migration `004` to clear stale HTTP values from the shared column while retaining the Kafka column.

## 本地回归

- Frontend benchmark contract test passed, 2 tests.
- Frontend lint passed.
- FastAPI regression suite passed, 32 tests.
- AST syntax validation passed for the changed Python files.

## 测试环境验证

- `vue-admin` is running image `test-platform-web:request-path-removed` with `1/1` ready replica.
- `test-platform-fastapi` is running image `test-platform-fastapi:request-path-removed` with `1/1` ready replica.
- Live frontend static assets contain `Body` and `CPU Request`, and contain no `Request Path` or `请求路径` marker.
- Database migration reports `004 (head)`.

## 结果与遗留问题

- Source changes and test-environment deployment are complete.
- The repository's existing Alembic chain still has a separate baseline issue when starting from revision `002`, where migration `003` duplicates columns already created by migration `002`. The test environment was already at `003`, so migration `004` applied successfully.
