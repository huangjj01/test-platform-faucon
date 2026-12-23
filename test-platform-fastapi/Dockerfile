FROM python:3.11-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUNBUFFERED=1 RUN_ENV=k8s INFRA_MODE=standalone ENABLE_SCHEDULERS=false
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
