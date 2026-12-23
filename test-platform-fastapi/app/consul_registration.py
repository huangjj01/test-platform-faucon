"""Publish a process health check to the local cluster's Consul agent."""
from contextlib import contextmanager
import json
import logging
import os
from threading import Event, Thread
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


@contextmanager
def registration(name, healthy, port=None):
    address = os.getenv("CONSUL_HTTP_ADDR")
    if not address:
        yield
        return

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
