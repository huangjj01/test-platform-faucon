# 前端组件重命名为 test-platform-web

状态：done

## 设计

- 将工程目录 `vue-admin-template/` 重命名为 `test-platform-web/`
- 将 Rainbond/Kubernetes 组件名、标签和镜像名统一为 `test-platform-web`
- 保留前端内部 API 路径和上游模板链接，避免改变接口行为
- 同步更新项目文档和部署入口

## 测试用例

- 仓库内不再有指向旧工程目录的项目链接
- Markdown 相对链接全部有效
- 前端 `package.json` 名称与新组件名一致
- Kubernetes 部署清单的 Deployment、Service、标签和镜像名称一致
- 前端构建配置和本地启动文档仍指向 FastAPI

## 开发记录

- 工程目录已从 `vue-admin-template/` 改为 `test-platform-web/`
- 组件、Deployment、Service、标签和镜像名已统一为 `test-platform-web`
- 保留前端内部 `/vue-admin-template/*` Mock 路径，避免改变接口行为

## 本地回归

- `npm run lint` 通过
- `docker build -t test-platform-web:fastapi-only test-platform-web` 通过
- Markdown 相对链接检查通过

## 测试环境验证

## 结果与遗留问题

- 当前 docker-desktop 集群仍运行旧的 `vue-admin` Deployment，未在本次目录重命名中滚动切换
- Rainbond 新组件使用 `test-platform-web` 名称
