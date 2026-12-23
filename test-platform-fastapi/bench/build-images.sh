#!/usr/bin/env bash
set -euo pipefail

# wrk2 当前携带的 LuaJIT 只支持 amd64。公司 amd64 构建机可以把
# PLATFORM 改成 linux/amd64，Apple Silicon 本机也使用这个目标构建。
PLATFORM="${PLATFORM:-linux/amd64}"
IMAGE_PREFIX="${IMAGE_PREFIX:-test-platform}"
TAG="${TAG:-local}"

if [[ "${PUSH:-0}" == "1" ]]; then
  OUTPUT=(--push)
else
  OUTPUT=(--load)
fi

docker buildx build \
  --platform "${PLATFORM}" \
  "${OUTPUT[@]}" \
  -f http/Dockerfile \
  -t "${IMAGE_PREFIX}/bench-http:${TAG}" \
  .

docker buildx build \
  --platform "${PLATFORM}" \
  "${OUTPUT[@]}" \
  -f kafka/Dockerfile \
  -t "${IMAGE_PREFIX}/bench-kafka:${TAG}" \
  .

echo "built ${IMAGE_PREFIX}/bench-http:${TAG}"
echo "built ${IMAGE_PREFIX}/bench-kafka:${TAG}"
