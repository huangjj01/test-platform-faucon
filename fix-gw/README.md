# fix-gw

状态：active  
用途：提供一次性 FIX 客户端的本地启动和测试入口  
适用范围：`fix-gw/`  
核对时间：2026-12-21  
唯一事实来源：`fix-gw/src/`、`fix-gw/tests/` 和 [源码导读](../docs/platform/test-platform/fix-gw-code-guide.md)

[源码导读：自动化编排与 FIX 通信](../docs/platform/test-platform/fix-gw-code-guide.md)

[设计及字段说明](../docs/platform/test-platform/fix-gw-design.md) · [完整用例](cases/case-demo.json)

在 fix-gw 目录内运行。需要可用的 FIX 测试会话。默认连接 127.0.0.1:5001，可通过 FIX_HOST、FIX_PORT、FIX_CLIENT_ID、FIX_SERVER_ID 覆盖。默认双方标识为 FIX-GW 和 FIX-SERVER。配置模板见 config/initiator.cfg。

```sh
python3 -m venv .venv
CFLAGS="-O0 -g0" CXXFLAGS="-O0 -g0 -std=c++17" .venv/bin/pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
.venv/bin/python src/main.py cases/case-demo.json --login-timeout 15 --timeout 5
```

登录后加载完整数组。时间单位为秒。标准输出逐行输出 JSON，包含请求、回报和结果。退出码 0 表示全部通过，1 表示用例失败，2 表示配置或会话异常。只在隔离环境使用，登录会重置序号，失败时不会自动撤单。
