# Test Platform Dashboard Design

状态：done  
目标：增加一个只读仪表台，统一展示接口自动化、DMA 自动化、性能测试和 Mock 平台调用情况。  
范围：FastAPI dashboard read APIs、DMA 统计、性能执行历史、Mock 调用分钟汇总、Vue 仪表台页面。  
约束：不修改现有执行接口语义，不改变现有执行器、用例页面和 Mock 响应行为。

## 当前事实

- 接口自动化已经有 `auto_api_run`，包含状态、开始时间、结束时间、分组和执行摘要。
- DMA 运行记录在 `dma_run`，状态包括 `QUEUED`、`RUNNING`、`PASSED`、`FAILED` 和 `ERROR`。
- 性能测试的 `benchmark_testing` 只保存当前用例状态和最近一次结果，不能支持可靠的历史趋势。
- Mock 平台的 `mock_api_info` 只保存配置，没有调用次数、状态和延迟统计。
- 前端没有仪表台路由，当前首页仍然进入接口自动化页面。

## 设计

### 页面

新增 `/dashboard` 页面并加入侧边栏，保留当前 `/` 到接口自动化的默认跳转，避免改变现有用户入口。

页面包含：

1. 时间范围筛选，默认最近 7 天，支持 24 小时、7 天、30 天。
2. 总执行次数、成功率、运行中数量、失败数量四张概览卡片。
3. 接口自动化、DMA 自动化和性能测试的执行趋势图，按天或小时聚合。
4. 接口自动化结果分布，展示 passed、failed、running。
5. 性能测试摘要，展示执行次数、平均 RPS、平均延迟、错误率和最近一次执行。
6. DMA 自动化摘要，展示执行次数、通过数、失败数、运行中数量和成功率。
7. Mock 调用摘要，展示配置接口数、调用次数、成功次数、错误次数、错误率和调用最多的接口。
8. 最近执行列表，显示类型、用例、状态、开始时间、结束时间和结果入口。

页面使用现有 Element UI 和 CSS/SVG 绘制轻量图表，不新增图表依赖，减少构建体积和回归范围。

### 数据来源

#### 接口自动化

直接读取 `auto_api_run`。结果状态从 `summary.status` 或组执行摘要计算。统计字段包括：

- 总次数、成功次数、失败次数、运行中次数
- 成功率
- 平均执行耗时
- 按时间桶、分组和触发方式的趋势

#### 性能测试

新增 `benchmark_execution` 表，不修改 `benchmark_testing` 的现有字段语义。每次启动性能测试时创建一条记录，结束时写入结果。

建议字段：

- `id`
- `benchmark_id`、`case_name`、`bench_type`
- `status`
- `started_at`、`finished_at`
- `duration_seconds`
- `requests`、`rps`
- `latency_avg_ms`、`latency_p95_ms`
- `error_count`
- `result_json`
- `created_by`、`created_at`

HTTP/wrk2 和 Kafka Job 都写入这张表。原有 `benchmark_testing.result` 继续保留，现有页面和接口不改。

#### DMA 自动化

直接读取 `dma_run`。管理员查看全量记录，普通用户按 `owner` 过滤。DMA 状态映射为通过、失败和运行中，统计加入总执行数、成功率、趋势和最近执行列表。

#### Mock 调用

新增 `mock_call_minute` 分钟汇总表，不对每次 Mock 请求同步写数据库。Mock 请求完成后进入有界内存队列，由后台线程批量聚合并写入数据库。

建议字段：

- `bucket_start`
- `path`
- `method`
- `source`，值为 `automation`、`benchmark` 或 `manual`
- `status_class`
- `request_count`
- `error_count`
- `total_latency_ms`
- `max_latency_ms`

自动化执行器和性能 Job 自动添加 `X-Test-Platform-Source` 请求头。没有该请求头的调用记为 `manual`。Mock 返回内容、状态码和延迟逻辑保持不变。

