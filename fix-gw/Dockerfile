FROM python:3.11-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends g++
COPY requirements.txt .
RUN CFLAGS="-O1 -g0" CXXFLAGS="-O1 -g0 -std=c++17" pip wheel -r requirements.txt -w /wheels
FROM python:3.11-slim
COPY --from=build /wheels /wheels
RUN pip install --no-index /wheels/*.whl
WORKDIR /app
COPY src/ ./src/
COPY config/ ./config/
COPY cases/ ./cases/
USER 65532
ENTRYPOINT ["python","-u","src/main.py"]
