"""FastAPI-only runtime entry. Django is no longer initialized here."""
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response as RawResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel
from sqlalchemy import select

from app.auto_api_native import router as auto_router
from app.benchmark.job_runner import recover_running_jobs
from app.benchmark_api import router as benchmark_router
from app.config import settings
from app.dashboard_api import router as dashboard_router
from app.dma.api import router as dma_router
from app.mock_api_native import router as mock_router
from app.mock_api_native import serve_mock_path
from app.mock_metrics import start_worker, stop_worker
from app.models.native import AuthUser, Team, UserProfile
from app.native_auth import current_user, hash_password, login as authenticate, logout_token, session_token_from_request
from app.native_db import SessionLocal, create_schema
from app.registry_native import deregister_self, register_self
from app.service_registration import require_registry_config
from app.review_api_native import router as review_router


def seed_local_admin():
    with SessionLocal.begin() as db:
        team = db.scalar(select(Team).where(Team.code == 'default'))
        if team is None:
            team = Team(code='default', name='默认团队')
            db.add(team)
            db.flush()
        admin = db.scalar(select(AuthUser).where(AuthUser.username == 'admin'))
        if admin is None:
            db.add(AuthUser(
                username='admin',
                password=hash_password('admin123'),
                is_superuser=True,
                is_staff=True,
                is_active=True,
            ))
        tester = db.scalar(select(AuthUser).where(AuthUser.username == 'tester'))
        if tester is None:
            user = AuthUser(username='tester', password=hash_password('tester123'), is_active=True)
            db.add(user)
            db.flush()
            db.add(UserProfile(user_id=user.id, team_id=team.id, role='tester', is_team_owner=True))


@asynccontextmanager
async def lifespan(_app):
    create_schema()
    if settings.run_env == 'local':
        seed_local_admin()
    recover_running_jobs()
    start_worker()
    require_registry_config()
    register_self()
    if settings.enable_schedulers:
        try:
            from app.auto_api.scheduler_native import get_scheduler
            get_scheduler()
        except Exception:
            pass
    try:
        yield
    finally:
        stop_worker()
        deregister_self()


app = FastAPI(title='Test Platform', version='2.0', lifespan=lifespan, redirect_slashes=False)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[item.strip() for item in settings.cors_origins.split(',') if item.strip()],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)


class LoginBody(BaseModel):
    username: str
    password: str


def _user_info(user):
    return {
        'roles': user.get('roles') or [user.get('role')],
        'role': user.get('role'),
        'team_id': user.get('team_id'),
        'team_name': user.get('team_name') or '',
        'is_team_owner': user.get('is_team_owner'),
        'name': user.get('username'),
        'avatar': '',
        'introduction': '',
    }


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    message = exc.detail if isinstance(exc.detail, str) else 'failed'
    code = 401 if exc.status_code == 401 else (200 if exc.status_code == 200 else 403)
    if exc.status_code in (400, 404, 409, 429, 502, 503):
        code = exc.status_code if exc.status_code != 404 else 403
        if exc.status_code in (400, 429, 502, 503, 409):
            code = 403 if exc.status_code == 400 else exc.status_code
    return JSONResponse({'code': code, 'message': message}, status_code=exc.status_code)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    logging.exception('unhandled error: %s', exc)
    return JSONResponse({'code': 500, 'message': '服务内部错误'}, status_code=500)


@app.get('/')
def root():
    return {'code': 200, 'message': 'test-platform', 'runtime': 'fastapi-only', 'services': ['api-auto', 'benchmark', 'mock', 'dma']}


@app.get('/health')
@app.get('/prometheus', include_in_schema=False)
def health():
    return {'code': 200, 'message': 'ok', 'infra_mode': settings.infra_mode}


@app.get('/metrics')
def metrics():
    return RawResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post('/api/user/login')
def login(body: LoginBody, response: Response):
    result = authenticate(body.username, body.password)
    if not result:
        raise HTTPException(401, 'Account and password are incorrect.')
    token, user = result
    response.set_cookie(
        settings.session_cookie,
        token,
        httponly=True,
        max_age=settings.session_ttl,
        samesite='lax',
    )
    info = _user_info(user)
    return {'code': 200, 'data': {'token': token, 'name': user['username'], 'info': info}}


@app.post('/api/user/logout')
def logout(request: Request, response: Response):
    logout_token(session_token_from_request(request))
    response.delete_cookie(settings.session_cookie)
    return {'code': 200, 'message': 'success'}


@app.get('/api/user/info')
def user_info(user=Depends(current_user)):
    return {'code': 200, 'data': _user_info(user)}


@app.api_route('/api/ui/{full_path:path}', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'])
def ui_disabled(full_path: str):
    return JSONResponse({'code': 410, 'message': 'UI automation is no longer maintained.'}, status_code=410)


app.include_router(dma_router)
app.include_router(benchmark_router)
app.include_router(auto_router)
app.include_router(review_router)
app.include_router(mock_router)
app.include_router(dashboard_router)


@app.api_route('/{full_path:path}', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'], include_in_schema=False)
def mock_fallback(full_path: str, request: Request):
    return serve_mock_path(
        request.url.path,
        request.method,
        request.headers.get('X-Test-Platform-Source', 'manual'),
    )
