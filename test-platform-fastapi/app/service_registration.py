"""Register a process in Consul or Nacos and keep its health updated."""
from contextlib import contextmanager
import json
import logging
import os
from threading import Event, Thread
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def registry_mode():
    return (os.getenv("SERVICE_REGISTRY") or "none").strip().lower()


def require_registry_config():
    mode = registry_mode()
    if mode in ("", "none"):
        return
    if mode == "consul" and not os.getenv("CONSUL_HTTP_ADDR"):
        raise RuntimeError("SERVICE_REGISTRY=consul requires CONSUL_HTTP_ADDR")
    if mode == "nacos":
        if not (os.getenv("NACOS_SERVER") or os.getenv("REGISTRY_SERVER")):
            raise RuntimeError("SERVICE_REGISTRY=nacos requires NACOS_SERVER")
        if not os.getenv("POD_NAME") or not os.getenv("POD_IP"):
            raise RuntimeError("SERVICE_REGISTRY=nacos requires POD_NAME and POD_IP")
    if mode not in ("consul", "nacos", "none"):
        raise RuntimeError(f"unsupported SERVICE_REGISTRY {mode}")


@contextmanager
def registration(name, healthy, port=None):
    mode = registry_mode()
    if mode in ("", "none"):
        if os.getenv("CONSUL_HTTP_ADDR") and not os.getenv("SERVICE_REGISTRY"):
            mode = "consul"
        else:
            yield
            return
    if mode == "nacos":
        with _nacos_registration(name, healthy, port):
            yield
        return
    with _consul_registration(name, healthy, port):
        yield


@contextmanager
def _consul_registration(name, healthy, port=None):
    address = os.getenv("CONSUL_HTTP_ADDR")
    if not address:
        raise RuntimeError("CONSUL_HTTP_ADDR is required")
    instance = f"{name}-{os.environ['POD_NAME']}"
    check = quote(f"service:{instance}", safe="")
    headers = {"Content-Type": "application/json"}
    if os.getenv("CONSUL_HTTP_TOKEN"):
        headers["X-Consul-Token"] = os.environ["CONSUL_HTTP_TOKEN"]

    def put(path, payload=None):
        body = None if payload is None else json.dumps(payload).encode()
        with urlopen(Request(address.rstrip("/") + "/v1/agent/" + path,
                             data=body, headers=headers, method="PUT"), timeout=3):
            pass

    definition = {
        "Name": name, "ID": instance, "Address": os.environ["POD_IP"],
        "Check": {"TTL": "30s", "DeregisterCriticalServiceAfter": "5m"},
    }
    if port is not None:
        definition["Port"] = port
    stopped = Event()

    def refresh():
        registered = False
        while not stopped.is_set():
            try:
                if not registered:
                    put("service/register", definition)
                    registered = True
                    logger.info("Registered %s in Consul", instance)
                put(f"check/update/{check}", {"Status": "passing" if healthy() else "critical"})
            except OSError as exc:
                if isinstance(exc, HTTPError) and exc.code in (404, 500):
                    registered = False
                logger.warning("Consul update failed for %s: %s", instance, exc)
            stopped.wait(5)

    worker = Thread(target=refresh, daemon=True)
    worker.start()
    try:
        yield
    finally:
        stopped.set()
        worker.join()
        try:
            put("service/deregister/" + quote(instance, safe=""))
        except OSError as exc:
            logger.warning("Consul deregistration failed for %s: %s", instance, exc)


@contextmanager
def _nacos_registration(name, healthy, port=None):
    from app.common.nacos_sdk import NacosClient

    client = NacosClient()
    address = os.environ["POD_IP"]
    service_port = int(port or 0)
    stopped = Event()

    def refresh():
        registered = False
        while not stopped.is_set():
            try:
                if not registered:
                    client.register(name, address, service_port, healthy=healthy())
                    registered = True
                    logger.info("Registered %s in Nacos", name)
                if healthy():
                    client.beat(name, address, service_port)
                else:
                    client.register(name, address, service_port, healthy=False)
            except Exception as exc:
                registered = False
                logger.warning("Nacos update failed for %s: %s", name, exc)
            stopped.wait(5)

    worker = Thread(target=refresh, daemon=True)
    worker.start()
    try:
        yield
    finally:
        stopped.set()
        worker.join()
        try:
            client.deregister(name, address, service_port)
        except Exception as exc:
            logger.warning("Nacos deregistration failed for %s: %s", name, exc)
