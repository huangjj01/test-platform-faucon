# 测试平台数据库表与部署初始化

状态：reference  
用途：说明数据库边界、表用途和初始化方式  
适用范围：FastAPI、DMA 和本地集群部署  
核对时间：2026-12-21  
唯一事实来源：`test-platform-fastapi/app/models/`、`alembic/` 和部署清单

迁移进度、数据库当前版本和阻塞项以 [FastAPI 迁移交接说明](fastapi-migration-handoff.md) 为准。本文只维护结构和操作方法。

## 1. 数据库边界

平台使用 MySQL 数据库 `test_platform`。当前运行时是 FastAPI，表结构由 SQLAlchemy 模型和 Alembic 管理。Alembic 版本表名是 `dma_migration_version`。API 启动时执行 `create_schema()`，只创建缺失表，不改已有表和数据。

历史库里仍可能保留 `django_session`、`django_migrations` 等旧表。当前登录会话写在 Redis，不再读写 `django_session`。

## 2. 创建数据库

```sql
CREATE DATABASE test_platform CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'tp'@'%' IDENTIFIED BY '<Secret 注入的密码>';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES
  ON test_platform.* TO 'tp'@'%';
FLUSH PRIVILEGES;
```

集群 MySQL 地址为 `mysql.tp-infra.svc.cluster.local:3306`。数据库连接由 `DB_HOST`、`DB_PORT`、`DB_NAME`、`DB_USER` 和 `DB_PASSWORD` 提供。

## 3. 业务表

这些表由 `app/models/native.py` 映射，覆盖用户、权限、接口自动化、Mock、性能测试和评审。

| 表 | 用途 |
|---|---|
| `auth_user`、`auth_group`、权限关系表 | 用户、组和权限 |
| `team`、`user_profile` | 团队和角色 |
| `auto_api_info`、`auto_api_step`、`auto_api_assertion` | 接口用例和断言 |
| `auto_api_run`、`auto_api_execute_request` | 接口执行和审批 |
| `review_case`、`api_token` | AI 评审和 API Token |
| `mock_api_info` | Mock 响应 |
| `benchmark_testing`、`benchmark_business`、`benchmark_business_cfg`、`benchmark_worker` | 性能测试 |

UI 自动化表如果仍留在旧库中，当前运行时不再维护。

## 4. DMA 表

| 表 | 主要字段 | 用途 |
|---|---|---|
| `dma_migration_version` | Alembic 版本 | 迁移记录 |
| `dma_case` | `id`, `owner`, `version`, `name`, `data` | DMA JSON 用例 |
| `dma_run` | `id`, `owner`, `created`, `state`, `snapshot`, `results` | 执行任务、用例快照和结果 |

`dma_run.snapshot` 保存提交时的完整用例，因此后续编辑不会改变历史报告。

当前脚本：

- `migrations/versions/001_cases.py`
- `migrations/versions/002_platform_baseline.py`

集群当前版本和是否需要执行 `002` 以交接说明和现场核验为准。`002` 用于给已有库补齐缺失业务表；API 启动时的 `create_schema()` 也会创建缺失表。

## 5. 初始化命令

```bash
alembic upgrade head
```

本机 `RUN_ENV=local` 时，FastAPI 首次启动会创建本地管理员。账号凭据不写入文档。集群继续使用已有管理员账号。

## 6. 备份与验收

备份包括 MySQL 全库、`dma_case`、`dma_run`、`dma_migration_version` 和 Secret 恢复材料。恢复后执行 `alembic upgrade head`，并确认 FastAPI 能登录、DMA 用例能写入、执行任务能保存快照。重复执行迁移或 `create_schema()` 不应破坏已有数据。
