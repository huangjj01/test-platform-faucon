FROM debian:bookworm-slim AS build

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libssl-dev zlib1g-dev ca-certificates \
        luajit libluajit-5.1-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY vendor/wrk2 /src/wrk2
RUN make -C /src/wrk2 USE_SYSTEM_LUAJIT=1 -j1

FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        bash ca-certificates libssl3 libluajit-5.1-2 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /src/wrk2/wrk /usr/local/bin/wrk2
COPY vendor/wrk2/src/wrk.lua /usr/local/share/wrk.lua
COPY http/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh /usr/local/bin/wrk2

ENTRYPOINT ["/entrypoint.sh"]
