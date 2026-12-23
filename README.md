# Faucon Test Platform

状态：active  
用途：提供统一的接口自动化、性能测试、Mock、DMA 自动化和 FIX 联调能力  
适用范围：测试平台工程、性能测试执行器、本地 FIX 模拟器和 Kubernetes 部署  
唯一事实来源：[平台文档索引](docs/platform/README.md) 和 [稳定架构说明](test-platform.md)

Faucon 是一个面向测试执行和联调的测试平台。平台使用 FastAPI 作为控制面，Vue 管理台和 CLI 作为操作入口，支持本地运行和 Kubernetes 集群部署。

## 能力概览

| 能力 | 说明 | 主要入口 |
|---|---|---|
| 接口自动化 | 管理接口用例、提取变量、断言响应并保存执行报告 | Vue 管理台、FastAPI API、CLI |
| 性能测试 | 使用 wrk2、Kafka 和 Locust 执行受控性能测试 | Benchmark 页面、Kubernetes Job |
| Mock 平台 | 配置 Mock 接口并统计调用情况 | Mock 页面、Mock API |
| DMA 自动化 | 编排 FIX 订单用例，跟踪请求、回报和执行结果 | DMA 页面、DMA Worker |
| 仪表台 | 汇总接口自动化、DMA、性能测试和 Mock 调用 | `/dashboard` |
| 服务发现 | 支持 Consul、Nacos 和 standalone 模式 | FastAPI、Worker、FIX 网关 |
| FIX 联调 | 通过 FIX 4.4 连接外部 FIX 服务或本地模拟器 | FIX 网关、本地模拟器 |

## 工程结构

```text
.
├── test-platform-fastapi/      FastAPI 控制面、DMA Worker、Benchmark Job 执行器
├── test-platform-web/          Vue 管理台
├── fix-gw-service/             Kafka 到 FIX 的网关服务
├── fix-gw/                     一次性 FIX JSON 用例客户端
├── fix-server/                 本地 FIX 4.4 模拟器
├── cluster/                    本地 Docker Desktop Kubernetes 清单和冒烟脚本
├── deploy/                     Consul、Nacos 和平台部署清单
├── docs/platform/              可上传的测试平台工程文档
└── docs/business/              本地公司业务资料，不上传到工程仓库
```

## 运行入口

### 启动 FastAPI 服务

```sh
cd test-platform-fastapi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export RUN_ENV=local INFRA_MODE=standalone REDIS_URL=memory://
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 30083
```

生产入口是 `app.main:app`。FastAPI 提供接口自动化、Benchmark、Mock、DMA、仪表台和服务发现 API。

### 启动 Vue 管理台

```sh
cd test-platform-web
npm install
npm run dev
```

默认访问 `http://127.0.0.1:9528`，前端开发代理连接 FastAPI `127.0.0.1:30083`。

### 使用 CLI

```sh
cd test-platform-fastapi
./scripts/tp --help
```

CLI 可以创建接口自动化、性能测试和 DMA 用例，也可以查询执行记录和报告。

## 性能测试

性能测试支持 wrk2、Kafka 和 Locust。HTTP 性能测试使用 wrk2，前端标签为 `wrk2`。HTTP/wrk2 和 Kafka 测试在 Kubernetes 模式下各自创建独立 Job，Job 使用自定义 CPU、Memory request 和 limit。

压测源码已经放在工程内的 `test-platform-fastapi/bench/vendor/`，构建镜像时不需要从 GitHub 拉取源码。

详细说明见 [性能测试平台文档](docs/platform/README.md) 和 [Kubernetes Benchmark Job](docs/platform/performance/20261223-kubernetes-benchmark-jobs.md)。

## 集群部署

本地 Docker Desktop Kubernetes 使用以下清单启动平台：

```sh
kubectl --context docker-desktop apply -f test-platform-fastapi/deploy/benchmark-rbac.yaml
kubectl --context docker-desktop apply -f test-platform-fastapi/deploy/fastapi.yaml
kubectl --context docker-desktop apply -f test-platform-fastapi/deploy/dma-auto-worker.yaml
kubectl --context docker-desktop apply -f test-platform-web/deploy/k8s/
```

自建 Kubernetes、EKS 和 Rainbond 使用相同的 Kubernetes Job 执行器。部署时提供集群认证、命名空间、镜像仓库和 Job ServiceAccount 即可。

Consul 和 Nacos 的切换清单分别位于 `test-platform-fastapi/deploy/` 和 `deploy/nacos-mode/`。外部 FIX 连接配置使用本地未提交的配置文件，工程内只提供示例模板。

## 本地 FIX 模拟器

如果只需要验证 FIX 客户端和模拟器，可以单独启动这两个组件：

```sh
docker build -t fix-server:dev fix-server
kubectl --context docker-desktop apply -f fix-server/deploy/k8s/
kubectl --context docker-desktop -n dma-test rollout status deployment/fix-server
docker build -t fix-gw:dev fix-gw
```

保留端口转发后执行用例：

```sh
kubectl --context docker-desktop -n dma-test port-forward svc/fix-server 15341:5001

docker run --rm -e FIX_HOST=host.docker.internal -e FIX_PORT=15341 \
  -v "$PWD/fix-gw/cases:/cases:ro" fix-gw:dev /cases/case-demo.json
```

## 文档入口

- [平台文档索引](docs/platform/README.md)
- [稳定架构说明](test-platform.md)
- [FastAPI 迁移交接说明](docs/platform/test-platform/fastapi-migration-handoff.md)
- [FastAPI 服务说明](test-platform-fastapi/README.md)
- [Vue 管理台说明](test-platform-web/README-zh.md)
- [FIX 网关源码导读](docs/platform/test-platform/fix-gw-code-guide.md)
- [本地集群 DMA 说明](cluster/README.md)

公司业务资料和历史陈旧资料分别保存在本地 `docs/business/` 和 `docs/archive/`，不会进入 Faucon 平台仓库。
