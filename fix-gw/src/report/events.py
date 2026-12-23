# 测试事件输出。每行一个 JSON，立即刷新，方便一次性容器的调用者逐行收集。

import json

def log(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)
