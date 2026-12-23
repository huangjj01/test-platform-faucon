# 压测 Job 资源配置与扩容入口移除

状态：done  
目标：移除前端无效的扩容入口，并让每个 Kubernetes 压测用例携带明确的 Job CPU、内存请求和上限。  
范围：Benchmark 前端、FastAPI Benchmark API、BenchmarkTesting 表、Kubernetes Job manifest、部署验证。  

## 设计

- 删除 Benchmark 页面中的扩容按钮、扩容弹窗和前端调用代码。后端保留兼容接口，避免旧客户端调用直接失败。
- 为 `benchmark_testing` 增加四个资源字段
  - `job_cpu_request`，默认 `100m`
  - `job_cpu_limit`，默认 `1`
  - `job_memory_request`，默认 `128Mi`
  - `job_memory_limit`，默认 `512Mi`
- 创建 Kubernetes Job 时始终写入 `resources.requests` 和 `resources.limits`。历史用例缺少字段时使用上述平台默认值，Job 不再依赖 Kubernetes 的 BestEffort 默认行为。
- 前端 HTTP 用例编辑表单展示并提交四个资源字段。Kafka 和 Locust 用例沿用同一组字段，便于后续统一执行器配置。
- 资源值在后端做基础 Kubernetes quantity 校验，非法值直接返回 400。
- 使用 Alembic `003` 迁移已有数据库，保留现有测试用例并填充默认值。

## 测试用例

1. Job manifest 始终包含 CPU 和内存 requests/limits。
2. 传入自定义资源值时，manifest 原样使用自定义值。
3. 未传资源值时，manifest 使用平台默认值，不省略 `resources`。
4. 非法资源值被拒绝。
5. Benchmark API 保存、查询四个资源字段。
6. 前端源码不再包含扩容按钮、扩容弹窗或扩容 API 调用。
7. 现有 HTTP/Kafka Job 执行路径保持可用。

## 开发记录

- 前端移除扩容按钮、弹窗、API 调用和无效的主机提示。
- `BenchmarkTesting` 增加四个 Job 资源字段，Alembic 迁移版本为 `003`。
- Kubernetes HTTP 和 Kafka Job manifest 始终写入显式 requests/limits，旧用例使用平台默认值。
- API、前端表单和执行器已贯通四个资源字段。

## 本地回归

- `/tmp/tp-fastapi-env/bin/python -m unittest tests.test_kubernetes_jobs tests.test_fastapi_only_native tests.test_consul_registration tests.test_registry_modes` 通过，26 个用例。
- 前端 lint 通过，新增 Benchmark 页面契约测试通过。已有 Breadcrumb 基线测试仍失败，与本次变更无关。
- 前端生产构建通过，仅有既有 webpack 体积和 Browserslist 警告。

## 测试环境验证

- 本机数据库已执行 Alembic `003`，版本为 `003`。
- `test-platform-fastapi:job-resources` 和 `test-platform-web:job-resources` 已部署到 `docker-desktop`，后端和前端均为 `1/1 Ready`。
- 使用自定义 `250m/2` CPU、`256Mi/1Gi` 内存执行 POST Job，实际 manifest 包含对应 requests/limits，Job 完成且结果 `finished`。

## 结果与遗留问题

扩容后端兼容接口暂时保留，前端入口已移除。Job 实时日志仍受 wrk2 stdout 缓冲影响，后续可单独增加实时日志刷新。
