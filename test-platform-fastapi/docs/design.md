# FastAPI 运行设计

状态：reference  
用途：说明 FastAPI 运行时的入口、认证、DMA 和服务发现实现  
适用范围：`test-platform-fastapi/`  
核对时间：2026-12-21  
唯一事实来源：`app/main.py`、`app/config.py`、`app/dma/` 和测试文件

后续任务和当前进度以仓库根目录 [接管说明](../../docs/platform/test-platform/fastapi-migration-handoff.md) 为准。

入口由 Uvicorn 加载 `app.main:app`。运行时不再初始化 Django。Vue 访问 `/api`、`/benchmark` 和 `/dma`，请求路径保持原样。

认证读取 `auth_user`，兼容 Django PBKDF2 密码，会话写入 Redis。业务数据通过 SQLAlchemy 访问现有 MySQL 表。启动时创建缺失表，并按 `SERVICE_REGISTRY` 注册 `testing-platform`。

DMA 用例与运行快照由 SQLAlchemy 管理。API 只创建任务，独立 Worker 通过原子状态更新领取。Worker 按 `CONFIG_CENTER` 读取 Consul 或 Nacos 中的签名 Kafka 路由，再向对应 Topic 发单并等待回报。执行端不引入 QuickFIX。

接口自动化、Benchmark、Mock、评审和服务注册能力都在本进程内以原生实现提供。UI 自动化不再维护，Consul 手工管理接口已移除。
