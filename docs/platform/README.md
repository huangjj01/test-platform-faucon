# 测试平台文档索引

状态：active  
用途：测试平台工程资料的唯一入口  
适用范围：测试平台、性能测试平台、DMA Worker、FIX 网关和本机集群  

## 文档边界

- `docs/platform/` 只保存测试平台工程资料，允许进入平台工程仓库。
- `docs/business/` 保存公司业务资料，只在本地维护，不上传代码仓库。
- `docs/archive/` 保存历史陈旧资料，只在本地保留，不作为当前任务依据。
- 迭代资料按所属领域放入 `platform/iterations/` 或 `business/iterations/`。

## 使用规则

- 文档变更遵循 [文档管理规则](DOCUMENTATION_RULES.md)。
- 代码变更遵循 [代码迭代管理规则](CODE_ITERATION_RULES.md)。
- FastAPI 迁移进度、阻塞项和下一步只看 [迁移交接说明](test-platform/fastapi-migration-handoff.md)。
- 新增或修改平台文档后更新本索引。
- 公司业务资料不复制到平台目录，也不在平台仓库中保留副本。

## 测试平台工程资料

| 文档 | 用途 |
|---|---|
| [项目架构总览](../../test-platform.md) | 当前平台、FIX 和测试链路总览 |
| [整体架构迭代参考](test-platform/test-platform.md) | 后续自动化、稳定性测试和分布式平台架构设计参考 |
| [迁移交接说明](test-platform/fastapi-migration-handoff.md) | FastAPI 迁移唯一状态源 |
| [服务总览](test-platform/service-overview.md) | 服务、端口和部署关系 |
| [服务发现设计](test-platform/service-discovery-nacos-design.md) | Consul、Nacos 和路由配置 |
| [数据库与部署](test-platform/database-schema-and-deployment.md) | 数据库结构、初始化和部署约束 |
| [FIX 网关源码导读](test-platform/fix-gw-code-guide.md) | FIX 执行端代码结构 |
| [FIX 网关设计](test-platform/fix-gw-design.md) | 客户端协议和用例约定 |
| [FIX 模拟器设计](test-platform/fix-server-design.md) | 本地 FIX 模拟器 |
| [FastAPI 服务 README](../../test-platform-fastapi/README.md) | 本地运行、部署和 DMA API |
| [集群 DMA 说明](../../cluster/README.md) | 本地集群 DMA 运行和数据路径 |

## 性能测试平台工程资料

| 路径 | 用途 |
|---|---|
| [Benchmark Job 资源配置](performance/20261223-benchmark-job-resources.md) | Job 的 CPU、Memory request 和 limit |
| [Kubernetes Benchmark Job](performance/20261223-kubernetes-benchmark-jobs.md) | HTTP/wrk2 和 Kafka Job 执行器 |
| [wrk2 标签调整](performance/20261223-rename-benchmark-http-label-to-wrk2.md) | 性能测试类型和界面命名 |
| [代码迭代模板](iterations/code/README.md) | 平台代码迭代记录模板 |

## 测试平台迭代资料

| 文档 | 用途 |
|---|---|
| [Dashboard 设计](iterations/code/20261223-test-platform-dashboard.md) | 自动化、性能测试和 Mock 调用统计 |
| [移除 HTTP 请求路径字段](iterations/code/20261223-remove-http-request-path.md) | 使用完整目标 URL |
| [移除 UI 自动化入口](iterations/code/20261223-hide-ui-automation-entry.md) | 前端入口调整 |
| [Consul 管理功能移除](iterations/code/20261223-remove-consul-admin-function.md) | 服务发现管理入口调整 |

## 组件入口

- [FIX 客户端](../../fix-gw/README.md)
- [FIX 模拟器](../../fix-server/README.md)
- [FIX 网关服务](../../fix-gw-service/)
- [Vue 前端](../../test-platform-web/README-zh.md)

历史资料不在本索引中维护，统一放在本地 `docs/archive/`。
