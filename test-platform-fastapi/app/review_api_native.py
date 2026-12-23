"""Native review-case and draft APIs."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from app.auto_api import case_draft, llm_client, review_case
from app.auto_api.case_draft import DraftModelError, DraftRateLimited, DraftUnavailable
from app.auto_api.llm_client import LlmError
from app.auto_api.validate import validate_case_payload
from app.models.native import AutoApiInfo, ReviewCase, Team
from app.native_auth import current_user
from app.native_db import SessionLocal
from app.native_token import SCOPE_CASE_READ, SCOPE_CASE_WRITE, token_has_scope

router = APIRouter(prefix='/api', tags=['review'])


def _require_scope(request: Request, scope):
    token = getattr(request.state, 'api_token', None)
    if not token_has_scope(token, scope):
        raise HTTPException(403, f'Missing scope: {scope}')


def _can_view(user):
    if user.get('role') not in ('admin', 'tester', 'developer'):
        raise HTTPException(403, 'Permission denied.')


def _can_write(user):
    if user.get('role') not in ('admin', 'tester'):
        raise HTTPException(403, 'Permission denied.')


def _team_id(db, user, data=None):
    data = data or {}
    if user.get('role') == 'admin':
        team_id = data.get('team_id') or user.get('team_id')
        if team_id:
            return int(team_id)
        team = db.scalar(select(Team).order_by(Team.id).limit(1))
        if team is None:
            raise HTTPException(422, 'No team configured')
        return team.id
    if not user.get('team_id'):
        raise HTTPException(403, 'User profile not configured.')
    return user['team_id']


def _serialize(row):
    return {
        'id': row.id,
        'team_id': row.team_id,
        'title': row.title,
        'precondition': row.precondition,
        'priority': row.priority,
        'skill': row.skill,
        'steps': review_case.load_steps(row.steps),
        'requirement': row.requirement,
        'status': row.status,
        'created_by': row.created_by,
        'create_time': row.create_time.isoformat() if row.create_time else None,
        'updated_time': row.updated_time.isoformat() if row.updated_time else None,
    }


def _get_row(db, user, case_id):
    row = db.get(ReviewCase, case_id)
    if row is None:
        raise HTTPException(404, 'Review case not found.')
    if user.get('role') != 'admin' and row.team_id != user.get('team_id'):
        raise HTTPException(404, 'Review case not found.')
    return row


@router.get('/autoApi/reviewSkills')
def list_skills(request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_READ)
    _can_view(user)
    return {'code': 200, 'message': 'success', 'data': review_case.list_skills()}


@router.get('/autoApi/reviewCases')
def list_review_cases(request: Request, user=Depends(current_user), status: str = ''):
    _require_scope(request, SCOPE_CASE_READ)
    _can_view(user)
    if status and status not in ('draft', 'accepted', 'rejected'):
        raise HTTPException(400, 'Invalid request body.')
    with SessionLocal() as db:
        query = select(ReviewCase)
        if user.get('role') != 'admin':
            query = query.where(ReviewCase.team_id == user.get('team_id'))
        if status:
            query = query.where(ReviewCase.status == status)
        rows = db.scalars(query.order_by(ReviewCase.id.desc()).limit(200)).all()
        data = [_serialize(row) for row in rows]
    return {'code': 200, 'message': 'success', 'data': data}


@router.post('/autoApi/generateReviewCases')
def generate_review_cases(payload: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_WRITE)
    _can_write(user)
    requirement = (payload.get('requirement') or '').strip() if isinstance(payload, dict) else ''
    if not requirement or len(requirement) > 8000:
        raise HTTPException(400, 'Invalid request body.')
    try:
        skills = review_case.selected_skills(payload.get('skills'))
    except ValueError:
        raise HTTPException(400, 'Invalid request body.')
    if not llm_client.configured():
        raise HTTPException(503, 'Case draft generation is disabled.')

    def complete(messages):
        case_draft.consume_draft_quota(user['id'])
        return llm_client.complete(messages)

    try:
        result = review_case.generate_review_cases(requirement, skills, complete)
    except DraftRateLimited:
        raise HTTPException(429, 'Case draft rate limit exceeded.')
    except DraftUnavailable:
        raise HTTPException(503, 'Case draft generation is unavailable.')
    except (LlmError, DraftModelError) as exc:
        raise HTTPException(502, 'Case draft model request failed.') from exc

    saved = []
    if result.valid:
        with SessionLocal.begin() as db:
            team_id = _team_id(db, user, payload)
            for item in result.cases:
                row = ReviewCase(
                    team_id=team_id,
                    title=item['title'],
                    precondition=item['precondition'],
                    priority=item['priority'],
                    skill=item['skill'],
                    steps=review_case.dump_steps(item['steps']),
                    requirement=requirement,
                    status='draft',
                    created_by=user.get('username') or '',
                )
                db.add(row)
                db.flush()
                saved.append(_serialize(row))
    data = {'valid': result.valid, 'repaired': result.repaired, 'cases': saved}
    if not result.valid:
        data['errors'] = result.errors
    return {'code': 200, 'message': 'success', 'data': data}


@router.post('/autoApi/reviewCase')
def update_review_case(payload: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_WRITE)
    _can_write(user)
    try:
        fields = review_case.parse_edited_case(payload)
        case_id = int(payload.get('id'))
    except (TypeError, ValueError):
        raise HTTPException(400, 'Invalid request body.')
    with SessionLocal.begin() as db:
        row = _get_row(db, user, case_id)
        row.title = fields['title']
        row.precondition = fields['precondition']
        row.priority = fields['priority']
        row.steps = review_case.dump_steps(fields['steps'])
        row.status = 'draft'
        row.updated_time = datetime.utcnow()
        data = _serialize(row)
    return {'code': 200, 'message': 'success', 'data': data}


@router.post('/autoApi/reviewCase/decision')
def decide_review_case(payload: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_WRITE)
    _can_write(user)
    status = payload.get('status')
    if status not in ('accepted', 'rejected'):
        raise HTTPException(400, 'Invalid request body.')
    try:
        case_id = int(payload.get('id'))
    except (TypeError, ValueError):
        raise HTTPException(400, 'Invalid request body.')
    with SessionLocal.begin() as db:
        row = _get_row(db, user, case_id)
        row.status = status
        row.updated_time = datetime.utcnow()
        data = _serialize(row)
    return {'code': 200, 'message': 'success', 'data': data}


@router.post('/autoApi/generateCaseDraft')
def generate_case_draft(payload: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_WRITE)
    _can_write(user)
    try:
        review_case_id = int(payload.get('review_case_id'))
        group = str(payload.get('group') or '').strip()
        host = str(payload.get('host') or '').strip()
        spec = payload.get('spec') or ''
    except (TypeError, ValueError):
        raise HTTPException(400, 'Invalid request body.')
    if not group or not host.lower().startswith(('http://', 'https://')):
        raise HTTPException(400, 'Invalid request body.')
    if not llm_client.configured():
        raise HTTPException(503, 'Case draft generation is disabled.')
    with SessionLocal() as db:
        review = _get_row(db, user, review_case_id)
        if review.status != 'accepted':
            raise HTTPException(400, 'Review case is not accepted.')
        taken = set(db.scalars(select(AutoApiInfo.name).where(AutoApiInfo.team_id == review.team_id)).all())
        team = db.get(Team, review.team_id)
        formatted = review_case.format_review_case(review)
        example = case_draft.load_example_steps(user, team, group)

    def complete(messages):
        case_draft.consume_draft_quota(user['id'])
        return llm_client.complete(messages)

    try:
        result = case_draft.generate_drafts(
            requirement=formatted,
            group=group,
            host=host,
            spec=spec,
            taken_names=taken,
            example_steps=example,
            complete=complete,
            preferred_name=review.title,
        )
    except DraftRateLimited:
        raise HTTPException(429, 'Case draft rate limit exceeded.')
    except DraftUnavailable:
        raise HTTPException(503, 'Case draft generation is unavailable.')
    except (LlmError, DraftModelError) as exc:
        raise HTTPException(502, 'Case draft model request failed.') from exc

    data = {
        'valid': result.valid,
        'repaired': result.repaired,
        'review_case_id': review_case_id,
        'cases': result.cases,
    }
    if not result.valid:
        data['errors'] = result.errors
    return {'code': 200, 'message': 'success', 'data': data}


@router.post('/autoApi/validateCase')
def validate_case(payload: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_READ)
    _can_view(user)
    errors = validate_case_payload(payload)
    return {'code': 200, 'message': 'success', 'data': {'valid': not errors, 'errors': errors}}
