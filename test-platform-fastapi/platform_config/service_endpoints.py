"""External addresses used by the slim test platform.

Defaults point at localhost. Production injects real values via env.

这里集中放"外部依赖地址 + 压测作业参数"，全部来自环境变量，空字符串视为未设置。
主要消费方：
- app/common/discovery.py、app/benchmark/docker_scale.py：BENCH_*_SERVICE / IMAGE / PORT
- app/benchmark/job_runner.py：BENCH_HTTP_IMAGE、BENCH_JOB_*（HTTP 压测作业容器）
- settings.REQUESTS_VERIFY：所有 requests 调用是否校验证书
"""

import os


def _env(key, default):
    """与 os.environ.get 的区别：空字符串也回落到 default。"""
    val = os.environ.get(key)
    return val if val not in (None, '') else default


CONSUL_PRIMARY = _env('CONSUL_PRIMARY_HOST', '127.0.0.1:8500')
# 服务发现时查询的数据中心，见 ConsulClient.list_healthy_addresses。
CONSUL_DC_CORE = _env('CONSUL_DC_CORE', 'dc1')

REDIS_HOST = _env('REDIS_HOST', '127.0.0.1')
REDIS_PORT = int(_env('REDIS_PORT', '6379'))

# 压测 Agent 在 Consul 中的服务名。'benchamark-service' 是沿用的历史服务名，
# 改拼写必须同步修改 Agent 侧的注册名，否则服务发现查不到。
BENCH_HTTP_SERVICE = _env('BENCH_HTTP_SERVICE', 'benchamark-service')
BENCH_KAFKA_SERVICE = _env('BENCH_KAFKA_SERVICE', 'pre-benchmark-service-go')
BENCH_LOCUST_SERVICE = _env('BENCH_LOCUST_SERVICE', 'locust-service')

# 压测容器镜像。HTTP 镜像本地不存在时会用 bench/http 自动构建；
# Kafka / Locust 镜像未配置时 /benchmark/expansion 会直接报错。
BENCH_HTTP_IMAGE = _env('BENCH_HTTP_IMAGE', 'test-platform/bench-http:local')
BENCH_KAFKA_IMAGE = _env('BENCH_KAFKA_IMAGE', '')
BENCH_LOCUST_IMAGE = _env('BENCH_LOCUST_IMAGE', '')
BENCH_KAFKA_BROKERS = _env('BENCH_KAFKA_BROKERS', '')
BENCH_KAFKA_TIMEOUT_SECONDS = int(_env('BENCH_KAFKA_TIMEOUT_SECONDS', '300'))

# 压测执行方式。auto 在 Kubernetes Pod 中使用 Job，本地优先使用 Docker SDK。
BENCH_EXECUTOR = _env('BENCH_EXECUTOR', 'auto').lower()

# Kubernetes Job 的目标命名空间和 API 上下文。Pod 内使用 in-cluster config，
# 本地或跨集群调用时可通过 KUBECONFIG 与 BENCH_K8S_CONTEXT 指定 kubeconfig。
BENCH_K8S_NAMESPACE = _env('BENCH_K8S_NAMESPACE', 'test-platform')

# Agent 容器内监听端口，需与 app/benchmark/*_agent.py 中写死的端口保持一致。
BENCH_HTTP_PORT = int(_env('BENCH_HTTP_PORT', '8112'))
BENCH_KAFKA_PORT = int(_env('BENCH_KAFKA_PORT', '8080'))
BENCH_LOCUST_PORT = int(_env('BENCH_LOCUST_PORT', '8113'))

# 压测容器加入的 Docker 网络（为空则用默认 bridge）。
BENCH_DOCKER_NETWORK = _env('BENCH_DOCKER_NETWORK', '')
# 平台访问常驻 Agent 容器时使用的宿主机 IP（配合端口映射）。
BENCH_DOCKER_HOST_IP = _env('BENCH_DOCKER_HOST_IP', '127.0.0.1')
# HTTP 压测作业容器的资源上限，防止单次压测拖垮宿主机。
BENCH_JOB_MEM_LIMIT = _env('BENCH_JOB_MEM_LIMIT', '512m')
BENCH_JOB_CPUS = _env('BENCH_JOB_CPUS', '2')
# 等待作业容器退出的超时 = 压测时长 + 该余量（秒），覆盖镜像启动和结果输出时间。
BENCH_JOB_TIMEOUT_PAD = int(_env('BENCH_JOB_TIMEOUT_PAD', '30'))

# UI 自动化作业。镜像本地不存在时用 bench/ui 构建。浏览器只活在这个容器里。
UI_PLAYWRIGHT_IMAGE = _env('UI_PLAYWRIGHT_IMAGE', 'test-platform/ui-playwright:local')
UI_JOB_MEM_LIMIT = _env('UI_JOB_MEM_LIMIT', '1g')
UI_JOB_CPUS = _env('UI_JOB_CPUS', '1')
UI_JOB_SHM_SIZE = _env('UI_JOB_SHM_SIZE', '1g')
UI_ARTIFACT_TTL_DAYS = int(_env('UI_ARTIFACT_TTL_DAYS', '7'))
UI_MAX_CONCURRENT = int(_env('UI_MAX_CONCURRENT', '2'))

REQUESTS_VERIFY = _env('REQUESTS_VERIFY', 'false').lower() in ('1', 'true', 'yes')
