# 文档管理规则

状态：active  
用途：约束项目内文档的分类、维护和归档  
适用范围：所有 agent 和项目文档  
核对时间：2026-12-21  
唯一事实来源：本文件与 `docs/platform/README.md`

1. 测试平台迁移进度、阻塞项和下一步只写入 `docs/platform/test-platform/fastapi-migration-handoff.md`。
2. 测试平台架构、设计、运行和接入文档放在 `docs/platform/test-platform/`。
3. 性能测试平台文档放在 `docs/platform/performance/`。
4. 测试平台代码迭代资料放在 `docs/platform/iterations/`。
5. 公司业务资料放在 `docs/business/`，只在本地维护，不进入平台工程仓库。
6. 历史方案和过期文档放在 `docs/archive/`，不得作为当前任务依据。
7. 新增文档前先搜索已有主题，一篇文档只负责一个主题，并更新 `docs/platform/README.md`。
8. 代码、接口、部署或运行状态变化时，同步更新受影响的当前文档。
9. 文档不得写入密码、Token、Secret 或签名密钥。
10. 完成任务前检查链接、路径、过期状态和冲突描述。
