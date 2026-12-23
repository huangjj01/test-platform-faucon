# Test Platform FastAPI

状态：active  
用途：提供 FastAPI 服务的本地运行、验证和部署入口  
适用范围：`test-platform-fastapi/`  
核对时间：2026-12-21  
唯一事实来源：`app/main.py`、部署清单和测试文件

后续任务和当前进度以仓库根目录 [接管说明](../docs/platform/test-platform/fastapi-migration-handoff.md) 为准。

[设计](docs/design.md) · [FastAPI 入口](app/main.py) · [DMA 接口](app/dma/api.py) · [Worker](app/dma/worker.py)

## 本机运行

生产入口是 `app.main:app`，运行时不再初始化 Django。本机默认使用项目内 SQLite，并在首次启动时创建本地管理员。账号凭据不写入文档。

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export RUN_ENV=local INFRA_MODE=standalone REDIS_URL=memory://
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 30083
```

前端 `test-platform-web` 的 FastAPI 目标默认是 `hostname:30083`。交互文档位于 `/docs`。登录是 `POST /api/user/login`，会话保存在 Cookie。

## 验证

```sh
python -c "import app.main"
python -m unittest tests.test_fastapi_only_native tests.test_consul_registration tests.test_registry_modes -v
```

测试使用临时 SQLite 和内存 Session。只在本机隔离环境运行。

## 部署与回退

```sh
docker build -t test-platform-fastapi:fastapi-only .
kubectl --context docker-desktop apply -f deploy/benchmark-rbac.yaml
kubectl --context docker-desktop apply -f deploy/fastapi.yaml
```

服务使用 test-platform 命名空间的原 ConfigMap 和 Secret，NodePort 为 30083。当前部署使用 `SERVICE_REGISTRY=consul`、`CONFIG_CENTER=consul`。切到 Nacos 时改用仓库根目录 `deploy/nacos-mode/fastapi.yaml`。重新构建同名镜像后需要重启 Deployment。

## 集群压测

HTTP 镜像由 `bench/http/Dockerfile` 构建，源码使用仓库内固定版本 `44a94c17d8e6a0bac8559b53da76848e430cb7a7` 的 `bench/vendor/wrk2`。Kafka 镜像由 `bench/kafka/Dockerfile` 构建，源码使用 `bench/vendor/benchmark-service`。两个镜像构建时都不访问对应的源码仓库。集群部署设置 `BENCH_EXECUTOR=kubernetes` 后，每次压测创建一个带 TTL 的 Kubernetes Job，Job 日志由 FastAPI 读取并回写结果。需要先应用 `deploy/benchmark-rbac.yaml`，让平台 ServiceAccount 具备创建、读取和删除 Job，以及读取 Pod 日志的权限。

每个压测用例可配置 Job 资源请求和上限。默认值为 CPU `100m` 请求、`1` 上限，内存 `128Mi` 请求、`512Mi` 上限。Kubernetes Job 始终写入这些资源字段，不依赖 Kubernetes 的 BestEffort 默认行为。数据库升级使用 Alembic 迁移 `003`、`004` 和 `005`。`005` 增加性能执行历史和 Mock 调用分钟汇总表。

构建 HTTP 压测镜像时从 `bench` 目录作为上下文：

```sh
docker build -f bench/http/Dockerfile -t registry.example/test-platform/bench-http:wrk2-local bench
docker build -f bench/kafka/Dockerfile -t registry.example/test-platform/bench-kafka:local bench
```

也可以使用统一脚本构建两个自建镜像：

```sh
cd test-platform-fastapi/bench
IMAGE_PREFIX=registry.example/test-platform TAG=wrk2 PUSH=1 ./build-images.sh
```

不设置 `PUSH=1` 时只加载到本机 Docker。构建结果来自 `vendor/wrk2` 和 `vendor/benchmark-service`，不会拉取对应的 GitHub 源码仓库。

自建 Kubernetes、EKS 和 Rainbond 使用同一执行器。部署时分别配置镜像仓库、`BENCH_HTTP_IMAGE`、`BENCH_KAFKA_IMAGE`、`BENCH_KAFKA_BROKERS`、`BENCH_K8S_NAMESPACE`、`BENCH_JOB_SERVICE_ACCOUNT`，以及集群内置认证或 `KUBECONFIG`/`BENCH_K8S_CONTEXT`。如果已有 `KAFKA_BOOTSTRAP`，Kafka Job 也会使用它。Rainbond 只要组件可以访问 Kubernetes API 并授予上述权限，就不需要单独的代码分支。

## DMA 模块

测试员和管理员按用户隔离。POST /api/dma/cases 接受 tests/case-demo.json 中的一条对象。GET /api/dma/cases 列出个人用例。PUT /api/dma/cases/{key} 携带当前 version 更新，冲突返回 409。POST /api/dma/runs 接受 {"case_ids":[1]}，GET /api/dma/runs/{key} 查询用例快照及逐步结果。

集群已启用 `DMA_STORAGE=1` 和 `DMA_ENABLED=1`。Kafka 路由由 `CONFIG_CENTER` 决定：Consul 读取签名 KV，Nacos 读取对应 Data ID。Worker 使用 `python -m app.dma.worker` 独立运行。崩溃时 RUNNING 任务需核对实际回报，禁止自动重复下单。
