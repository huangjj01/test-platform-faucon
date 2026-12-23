# DMA 自动化测试

状态：active  
用途：提供项目入口和本地 FIX 模拟器的最短运行路径  
适用范围：仓库根目录  
核对时间：2026-12-21  
唯一事实来源：根目录部署清单和 [文档索引](docs/platform/README.md)

[源码导读：自动化编排与 FIX 通信](docs/platform/test-platform/fix-gw-code-guide.md)

[平台文档索引](docs/platform/README.md) · [总体架构](test-platform.md) · [客户端](fix-gw/README.md) · [服务端](fix-server/README.md)

两个子项目各自构建，通过 FIX 4.4 TCP 通信。以下命令从仓库根目录执行，使用本机 Docker Desktop 和它的 Kubernetes 集群。首次编译 QuickFIX 需要数分钟。

## 部署本地模拟器

```sh
docker build -t fix-server:dev fix-server
kubectl --context docker-desktop apply -f fix-server/deploy/k8s/
kubectl --context docker-desktop -n dma-test rollout status deployment/fix-server
docker build -t fix-gw:dev fix-gw
```

## 重新跑一次用例

保留第一个终端的端口转发，结束后按 Ctrl+C 停止转发。服务端会继续运行。

```sh
kubectl --context docker-desktop -n dma-test port-forward svc/fix-server 15341:5001
```

在第二个终端执行以下任一命令。容器只读挂载 [JSON 用例](fix-gw/cases/case-demo.json)，修改用例后无需重新构建。

```sh
docker run --rm -e FIX_HOST=host.docker.internal -e FIX_PORT=15341 \
  -v "$PWD/fix-gw/cases:/cases:ro" fix-gw:dev /cases/case-demo.json

# 或使用本机已经安装 QuickFIX 的开发环境
FIX_PORT=15341 .venv/bin/python fix-gw/src/main.py
```

预期末行是 `{"total": 1, "passed": 1, "failed": 0}`。同一会话一次只运行一个客户端。若要纯本机运行，另开终端启动 `.venv/bin/python fix-server/src/main.py`，客户端省略 FIX_PORT，使用默认端口 5001。
