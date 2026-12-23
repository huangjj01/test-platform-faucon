# fix-server

状态：active  
用途：提供本地 FIX 模拟器的启动、测试和重启入口  
适用范围：`fix-server/`  
核对时间：2026-12-21  
唯一事实来源：`fix-server/src/`、`fix-server/tests/` 和 [模拟器设计](../docs/platform/test-platform/fix-server-design.md)

[模拟器设计](../docs/platform/test-platform/fix-server-design.md) · [本地 Kubernetes 部署](../README.md)

在 fix-server 目录内运行。配置模板见 config/acceptor.cfg。FIX_PORT 默认为 5001，FIX_SERVER_ID 默认为 FIX-SERVER，FIX_CLIENT_ID 默认为 FIX-GW。测试会话不启用认证或 TLS，仅在隔离环境使用。

```sh
python3 -m venv .venv
CFLAGS="-O0 -g0" CXXFLAGS="-O0 -g0 -std=c++17" .venv/bin/pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
.venv/bin/python src/main.py
```

每次登录清空内存订单。Ctrl+C 或 SIGTERM 关闭服务。镜像使用本地标签和 Never 拉取策略。重新构建同名镜像后执行以下命令让新 Pod 使用新版本。重启会中断已有测试。

```sh
kubectl --context docker-desktop -n dma-test rollout restart deployment/fix-server
kubectl --context docker-desktop -n dma-test logs deployment/fix-server
```
