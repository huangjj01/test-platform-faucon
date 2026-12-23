# 集群压测改为 Kubernetes Job

状态：done  
目标：让 HTTP/wrk2 压测在 Kubernetes、EKS 和 Rainbond 的 Kubernetes 集群中以 Job 运行，避免 FastAPI Pod 依赖本地 Docker Socket。  
范围：FastAPI 压测执行器、wrk2 和 Kafka 压测源码及镜像构建、集群部署配置、回归测试。  
验收条件：

- `RUN_ENV=k8s` 或显式 `BENCH_EXECUTOR=kubernetes` 时，API 只调用 Kubernetes API 创建 Job，不调用 Docker SDK。
- Job 使用仓库内的 wrk2 源码构建出的镜像，执行结果和日志回写 `BenchmarkTesting`。
- Kafka Job 使用仓库内 `benchmark-service` 的 Kafka 生产逻辑，完成后自动退出并回写结果。
- 停止或完成压测时，Job 可删除或按 TTL 清理。
- 同一套配置可用于自建 Kubernetes、EKS 和 Rainbond。差异只通过 kubeconfig、命名空间、镜像仓库和 ServiceAccount 配置表达。
- 本地环境继续支持 Docker SDK 和进程内降级执行。

## 设计

执行器模式为 `auto`、`kubernetes`、`docker`、`local`。`auto` 在 Kubernetes Pod 中选择 `kubernetes`，本地选择 Docker SDK，Docker 不可用时再走本地 HTTP 循环。

Kubernetes 执行器创建一个 `batch/v1 Job`。Job 使用 `BENCH_HTTP_IMAGE`，环境变量沿用 wrk2 引擎的参数约定。FastAPI 通过 Job 状态和 Pod 日志收集结果，继续使用现有 wrk2 输出解析器。Job 名称由 run_id 派生，标签包含用例名和 run_id，便于停止、排障和清理。

Rainbond 不需要单独的运行分支。只要组件 Pod 能访问当前集群 API，并绑定可创建、读取、删除 Job 和读取 Pod 日志的 ServiceAccount，使用与 Kubernetes/EKS 相同的执行器。

Kafka Job 镜像从 `bench/vendor/benchmark-service` 构建。批处理入口只依赖 Kafka Broker、Topic、消息、线程数、次数和延迟等环境变量，不启动常驻 HTTP Agent，也不要求 Job 暴露 Service。

## 测试用例

1. 生成的 Job manifest 包含镜像、环境变量、标签、TTL、active deadline 和 `restartPolicy=Never`。
2. 未设置 ServiceAccount 时不写入 `serviceAccountName`，设置后正确写入。
3. Job 执行器调用 Kubernetes API，不调用 Docker SDK。
4. Job 成功时读取 Pod 日志并解析 wrk2 指标，状态写为 `finished`。
5. Job 失败、超时或 API 异常时，状态写为 `failed`，保留错误信息。
6. 停止正在运行的 Job 时调用 Kubernetes 删除接口。
7. 本地 `RUN_ENV=local` 的旧 Docker/本地降级路径保持可用。
8. Kafka Job 使用批处理入口，有限次数发送完成后退出并输出 JSON 结果。
9. Kafka Job 缺少 Broker 配置时快速失败，不创建常驻 Agent。

## 开发记录

- 已将 wrk2 固定版本 `44a94c17d8e6a0bac8559b53da76848e430cb7a7` 纳入 `test-platform-fastapi/bench/vendor/wrk2`。
- 已修改 wrk2 镜像构建文件，完全使用仓库内源码。为兼容 Apple Silicon，本地构建使用 Debian 系统 LuaJIT，默认 `wrk.lua` 随镜像运行时加载。修复了 wrk2 在 arm64 上的参数解析类型问题，并移除仅 x86 可用的直连 intrinsics 依赖。
- 已导入 `huangjj01/benchmark-service`，版本为 `81c3752b73837059d49e614beba70f60496f70ad`，并完成 Kafka 批处理入口和 Job 调度接入。
- 已新增 `test-platform-fastapi/bench/build-images.sh`，统一构建 HTTP/wrk2 和 Kafka 自建镜像，可通过 `PUSH=1` 推送到公司镜像仓库。

## 本地回归

```bash
cd /Users/hyw/faucon/test-platform-faucon/test-platform-fastapi
/tmp/tp-fastapi-env/bin/python -m unittest tests.test_kubernetes_jobs
/tmp/tp-fastapi-env/bin/python -m unittest tests.test_fastapi_only_native tests.test_consul_registration tests.test_registry_modes
```

结果：6 个 Kubernetes Job 用例、5 个 Kafka Job 用例和 18 个原有 FastAPI/Consul 用例通过。Go Kafka 批处理入口 `go test ./cmd/kafka-job` 通过，Kafka 自建镜像已在本机成功构建。wrk2 HTTP 镜像已在 Apple Silicon 上原生构建并以 1 QPS、1 秒完成自检。

## 测试环境验证

已在 `docker-desktop` 完成短时 wrk2 Job 验证。验证用例使用平台 Mock 接口，设置为 1 线程、1 连接、1 QPS、5 秒，Job 和 Pod 均使用 `benchmark-runner`，平台结果为 `finished`。公司测试环境仍需提供镜像仓库后，按相同参数推送镜像并重复验证。

## 结果与遗留问题

Kafka 源码和批处理入口已导入。`docker-desktop` 的 HTTP Job 流程已通过。公司测试环境上线前还需要推送 HTTP 和 Kafka 镜像，配置 Kafka Broker 地址，应用 RBAC 清单并执行一次短时 Job 验证。
