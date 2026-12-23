"""单实例串行执行。发送状态不明或进程中断的任务不自动重新下单。"""
import json
import os
import time
from uuid import uuid4

os.environ.setdefault("INFRA_MODE", "standalone")

from sqlalchemy import select, update
from .db import Session, Run
from .assertion import check
from .orders import build
from .route import route, require_ready
from app.service_registration import registration, require_registry_config


class Kafka:
    def __init__(self, target=None):
        from confluent_kafka import Consumer, Producer, TopicPartition
        self.target = target or route()
        config = {"bootstrap.servers": self.target["bootstrap"]}
        self.session = self.target["session"]
        self.prefix = self.target["prefix"]
        self.producer = Producer({**config, "enable.idempotence": True, "message.timeout.ms": 5000})
        self.consumer = Consumer({**config, "group.id": "dma-test-platform", "enable.auto.commit": False})
        # 独立消费游标从启动时的高水位开始，订阅完成后才允许发送第一单。
        topic = self.target["report_topic"]
        info = self.consumer.list_topics(timeout=10).topics[topic]
        parts = []
        for pid in info.partitions:
            _, high = self.consumer.get_watermark_offsets(TopicPartition(topic, pid), timeout=10)
            parts.append(TopicPartition(topic, pid, high))
        self.consumer.assign(parts)

    def send(self, envelope):
        errors = []
        self.producer.produce(self.target["request_topic"], key=envelope["order_key"],
                              value=json.dumps(envelope), on_delivery=lambda e, m: errors.append(e))
        if self.producer.flush(6) or not errors or errors[0]:
            raise RuntimeError("Kafka delivery uncertain")

    def receive(self, sent, deadline=None):
        end = deadline if deadline is not None else time.monotonic() + 10
        while time.monotonic() < end:
            msg = self.consumer.poll(0.2)
            if msg is None:
                continue
            if msg.error():
                raise RuntimeError(str(msg.error()))
            event = json.loads(msg.value())
            if all(event.get(k) == sent[k] for k in ("session_id", "request_id", "order_key")):
                return event["tags"]
        raise TimeoutError("No matching execution report")


def execute(case, bus):
    order, variables, trace = {}, {}, []
    key = uuid4().hex
    for step in case["data"]:
        record = {"sequence": step["sequence"], "action": step["action"]}
        trace.append(record)
        start = time.monotonic()
        try:
            if step["action"] == "assert":
                expected = step["expect"] if isinstance(bus, Kafka) and bus.prefix == "fixin" else {"11": "$request", **step["expect"]}
                if isinstance(bus, Kafka) and bus.prefix == "fixin":
                    deadline = time.monotonic() + 30
                    while True:
                        actual = bus.receive(sent, deadline)
                        record["received"] = actual
                        try:
                            check(actual, expected, variables)
                            break
                        except AssertionError as exc:
                            if actual.get("35") in ("3", "9", "j") or actual.get("150") == "8":
                                raise AssertionError(f"{exc}. FIX {actual.get('35')}: {actual.get('58', '')}")
                            if actual.get("150") not in ("0", "A", "1", "2", "F", "6"):
                                raise
                            record.setdefault("intermediate", []).append(actual)
                else:
                    actual = bus.receive(sent)
                    record["received"] = actual
                    check(actual, expected, variables)
                variables.setdefault("$order", actual.get("37"))
                if (actual["35"] == "9" or actual.get("150") == "8") and step is not case["data"][-1]:
                    raise AssertionError("Cannot continue after rejection")
            else:
                sent = dict(request_id=uuid4().hex, order_key=key, source="test-platform",
                            session_id=bus.session, tags=build(step, order, variables, case.get("target")))
                sent["expires_at"] = time.time() + 10
                record["sent"] = sent
                bus.send(sent)
        except (AssertionError, TimeoutError) as exc:
            record["error"] = str(exc)
            return dict(case_id=case["id"], passed=False, steps=trace)
        finally:
            record["elapsed_ms"] = round((time.monotonic() - start) * 1000, 2)
    return dict(case_id=case["id"], passed=True, steps=trace)


def once(bus):
    with Session.begin() as db:
        run = db.scalar(select(Run).where(Run.state == "QUEUED").order_by(Run.id).limit(1))
        if not run or not db.execute(update(Run).where(Run.id == run.id, Run.state == "QUEUED")
                                     .values(state="RUNNING")).rowcount:
            return False
    results = []
    try:
        for case in run.snapshot:
            if isinstance(bus, Kafka):
                target = case.get("target", {"prefix": "dma", "session": "DMA01"})
                if (target["prefix"], target["session"]) != (bus.prefix, bus.session):
                    raise ValueError("任务的执行环境与当前 Worker 不匹配，请重新提交")
                for field in ("bootstrap", "request_topic", "report_topic"):
                    if field in target and target[field] != bus.target[field]:
                        raise ValueError("任务 Kafka 配置与 Worker 不一致，请重新提交")
                require_ready(target)
            results.append(execute(case, bus))
            with Session.begin() as db:
                db.get(Run, run.id).results = results
        status = "PASSED" if all(x["passed"] for x in results) else "FAILED"
    except Exception as exc:
        status = "ERROR"
        results.append({"error": type(exc).__name__, "message": str(exc)[:256]})
    with Session.begin() as db:
        db.execute(update(Run).where(Run.id == run.id).values(state=status, results=results))
    return True


if __name__ == "__main__":
    if os.getenv("DMA_ENABLED") != "1":
        raise SystemExit("DMA_ENABLED must be set explicitly")
    require_registry_config()
    bus = None
    try:
        with registration("dma-auto-worker", lambda: True):
            while True:
                try:
                    target = route()
                    if bus is None or target != bus.target:
                        replacement = Kafka(target)
                        if bus is not None:
                            bus.consumer.close()
                        bus = replacement
                except (OSError, ValueError, KeyError) as exc:
                    print(f"Cannot load DMA route: {exc}", flush=True)
                    time.sleep(3)
                    continue
                if not once(bus):
                    time.sleep(1)
    finally:
        if bus is not None:
            bus.consumer.close()
