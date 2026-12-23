"""DMA 用例和任务。Session 认证与原平台一致，任务快照与当前用例独立。"""
import os
from redis.exceptions import RedisError

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update

from app.config import settings
from .db import Case, Run, Session
from .plan import normalize
from .route import route, require_ready
from .orders import build
from app.native_auth import current_user

router = APIRouter(prefix="/api/dma", tags=["DMA"])


def actor(request: Request):
    if os.getenv("DMA_STORAGE", "1") != "1":
        raise HTTPException(503, "DMA storage not configured")
    origin = request.headers.get("origin")
    if origin and origin.rstrip('/') not in [x.rstrip('/') for x in settings.cors_origins.split(',')]:
        raise HTTPException(403, "Origin denied")
    user = current_user(request)
    if user.get('role') not in ('admin', 'tester'):
        raise HTTPException(403, "Tester role required")
    return user['id']


class Definition(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    data: list[dict] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def ordered(self):
        try:
            self.data = normalize([self.model_dump()])[0]["data"]
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f"Invalid step: {exc}") from exc
        return self


class Revision(Definition):
    version: int = Field(ge=1)


class Batch(BaseModel):
    case_ids: list[int] = Field(min_length=1, max_length=100)


def snapshot(row):
    return dict(id=row.id, version=row.version, name=row.name, data=row.data)


def lookup(db, model, key, owner):
    row = db.get(model, key)
    if row is None or row.owner != owner:
        raise HTTPException(404, "Not found")
    return row


@router.get("/cases")
def cases(owner=Depends(actor)):
    with Session() as db:
        rows = db.scalars(select(Case).where(Case.owner == owner).order_by(Case.id))
        return dict(code=200, data=[snapshot(row) for row in rows])


@router.post("/cases")
def create(case: Definition, owner=Depends(actor)):
    with Session.begin() as db:
        row = Case(owner=owner, version=1, **case.model_dump())
        db.add(row)
        db.flush()
        return dict(code=200, data=snapshot(row))


@router.put("/cases/{key}")
def edit(key: int, case: Revision, owner=Depends(actor)):
    with Session.begin() as db:
        result = db.execute(update(Case).where(Case.id == key, Case.owner == owner,
                            Case.version == case.version).values(name=case.name, data=case.data,
                                                                  version=case.version + 1))
        if not result.rowcount:
            raise HTTPException(409, "Version conflict or missing case")
        return dict(code=200, data=snapshot(db.get(Case, key)))


@router.delete("/cases/{key}")
def remove(key: int, owner=Depends(actor)):
    with Session.begin() as db:
        db.delete(lookup(db, Case, key, owner))
    return dict(code=200)


@router.post("/runs", status_code=202)
def submit(batch: Batch, owner=Depends(actor)):
    if os.getenv("DMA_ENABLED") != "1":
        raise HTTPException(503, "DMA worker disabled")
    with Session.begin() as db:
        plan = [snapshot(lookup(db, Case, key, owner)) for key in batch.case_ids]
        try:
            target = route()
        except (OSError, ValueError, KeyError) as exc:
            raise HTTPException(503, "无法读取 DMA Kafka 路由配置") from exc
        if target["prefix"] == "fixin":
            for case in plan:
                order, variables = {}, {}
                for step in case["data"]:
                    action = step["action"]
                    if action == "replace":
                        raise HTTPException(422, "FixIn 不支持改单")
                    if action != "assert":
                        tags = build(step, order, variables, target)
                        required = {"1", "15", "207", "9102", "9107", "9111"} if action == "place" else {"1"}
                        missing = required - tags.keys()
                        if missing:
                            raise HTTPException(422, f"FixIn 缺少 Tag {', '.join(sorted(missing))}")
        if not settings.IS_LOCAL or os.getenv("DMA_TOPIC_PREFIX"):
            try:
                require_ready(target)
            except (ValueError, RedisError) as exc:
                raise HTTPException(503, str(exc) if isinstance(exc, ValueError)
                                    else "无法核对订单消费状态") from exc
        for case in plan:
            case["target"] = target
        run = Run(owner=owner, state="QUEUED", snapshot=plan, results=[])
        db.add(run)
        db.flush()
        return dict(code=200, data={"run_id": run.id})


@router.get("/runs/{key}")
def result(key: int, owner=Depends(actor)):
    with Session() as db:
        row = lookup(db, Run, key, owner)
        return dict(code=200, data=dict(id=row.id, state=row.state, created=row.created,
                                        snapshot=row.snapshot, results=row.results))


@router.get("/runs")
def history(owner=Depends(actor)):
    with Session() as db:
        rows = db.scalars(select(Run).where(Run.owner == owner).order_by(Run.id.desc()).limit(100))
        return dict(code=200, data=[dict(id=r.id, state=r.state, created=r.created,
                    names=[x["name"] for x in r.snapshot], done=len(r.results)) for r in rows])
