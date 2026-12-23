# Kafka 压测 Job 镜像

镜像使用仓库内的 `vendor/benchmark-service` 源码构建，入口是其中新增的 `cmd/kafka-job` 批处理程序。Job 发送完有限次数的消息后退出，标准输出为一行 JSON 结果。

从 `test-platform-fastapi/bench` 目录构建：

```sh
docker build -f kafka/Dockerfile -t registry.example/test-platform/bench-kafka:local .
```

运行参数通过环境变量提供：

- `KAFKA_BROKERS`
- `KAFKA_TOPIC`
- `KAFKA_MESSAGE`
- `KAFKA_KEY`
- `KAFKA_HEADERS_JSON`
- `KAFKA_COUNT`
- `KAFKA_THREADS`
- `KAFKA_DELAY_MS`
- `KAFKA_DURATION_SECONDS`，仅在 `KAFKA_COUNT=0` 时使用
