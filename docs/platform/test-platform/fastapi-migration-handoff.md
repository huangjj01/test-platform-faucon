# 测试平台进度与接管说明

状态：active  
用途：维护 FastAPI 迁移的唯一进度、阻塞项和接管顺序  
适用范围：测试平台、DMA Worker、FIX 网关和本机集群  
唯一事实来源：本文件、代码和部署清单的现场核验结果

后续任务只以本文为准。其他迁移方案、执行计划和设计说明是历史材料，不要按那些文档里的“待迁移”状态开工。

核对时间：北京时间 **2026-12-23 11:30**。

## 1. 接管后先做什么

1. 确认集群仍是 Consul 模式，入口仍是 FastAPI。
2. 先处理第 6 节的后续任务，不要重做已经完成的 Django 迁移。
3. 改代码后用第 8 节命令回归。部署到本机集群前先征得用户同意。
4. 不要打印 Kubernetes Secret、数据库密码、Nacos 密码或路由签名密钥。

## 2. 目标和约束

测试平台运行时已经切到 FastAPI。后续工作继续遵守这些约束：

- 保持现有前端 API 路径。
- UI 自动化不再维护，相关入口返回 410。
- Benchmark 保持 FastAPI Job API 加独立执行。
- 保留认证、权限、Token、团队、DMA、Mock 和服务发现。
- 生产入口是 `app.main:app`。
- `app/` 和 `platform_config/` 不能再引入 Django 运行时。
- 实际部署必须同时完整支持 Consul 和 Nacos。当前本机集群运行 Consul。
- 本机验证 Python 是 `/tmp/tp-fastapi-env/bin/python`，版本 3.9。

## 3. 工程位置

| 用途 | 路径 |
|---|---|
| 项目根目录 | `/Users/hyw/faucon/test-platform-faucon` |
| FastAPI 服务 | `test-platform-fastapi/` |
| 前端 | `test-platform-web/` |
| FIX 网关 | `fix-gw-service/` |
| Consul 部署清单 | `test-platform-fastapi/deploy/`、`fix-gw-service/fixin.example.yaml` |
| Nacos 部署清单 | `deploy/nacos.yaml`、`deploy/nacos-mode/` |
| 外部 FIX 配置模板 | `fix-gw-service/fixin.example.yaml` |
| FIX 字典 | 由本地部署环境提供，不提交到仓库 |
| 旧 Django 代码 | `test-platform-fastapi/legacy_django/` |

## 4. 当前运行状态

本机集群是 `docker-desktop`。

| 入口 | 地址 | 当前结果 |
|---|---|---|
| 前端 | `http://127.0.0.1:30081` | HTTP 200，当前 Deployment 仍名为 `vue-admin`，镜像为 `test-platform-web:consul-admin-removed-20261223` |
| API | `http://127.0.0.1:30083` | `runtime` 为 `fastapi-only`，镜像为 `test-platform-fastapi:consul-admin-removed-20261223` |
| 登录 | `POST /api/user/login` | 集群管理员登录本次返回 `code=200`，凭据不写入文档 |

| 工作负载 | 状态 | 说明 |
|---|---|---|
| `test-platform/test-platform-fastapi` | `1/1` | 镜像 `test-platform-fastapi:fastapi-only` |
| `test-platform/dma-auto-worker` | `1/1` | 同一 FastAPI 镜像 |
| `test-platform/vue-admin` | `1/1` | NodePort `30081`，Rainbond/后续部署名称为 `test-platform-web` |
| `dma-test/fix-gw-fixin` | `1/1` | 镜像 `fix-gw-service:registry-v1`，当前已重新登录并就绪 |
| `dma-test/kafka` | `1/1` | `kafka.dma-test.svc:9092` |
| `dma-test/dma-redis` | `1/1` | 平台和 DMA 共用 |
| `dma-test/dma-acceptor` | `1/1` | 本地模拟器，当前不是活动路由 |
| `tp-infra/mysql` | `1/1` | 数据库 `test_platform` |
| `tp-infra/consul` | `1/1` | 当前注册中心和配置中心 |
| `tp-infra/nacos` | `1/1` | 已验证，保留用于切换 |

本次已在 `docker-desktop` 集群完成压测流程验证：FastAPI 通过 Kubernetes API 创建 HTTP/wrk2 Job，Job 使用 `benchmark-runner` ServiceAccount，目标为平台内部 Mock 接口。用例限制为 1 线程、1 连接、1 QPS、5 秒，最终状态为 `finished`，采集到 6 个请求，解析出的 RPS 为 1.20，非 2xx/3xx 为 0。Job 完成后按执行器清理策略删除。

