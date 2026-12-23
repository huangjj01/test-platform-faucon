# 测试平台服务总览

状态：reference  
用途：说明测试平台各服务的职责、依赖和稳定入口  
适用范围：FastAPI、DMA、FIX 网关和本地集群  
核对时间：2026-12-21  
唯一事实来源：各服务部署清单和 `docs/platform/test-platform/fastapi-migration-handoff.md`

迁移进度、运行状态、阻塞项和下一步以 [FastAPI 迁移交接说明](fastapi-migration-handoff.md) 为准。本文只维护服务边界和稳定配置。

## 执行链路

```mermaid
flowchart LR
    UI[Vue 管理台] --> API[FastAPI]
    CLI[平台 CLI] --> API
    API -->|保存用例和任务快照| DB[(MySQL)]
    DB -->|领取测试任务| W[DMA Worker]
    W -->|请求 Topic| K[Kafka]
    K --> G[FIX 网关]
    G -->|FIX 4.4| FIX[外部 FIX 服务或本地模拟器]
    G -->|回报 Topic| K
    K -->|执行回报| W
    W -->|写入执行结果| DB
    C[Consul 或 Nacos] -.->|服务注册和活动路由| API
    C -.->|Kafka 路由| W
    C -.->|Kafka 路由| G
    API --> R[(Redis)]
    G --> R
```

## 服务职责

| 源码或清单 | 工作负载 | 职责 |
|---|---|---|
| [Vue 管理台](../../../test-platform-web/) | `test-platform/test-platform-web` | 用例管理、任务提交、执行记录和报告 |
| [FastAPI 服务](../../../test-platform-fastapi/) | `test-platform/test-platform-fastapi` | 认证、权限、用例、任务、报告、Mock、Benchmark 和服务发现 API |
| [DMA Worker](../../../test-platform-fastapi/app/dma/worker.py) · [部署清单](../../../test-platform-fastapi/deploy/dma-auto-worker.yaml) | `test-platform/dma-auto-worker` | 领取 MySQL 任务，生成请求，收发 Kafka 并保存结果 |
| [外部 FIX 网关部署模板](../../../fix-gw-service/fixin.example.yaml) | `dma-test/fix-gw-fixin` | 消费 FIX 请求，通过 QuickFIX 发送订单并发布回报 |
| [模拟网关部署](../../../cluster/fix.json) | `dma-test/fix-gw-service` | 消费本地模拟请求，连接 `dma-acceptor` |
| [FIX 模拟器](../../../fix-server/) | `dma-test/dma-acceptor` | 提供隔离的 FIX 4.4 Acceptor |
| [一次性 FIX 客户端](../../../fix-gw/) | 本地进程或容器 | 直接加载 JSON 用例并执行 |
| [平台 CLI](../../../test-platform-fastapi/scripts/tp) | 本地命令行 | 通过 FastAPI 提交用例和查询报告 |

## 基础设施

| 组件 | 集群标识 | 用途 |
|---|---|---|
| FastAPI | `test-platform/test-platform-fastapi` | 平台控制面，生产入口 `app.main:app` |
| MySQL | `mysql.tp-infra.svc.cluster.local:3306` | 用户、权限、用例、任务快照和结果 |
| Redis | `dma-redis.dma-test.svc.cluster.local:6379` | 会话、去重、订单关联和待发布消息 |
| Kafka | `kafka.dma-test.svc:9092` | DMA 请求、回报、网关事件和死信消息 |
| Consul | `consul.tp-infra.svc.cluster.local:8500` | 服务注册和 KV 配置 |
| Nacos | `nacos.tp-infra.svc.cluster.local:8848` | Consul 的可选替代注册与配置中心 |

当前本机端口、副本状态、镜像和切换结果只记录在交接说明中。

## Kafka 路由

| 逻辑路由 | 请求 Topic | 回报 Topic | 配置中心键 |
|---|---|---|---|
| FixIn | `fixin.order.request` | `fixin.order.report` | Consul `dma/kafka/routes/fixin` 或 Nacos `dma.kafka.route.fixin.json` |
| 本地模拟器 | `dma.order.request` | `dma.order.report` | Consul `dma/kafka/routes/dma` 或 Nacos `dma.kafka.route.dma.json` |
| 当前活动路由 | 由配置中心选择 | 由配置中心选择 | Consul `dma/kafka/active` 或 Nacos `dma.kafka.active` |

路由配置包含 Kafka 地址、Topic 和 FIX Session，由发布脚本同步并由客户端校验签名。详细映射见 [Consul / Nacos 双注册中心设计](service-discovery-nacos-design.md)。
