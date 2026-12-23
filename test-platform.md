# 测试平台架构总览

状态：active  
用途：说明当前测试平台的组件边界、数据流和主要入口  
适用范围：测试平台、DMA、FIX 网关和本地集群  
核对时间：2026-12-21  
唯一事实来源：`test-platform-fastapi/`、`fix-gw-service/`、`fix-server/` 及部署清单

当前迁移进度、阻塞项和下一步以 [FastAPI 迁移交接说明](docs/platform/test-platform/fastapi-migration-handoff.md) 为准。本文只描述稳定架构，不维护运行状态快照。

## 组件关系

```text
Vue 管理台 / CLI
        │ HTTP
        ▼
FastAPI 控制面 ─────── MySQL
        │                 │
        │ 创建 DMA 任务    │ 保存用例、快照和结果
        ▼                 │
DMA Worker ──────────────┘
        │ Kafka
        ▼
FIX 网关 ───── FIX 4.4 ───── 外部 FIX 服务或本地模拟器
        │
        └──── Kafka 回报 → Worker → MySQL

Consul 或 Nacos 为平台、Worker 和网关提供服务注册与 Kafka 路由配置。
Redis 保存会话、去重标记、订单关联和待发布消息。
```

## 组件职责

| 组件 | 路径 | 职责 |
|---|---|---|
| FastAPI 控制面 | [`test-platform-fastapi/`](test-platform-fastapi/) | 认证、权限、用例、任务、报告、Mock、Benchmark 和服务发现 API |
| FastAPI 入口 | [`app/main.py`](test-platform-fastapi/app/main.py) | 生产入口 `app.main:app` |
| DMA Worker | [`app/dma/worker.py`](test-platform-fastapi/app/dma/worker.py) | 领取任务、生成请求、发送 Kafka、关联回报和保存结果 |
| FIX 网关 | [`fix-gw-service/`](fix-gw-service/) | 消费 Kafka 请求并通过 QuickFIX 发送订单、发布回报 |
| 本地模拟器 | [`fix-server/`](fix-server/) | 提供隔离的 FIX 4.4 Acceptor |
| 一次性 FIX 客户端 | [`fix-gw/`](fix-gw/) | 直接执行 JSON 用例，适合本地调试 |
| Vue 管理台 | [`test-platform-web/`](test-platform-web/) | 用例管理、任务提交和执行报告 |

## 运行模式

- 平台生产入口使用 `app.main:app`
- UI 自动化入口返回 410，当前不再维护 UI 自动化执行链路
- Benchmark 使用 FastAPI Job API 和独立执行器
- `SERVICE_REGISTRY` 和 `CONFIG_CENTER` 支持 `none`、`consul`、`nacos`
- 活动 Kafka 路由由配置中心选择，平台、Worker 和 FIX 网关使用同一份签名路由配置
- 当前本机部署模式、镜像、端口和未完成事项见交接说明

## 数据边界

- MySQL 保存用户、权限、用例、任务快照和执行结果
- Redis 保存会话和执行过程中的短期状态
- Kafka 传递 DMA 请求、回报、网关事件和死信消息
- QuickFIX FileStore 保存会话序号和协议历史，外部 FIX 服务与本地模拟器分别使用独立存储

## 主要文档

- [FastAPI 服务说明](test-platform-fastapi/README.md)
- [服务总览](docs/platform/test-platform/service-overview.md)
- [Consul / Nacos 设计](docs/platform/test-platform/service-discovery-nacos-design.md)
- [数据库与部署](docs/platform/test-platform/database-schema-and-deployment.md)
- [FIX 网关设计](docs/platform/test-platform/fix-gw-design.md)
- [FIX 网关源码导读](docs/platform/test-platform/fix-gw-code-guide.md)
- [本地集群 DMA 说明](cluster/README.md)

## 验收入口

FastAPI 的本机启动、单元测试和集群部署命令以 [`test-platform-fastapi/README.md`](test-platform-fastapi/README.md) 和交接说明第 8 节为准。FIX 客户端和模拟器的独立验证命令分别见 [`fix-gw/README.md`](fix-gw/README.md) 与 [`fix-server/README.md`](fix-server/README.md)。
