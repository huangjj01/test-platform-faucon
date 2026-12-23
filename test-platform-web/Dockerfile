# 本地 k8s：复用已有 test-platform:local（含 Python），避免再拉 nginx 镜像
# 构建步骤：
#   NODE_OPTIONS=--openssl-legacy-provider npm run build:prod -- --mode k8s
#   docker build -t test-platform-web:local .

FROM test-platform:local

WORKDIR /srv
COPY dist /usr/share/nginx/html
COPY serve.py /srv/serve.py

ENV STATIC_ROOT=/usr/share/nginx/html
ENV BACKEND_URL=http://test-platform-fastapi.test-platform.svc.cluster.local:8000
ENV PORT=80

EXPOSE 80

CMD ["python", "/srv/serve.py"]
