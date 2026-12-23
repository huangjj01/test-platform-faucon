# 集群 DMA 自动化

状态：active  
用途：说明本地集群 DMA 的数据路径、重建和冒烟验证  
适用范围：`cluster/` 和 `dma-test` 命名空间  
核对时间：2026-12-21  
唯一事实来源：`cluster/`、DMA 部署清单和 `docs/platform/test-platform/fastapi-migration-handoff.md`

后续任务和当前进度以 [接管说明](../docs/platform/test-platform/fastapi-migration-handoff.md) 为准。

Vue 的 DMA 自动化菜单提供单条执行、勾选批量、执行记录。用例保存后点击执行，默认跳转该任务，展示提交时的快照、请求、实际回报和耗时。任务列表仅显示本人最近 100 条。任务级异常时请核对网关日志，避免重复提交。

## 数据路径

FastAPI 将步骤快照写入 MySQL dma_run。独立 dma-auto-worker 领取 QUEUED 任务，按顺序生成带 request_id、order_key、session_id、tags 的请求。外部 FIX 路由的地址和身份从本地未提交的清单注入。模拟路由使用 `dma.order.request` / `dma.order.report` 和 `fix-gw-service`，当前副本为 0。登录事件与非法请求分别发往 dma.gateway.event 和 dma.order.dlq。

Redis AOF 存储活动订单、请求处理标记、关联索引和待发布队列。两端使用独立 FileStore PVC 保存协议序号与历史消息。不要单边清除存储。当前是本地单节点测试环境，Kafka、Redis 只提供集群内部服务。每个会话只允许一个网关进程。发送不确定时需人工核对，不能保证端到端恰好一次。Worker 中断时未完成任务不会自动重新下单。

## 本机重建

在 docker-desktop 上准备 dma-test 命名空间、redis:7-alpine、apache/kafka:3.9.1，平台命名空间沿用现有配置。以下顺序假设原 FastAPI MySQL 迁移已完成。在 DMA 工程根目录运行。

~~~sh
kubectl apply -f cluster/infra.json
kubectl -n dma-test rollout status deploy/kafka
sh cluster/topics.sh
docker build -t dma-acceptor:v1 -f fix-server/Dockerfile.cluster fix-server
docker build -t fix-gw-service:registry-v1 -f fix-gw-service/Dockerfile.cluster fix-gw-service
kubectl apply -f fix-gw-service/fixin.example.yaml
docker build -t test-platform-fastapi:fastapi-only ./test-platform-fastapi
kubectl apply -f ./test-platform-fastapi/deploy/dma-auto-worker.yaml
kubectl apply -f ./test-platform-fastapi/deploy/fastapi.yaml
~~~

同标签重建时需滚动重启对应服务。外部 FIX 网关的 LOGON 状态以本地配置的目标为准。仅在本地模拟器运行 cluster/smoke.py，该脚本直接在 Worker 容器内发送六步订单。

~~~sh
kubectl -n test-platform exec -i deploy/dma-auto-worker -- python - < cluster/smoke.py
~~~

当前版本支持单订单串行。能转发成交事件，模拟器尚未主动撮合。成交、跨日重置、网络丢包重发未做专项验收。无用户身份的联调记录使用内部 owner=-1，前台不显示。
