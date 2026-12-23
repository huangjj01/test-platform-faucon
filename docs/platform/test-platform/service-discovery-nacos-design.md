# Consul / Nacos 双注册中心设计方案

状态：reference  
用途：说明服务注册、配置中心和 Kafka 路由在 Consul 与 Nacos 间的映射  
适用范围：FastAPI、DMA Worker、FIX 网关和部署清单  
核对时间：2026-12-21  
唯一事实来源：`app/registry_native.py`、`app/common/consul_sdk.py`、`app/common/nacos_sdk.py` 及部署清单

迁移进度、运行状态和切换结果以 [FastAPI 迁移交接说明](fastapi-migration-handoff.md) 为准。本文只维护双注册中心的设计和操作约束。

## 1. 目标

测试平台、DMA Worker 和常驻 FIX-GW 支持 Consul 与 Nacos 两种注册中心。部署时通过 `SERVICE_REGISTRY` 和 `CONFIG_CENTER` 选择模式。现有 Consul 配置保持兼容，Nacos 只替换基础设施与连接参数。

## 2. 统一配置

```text
SERVICE_REGISTRY=none | consul | nacos
CONFIG_CENTER=none | consul | nacos
REGISTRY_NAMESPACE=...
REGISTRY_GROUP=...
REGISTRY_SERVER=...
REGISTRY_USERNAME=...
REGISTRY_PASSWORD=...
```

本地 Consul 使用 `SERVICE_REGISTRY=consul`、`CONFIG_CENTER=consul`。外部环境可使用 `SERVICE_REGISTRY=nacos`、`CONFIG_CENTER=nacos`。`standalone` 继续表示不连接注册中心。配置不完整时启动失败，不静默切换到另一种注册中心。

## 3. 适配层

新增统一 `Registry` 接口，包含 `register`、`heartbeat`、`deregister`、`discover`、`get_config` 和 `put_config`。实现包括 `NoopRegistry`、`ConsulRegistry` 和 `NacosRegistry`。FastAPI、Worker 和 FIX-GW 只依赖接口，不直接拼接 Consul 或 Nacos 请求。

FastAPI 注册 `testing-platform`。Worker 注册 `dma-auto-worker`。FIX-GW 注册 `fix-gw-fixin`。FIX-GW 的 passing 条件同时包含进程存活、FIX Session 已登录、Kafka 请求分区已分配。

## 4. 配置中心映射

| 逻辑配置 | Consul KV | Nacos Data ID | Group |
|---|---|---|---|
| FixIn Kafka 路由 | `dma/kafka/routes/fixin` | `dma.kafka.route.fixin.json` | `DMA_TEST` |
| 模拟路由 | `dma/kafka/routes/dma` | `dma.kafka.route.dma.json` | `DMA_TEST` |
| 当前活动路由 | `dma/kafka/active` | `dma.kafka.active` | `DMA_TEST` |

配置内容包含 Kafka 地址、请求 Topic、回报 Topic 和 FIX Session。发布脚本根据 `CONFIG_CENTER` 选择 Consul 或 Nacos，并使用 Secret 中的签名密钥。读取方验证签名后才接受路由配置。

## 5. Nacos 部署和切换

本地 K8s 先部署单节点 Nacos 2.x，服务地址为 `nacos.tp-infra.svc.cluster.local:8848`，gRPC 端口为 9848、9849，认证开启，账号放在 Kubernetes Secret。稳定环境使用外置 MySQL 和独立 Nacos 元数据库。

切换顺序是部署 Nacos、创建 namespace/group/ACL、导出 Consul 配置、转换写入 Nacos、以 Nacos 模式启动一个副本、验证注册和 Kafka 路由、再扩大副本数。回滚只需将两个模式变量改回 `consul`。同一 FIX Session 不能同时启动两个网关实例。

## 6. 验收

- 两种模式下 FastAPI 都能注册和健康检查。
- Worker 心跳会随进程停止变为 critical。
- FIX-GW 的 FIX 登录和 Kafka 消费状态会反映到注册中心。
- 两种模式读取相同的 Kafka 消息协议。
- 错误 namespace、group、签名或地址会阻止启动。
- Consul/Nacos 切换不改变 API、用例和 Kafka 消息格式。