当前环境变量：

```text
SERVICE_REGISTRY=consul
CONFIG_CENTER=consul
DMA_STORAGE=1
DMA_ENABLED=1
DMA_CONSUL_ROUTE=1
```

Consul 目录：

| 服务名 | 实例 | 检查 |
|---|---|---|
| `testing-platform` | 集群地址 | passing |
| `dma-auto-worker` | 集群地址 | passing |
| `fix-gw-fixin` | 集群地址 | passing，订单请求仍可能收到远端 `ORDER_SERVICE_UNAVAILABLE` |

活动路由是 `fixin`。Consul KV 为 `dma/kafka/active`、`dma/kafka/routes/fixin`、`dma/kafka/routes/dma`。FixIn 会话 `FIXIN01`，Topic 为 `fixin.order.request` / `fixin.order.report`。

FIX 网关已重新完成 LOGON，Pod 为 `1/1`，Consul 检查为 passing。订单请求仍收到远端 `ORDER_SERVICE_UNAVAILABLE`。

## 5. 已完成

- 运行入口改为 `app.main:app`，`app.main_fastapi_only:app` 只是别名。
- 认证、权限、Token、团队隔离、接口自动化、Benchmark、Mock、DMA 和服务注册已改为原生实现。Consul 手工管理接口已移除。
- 前端只保留 FastAPI，默认端口 `30083`。
- `SERVICE_REGISTRY` 和 `CONFIG_CENTER` 支持 `none`、`consul`、`nacos`。
- FastAPI、DMA Worker、FIX 网关都能按模式注册，并读取签名后的 Kafka 路由。
- Consul 模式已验证。Nacos 已部署并完成路由同步，当前集群运行 Nacos 模式。
- `requirements.txt` 不含 Django。`app/` 和 `platform_config/` 没有 `import django` 或 `from django`。
- Nacos 模式已完成切换验证，随后恢复到 Consul 模式。当前 FastAPI、DMA Worker、FIX 网关均已在 Consul 注册并通过健康检查，API 和前端入口返回成功。

关键代码：

- 入口和注册：`test-platform-fastapi/app/main.py`、`app/registry_native.py`
- 配置：`app/config.py`
- Consul / Nacos 客户端：`app/common/consul_sdk.py`、`app/common/nacos_sdk.py`
- DMA 路由：`app/dma/kafka_config.py`、`app/dma/route.py`
- FIX 网关注册：`fix-gw-service/src/consul_registration.py`、`src/kafka_config.py`

实现上要注意：

- 平台注册名是 `testing-platform`。
- `python-consul` 需要 `host:port`，代码里会去掉 `CONSUL_HTTP_ADDR` 的 `http://`。
- 浏览器访问的是 `hostname:30083`，未处理异常必须返回带 CORS 的 JSON，否则前端会显示 Network Error。
- DMA 提交前会检查 FixIn 下单 Tag `1, 15, 207, 9102, 9107, 9111`，并检查网关消费是否就绪。
- API 启动时执行 `create_schema()`，只补缺失表。集群库 `dma_migration_version` 目前仍是 `001`。
- `app/dma/worker.py` 中的 `DJANGO_SETTINGS_MODULE` 残留已移除，本机导入检查和 18 项 FastAPI、Consul、注册模式回归均通过。

## 6. 后续任务

按这个顺序接手：