队列满时只丢弃统计事件，不影响 Mock 响应。同步保留 Prometheus 请求计数和错误计数，便于发现统计汇总线程异常。

### API

新增只读接口：

```text
GET /api/dashboard/overview?range=7d&team_id=
```

响应结构保持单次请求返回，避免页面同时请求多个统计接口：

```json
{
  "code": 200,
  "data": {
    "window": {"from": "...", "to": "...", "timezone": "Asia/Shanghai"},
    "overview": {
      "total_runs": 0,
      "success_rate": 0,
      "running": 0,
      "failed": 0
    },
    "automation": {},
    "performance": {},
    "dma": {},
    "mock": {},
    "trend": [],
    "recent_runs": []
  }
}
```

接口只执行聚合查询，不返回用例请求体、Headers、Token 或 Mock 响应正文。结果按用户团队隔离。管理员可以选择团队。当前性能用例没有团队字段，性能统计按平台范围展示，后续如需团队隔离再为性能用例增加可选 `team_id`。

服务端对相同用户、团队和时间范围缓存 30 秒，避免刷新仪表台影响执行接口。统计查询增加时间字段和状态字段索引。

### 兼容性和发布

1. 先新增表、索引和只读 API，不改现有 API 返回结构。
2. 增加性能执行记录写入，失败时不影响原有结果写回。
3. 增加 Mock 异步汇总，队列或汇总失败时降级为只保留 Prometheus 指标。
4. 增加前端路由、API 和页面，保留现有首页跳转。
5. 本地回归通过后再部署测试环境，先观察 Mock 响应延迟和队列堆积，再开放默认导航入口。

## 测试用例

1. 不带参数访问 dashboard，返回最近 7 天统计和 Asia/Shanghai 时间窗口。
2. 自动化和 DMA 的 PASS、Failed、Running 三类数据的数量和成功率正确。
3. 性能 HTTP/wrk2 和 Kafka 各执行一次，历史表均有记录，指标正确。
4. 性能执行失败时，原有 `benchmark_testing.result` 写回逻辑不受影响。
5. Mock 被自动化、性能测试和手工请求调用时，source 分类正确。
6. Mock 高并发调用时，响应状态和内容不变，汇总表按分钟聚合而不是每请求一条记录。
7. 队列写入失败时，Mock 请求仍正常返回，Prometheus 有丢弃计数。
8. 普通团队用户只能看到本团队自动化数据，管理员可以查看全量或选择团队。
9. 现有自动化、性能测试、Mock API 和登录回归测试全部通过。
10. 仪表台资源加载失败时显示空状态，不阻塞现有菜单页面。

## 实施顺序

设计确认后按以下顺序实施：

```text
新增表和索引 → 编写统计与兼容性测试 → 接入性能执行历史 → 接入 Mock 异步汇总 → 新增 dashboard API → 新增 Vue 页面 → 本地回归 → 测试环境部署验证
```

## 结果与遗留问题

- 新增 Dashboard API、DMA 统计、性能执行历史、Mock 调用异步分钟汇总和 Vue 仪表台页面。
- 后端 34 项回归通过，前端 Dashboard/Benchmark 契约测试通过，lint 和生产构建通过。
- 测试环境已部署 `test-platform-fastapi:dashboard-20261223` 和 `test-platform-web:dashboard-20261223`，两个 Deployment 均为 `1/1`。
- 测试环境数据库已升级到 `005 (head)`。
- Dashboard API 未认证访问返回 401，前端静态资源已包含仪表台内容。
- 性能统计按平台范围展示，因为现有 `benchmark_testing` 没有团队字段。后续需要团队隔离时再新增可选 `team_id`。
- 2026-12-23 追加修复执行趋势合计漏加 DMA 的问题。趋势柱条、图例和合计值均包含 DMA，前端单元测试、lint 和生产构建通过，镜像 `test-platform-web:dashboard-dma-trend-20261223` 已部署到本机测试集群并滚动更新成功。
