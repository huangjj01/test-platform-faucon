import os
import tempfile
import unittest
import json
from pathlib import Path

tmp = tempfile.TemporaryDirectory()
os.environ.update(RUN_ENV="local", INFRA_MODE="standalone", TP_SQLITE=tmp.name + "/test.db", DMA_ENABLED="1")
from app.main import app
from app.dma.worker import once
from app.dma.db import engine
from django.core.management import call_command
from django.contrib.auth.models import User
from fastapi.testclient import TestClient
from alembic import command
from alembic.config import Config


def setUpModule():
    if engine.url.database != os.environ["TP_SQLITE"]:
        raise RuntimeError("Test requires isolated SQLite")
    call_command("migrate", verbosity=0)
    command.upgrade(Config("alembic.ini"), "head")
    User.objects.create_superuser("tester", password="test-only")


class Bus:
    session = "TEST"

    def send(self, sent):
        self.last = sent

    def receive(self, sent):
        assert self.last == sent
        tags = sent["tags"]
        kind = tags["35"]
        return {**tags, "35":"8","37":"O","17":"E","150":{"D":"0","G":"5","F":"4"}[kind],
                "39":"4" if kind=="F" else "0","14":"0","6":"0","44":tags.get("44","10.25"),
                "151":"0" if kind=="F" else tags["38"]}


class HTTP(unittest.TestCase):
    def setUp(self):
        self.c = TestClient(app)

    def login(self):
        r = self.c.post("/api/user/login",json={"username":"tester","password":"test-only"})
        self.assertEqual(r.status_code,200,r.text)

    def test_auth(self):
        self.assertEqual(self.c.get("/api/user/info").status_code,401)
        self.login()
        for path in ["/api/user/info","/api/getApiCaseList","/api/ui/projects","/api/mock/getMockApiInfo","/benchmark/getBenchType"]:
            r=self.c.get(path)
            self.assertEqual(r.status_code,200,(path,r.text[:160]))
        self.assertEqual(self.c.post("/api/user/logout").status_code,200)
        self.assertEqual(self.c.get("/api/user/info").status_code,401)

    def test_public(self):
        for path in ["/", "/health","/prometheus","/metrics","/openapi.json"]:
            self.assertEqual(self.c.get(path).status_code,200)
        self.assertEqual(self.c.get("/pfa/unconfigured").status_code,404)

    def test_dma(self):
        self.login()
        case=json.loads(Path("tests/case-demo.json").read_text())[0]
        case["data"].reverse()
        row=self.c.post("/api/dma/cases",json=case).json()["data"]
        self.assertEqual(row["data"][0]["sequence"],1)
        key=row["id"]
        run=self.c.post("/api/dma/runs",json={"case_ids":[key]}).json()["data"]["run_id"]
        path=f"/api/dma/cases/{key}"
        self.assertEqual(self.c.put(path,json=row).status_code,200)
        self.assertEqual(self.c.put(path,json=row).status_code,409)
        self.assertTrue(once(Bus()))
        data=self.c.get(f"/api/dma/runs/{run}").json()["data"]
        self.assertEqual(data["snapshot"][0]["version"],1)
        self.assertEqual(data["state"],"PASSED",data)
        self.assertEqual(self.c.delete(path).status_code,200)
