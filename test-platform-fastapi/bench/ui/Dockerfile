FROM mcr.microsoft.com/playwright/python:v1.55.0-noble

WORKDIR /opt/ui-worker
COPY app/ui_auto/interpreter.py /opt/ui-worker/interpreter.py
COPY bench/ui/session.py bench/ui/worker.py /opt/ui-worker/
ENTRYPOINT ["python", "/opt/ui-worker/worker.py"]
