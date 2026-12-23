#!/bin/bash
# wrk2 作业容器的入口。参数全部来自环境变量，由 app/benchmark/engines/wrk2.py 写入。
# 这里再校验一遍，避免镜像被单独运行时把不可信的值拼进命令。
# 非 GET 或带 body 时生成一段 lua，wrk2 用它设置方法和请求体。
set -euo pipefail

url="${TARGET_URL:-}"
if [[ ! "$url" =~ ^https?://[^[:space:]\;\|\&\$\`\(\)]+$ ]]; then
  echo "TARGET_URL must be a single http(s) URL" >&2
  exit 2
fi

threads="${THREADS:-2}"
connections="${CONNECTIONS:-10}"
duration="${DURATION:-10s}"
qps="${QPS:-}"
method="${HTTP_METHOD:-GET}"
method="${method^^}"

if [[ ! "$threads" =~ ^[0-9]+$ ]] || [[ ! "$connections" =~ ^[0-9]+$ ]]; then
  echo "THREADS and CONNECTIONS must be integers" >&2
  exit 2
fi
if [[ ! "$duration" =~ ^[0-9]+[smh]?$ ]]; then
  echo "DURATION must look like 30s, 1m, or 1h" >&2
  exit 2
fi
if [[ -n "$qps" && ! "$qps" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
  echo "QPS must be a number" >&2
  exit 2
fi
if [[ ! "$method" =~ ^(GET|POST|PUT|PATCH|DELETE|HEAD)$ ]]; then
  echo "HTTP_METHOD is not allowed" >&2
  exit 2
fi

args=(-t "$threads" -c "$connections" -d "$duration" --latency)
args+=(-H "X-Test-Platform-Source: benchmark")
if [[ -n "$qps" ]]; then
  args+=(-R "$qps")
fi

if [[ -n "${HEADERS:-}" ]]; then
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" ]] && continue
    if [[ "$line" != *:* ]]; then
      echo "invalid header: $line" >&2
      exit 2
    fi
    args+=(-H "$line")
  done <<< "$HEADERS"
fi

if [[ "$method" != "GET" || -n "${BODY:-}" ]]; then
  cat > /tmp/request.lua <<'LUA'
wrk.method = os.getenv("HTTP_METHOD") or "GET"
local body = os.getenv("BODY") or ""
if body ~= "" then
  wrk.body = body
  if wrk.headers["Content-Type"] == nil then
    wrk.headers["Content-Type"] = "application/json"
  end
end
LUA
  args+=(-s /tmp/request.lua)
fi

exec /usr/local/bin/wrk2 "${args[@]}" "$url"