1. **完成外部 FIX 业务验证。** 平台和网关链路已完成受控验证，远端订单服务仍可能返回 `ORDER_SERVICE_UNAVAILABLE`，需要由对应外部服务环境继续确认。
2. **处理外部 FIX 用例数据。** 现有某条用例缺少外部 FIX 必填字段，且包含当前路由不支持的改单动作，需要在本地业务环境确认后再调整或切换到本地模拟路由。
3. **保持 Consul 模式运行。** Nacos 切换验证已完成，当前使用 Consul 清单。两种模式都能注册服务并读取路由。
4. **压测执行器改造已完成本机集群验证。** 集群环境已新增 Kubernetes Job 执行器和 RBAC 清单。`RUN_ENV=k8s` 或 `BENCH_EXECUTOR=kubernetes` 时，HTTP/wrk2 和 Kafka 压测通过 Kubernetes API 创建 Job，FastAPI 不再需要 Docker Socket。HTTP Job 已在 `docker-desktop` 以 `benchmark-runner` ServiceAccount 成功运行并回写 `BenchmarkTesting`。wrk2 镜像已改为使用系统 LuaJIT 原生构建，当前本机镜像为 `test-platform/bench-http:local`。公司测试环境仍需按实际镜像仓库地址构建并推送镜像后再验证。
5. **Kafka 压测源码已接入。** 已导入 `huangjj01/benchmark-service`，版本为 `81c3752b73837059d49e614beba70f60496f70ad`，路径为 `test-platform-fastapi/bench/vendor/benchmark-service`。新增 `cmd/kafka-job`，有限次数发送完成后输出 JSON 并退出。Kafka 镜像构建文件为 `test-platform-fastapi/bench/kafka/Dockerfile`，统一构建脚本为 `test-platform-fastapi/bench/build-images.sh`。
6. **可选增强。** Nacos 管理页、外部环境的 Nacos 元数据库、把集群库 Alembic 版本升到 `002`。这些不是当前阻塞项。

当前不要做的事：

- 不要把生产入口改回 Django。
- 不要重新打开 UI 自动化。
- 不要在未确认远端端口恢复前，把 DMA 失败都当成平台代码回归。
- 不要同时拉起两个 FixIn 网关实例。

## 7. 部署和切换

Consul 模式：

```bash
kubectl --context docker-desktop apply -f test-platform-fastapi/deploy/benchmark-rbac.yaml
kubectl --context docker-desktop apply -f test-platform-fastapi/deploy/fastapi.yaml
kubectl --context docker-desktop apply -f test-platform-fastapi/deploy/dma-auto-worker.yaml
kubectl --context docker-desktop apply -f fix-gw-service/fixin.example.yaml
```

Nacos 模式：

```bash
kubectl --context docker-desktop apply -f test-platform-fastapi/deploy/benchmark-rbac.yaml
kubectl --context docker-desktop apply -f deploy/nacos.yaml
kubectl --context docker-desktop apply -f deploy/nacos-mode/fastapi.yaml
kubectl --context docker-desktop apply -f deploy/nacos-mode/dma-auto-worker.yaml
kubectl --context docker-desktop apply -f deploy/nacos-mode/fixin.example.yaml
```

Nacos 地址是 `nacos.tp-infra.svc.cluster.local:8848`，Group 为 `DMA_TEST`。Data ID 为 `dma.kafka.active`、`dma.kafka.route.fixin.json`、`dma.kafka.route.dma.json`。同步脚本是 `deploy/publish_nacos_routes.py`。

本机是 Apple Silicon。Nacos `v2.3.2` 镜像按 amd64 运行，启动和心跳可能偏慢。客户端超时目前是 15 秒。

重建镜像后要滚动重启对应 Deployment。镜像标签：

- `test-platform-fastapi:fastapi-only`
- `vue-admin:fastapi-only`（本机旧部署）
- `test-platform-web:fastapi-only`（重命名后的新镜像）
- `fix-gw-service:registry-v1`

## 8. 回归命令

```bash
cd /Users/hyw/faucon/test-platform-faucon/test-platform-fastapi
/tmp/tp-fastapi-env/bin/python -c "import app.main"
/tmp/tp-fastapi-env/bin/python -m unittest tests.test_fastapi_only_native tests.test_consul_registration tests.test_registry_modes
/tmp/tp-fastapi-env/bin/python -m unittest tests.test_kubernetes_jobs
rg "from django|import django" app platform_config
```

集群核对：

```bash
curl -sS http://127.0.0.1:30083/
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:30081/
kubectl --context docker-desktop get deploy -n test-platform
kubectl --context docker-desktop get deploy -n dma-test
kubectl --context docker-desktop exec -n tp-infra consul-0 -- consul catalog services
kubectl --context docker-desktop logs -n dma-test deploy/fix-gw-fixin --tail=20
```

## 9. 其他文档

这些文件可以查阅细节，但进度和后续任务以本文为准：

- `docs/platform/README.md`：文档索引和归档入口
- `docs/platform/test-platform/service-overview.md`：集群服务清单
- `docs/platform/test-platform/service-discovery-nacos-design.md`：Consul / Nacos 映射
- `docs/platform/test-platform/database-schema-and-deployment.md`：库表和初始化
- `fix-gw-service/fixin.example.yaml`：外部 FIX 配置模板
- `test-platform-fastapi/README.md`：本机启动和镜像部署
