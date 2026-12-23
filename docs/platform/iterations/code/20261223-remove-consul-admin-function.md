# 移除 Consul 前后端手工管理功能

状态：done

## 设计

- 删除前端 Consul 注册菜单、页面和 API 客户端
- 删除 FastAPI `/api/consul/status`、`/api/consul/register`、`/api/consul/deregister` 管理接口
- 保留服务启动注册、心跳、注销和 Consul/Nacos 路由读取能力
- 保留 Consul SDK、服务注册模块和注册模式测试

## 测试用例

- 前端路由中不存在 Consul 管理入口
- FastAPI 不再挂载 `/api/consul/*` 管理路由
- FastAPI、注册模式和前端 lint/build 通过
- Consul 运行时注册代码仍可导入和测试

## 开发记录

- 删除 `test-platform-web` 的 Consul 菜单、页面和 API 客户端
- 删除 FastAPI Consul 手工管理路由和对应实现文件
- 保留 `app/registry_native.py`、Consul/Nacos SDK、启动注册和路由读取代码

## 本地回归

- FastAPI 导入成功
- FastAPI、注册模式测试 18 项通过
- 前端 `npm run lint` 通过
- 前端 `npm run build:prod -- --mode k8s` 通过
- 新镜像已部署到本机测试集群，认证访问 `/api/consul/status` 返回 404
- `testing-platform`、`dma-auto-worker`、`fix-gw-fixin` 仍各有 1 个 Consul passing 实例

## 测试环境验证

## 结果与遗留问题

- Consul 运行时注册能力继续保留
- 前端不再提供手工注册、注销和服务列表页面
