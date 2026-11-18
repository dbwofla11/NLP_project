"""Daon demo API: FastAPI, local SQLite or user-scoped Supabase storage."""
import base64
import binascii
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import FastAPI, Header, HTTPException, Request as FastAPIRequest
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parent.parent
DB = os.environ.get('DAON_DB', str(ROOT / 'backend' / 'together.db'))
app = FastAPI(title='Daon demo API', docs_url=None, redoc_url=None)


def clean(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError('empty field')
    return value


class PrepareRequest(BaseModel):
    situation: str = Field(min_length=1, max_length=500)
    _clean_situation = field_validator('situation')(clean)


class Message(BaseModel):
    role: str
    content: str = Field(min_length=1, max_length=1000)
    _clean_content = field_validator('content')(clean)

    @field_validator('role')
    @classmethod
    def validate_role(cls, value):
        if value not in ('user', 'assistant'):
            raise ValueError('invalid role')
        return value


class ConversationRequest(PrepareRequest):
    messages: list[Message] = Field(max_length=30)


class MissionRequest(BaseModel):
    mission: str = Field(min_length=1, max_length=200)
    note: str = Field(min_length=1, max_length=1000)
    _clean_fields = field_validator('mission', 'note')(clean)


def storage_config():
    url = os.environ.get('SUPABASE_URL', '').rstrip('/')
    key = os.environ.get('SUPABASE_PUBLISHABLE_KEY', '')
    if url and key:
        # Never expose a secret or service-role credential in /api/config.
        public_key = key.startswith('sb_publishable_')
        if key.startswith('eyJ'):
            try:
                part = key.split('.')[1]
                claims = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
                public_key = claims.get('role') == 'anon'
            except (ValueError, IndexError, UnicodeDecodeError, binascii.Error):
                public_key = False
        if not url.startswith('https://') or not public_key:
            raise HTTPException(503, '저장소 설정을 확인해 주세요.')
        return {'storage': 'supabase', 'url': url, 'publishable_key': key}
    if url or key or os.environ.get('VERCEL') or os.environ.get('DAON_STORAGE') == 'supabase':
        raise HTTPException(503, '저장소가 아직 설정되지 않았어요.')
    return {'storage': 'local'}


@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS missions (id INTEGER PRIMARY KEY AUTOINCREMENT, mission TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL)')
    try:
        with db:
            yield db
    finally:
        db.close()


def supabase_missions(config, authorization, payload=None, mission_id=None):
    if not authorization or not authorization.startswith('Bearer ') or not authorization[7:].strip():
        raise HTTPException(401, '기록을 불러오려면 사용자 연결이 필요해요.')
    query = urlencode({'select': 'id,mission,note,created_at', **({'id': f'eq.{mission_id}'} if mission_id is not None else {'order': 'id.desc'})})
    headers = {'apikey': config['publishable_key'], 'Authorization': authorization, 'Content-Type': 'application/json'}
    if payload is not None or mission_id is not None:
        headers['Prefer'] = 'return=representation'
    req = Request(config['url'] + '/rest/v1/missions?' + query,
                  data=None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                  headers=headers, method='DELETE' if mission_id is not None else ('GET' if payload is None else 'POST'))
    try:
        with urlopen(req, timeout=10) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise HTTPException(401, '사용자 연결이 만료되었어요. 다시 시도해 주세요.') from exc
        raise HTTPException(503, '기록을 저장하거나 불러오지 못했어요.') from exc
    except (URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(503, '기록 저장소에 연결하지 못했어요.') from exc


@app.exception_handler(Exception)
async def server_error(_request: FastAPIRequest, _exc: Exception):
    if _request.url.path.startswith('/api/v1'):
        return JSONResponse(status_code=500, content={'error': {'code': 'SERVER_ERROR', 'message': '저장 여부를 확인하지 못했어요. 입력을 유지하고 기록을 다시 열어 주세요.'}})
    return JSONResponse(status_code=500, content={'error': '요청을 처리하지 못했어요.'})


@app.exception_handler(HTTPException)
async def http_error(_request: FastAPIRequest, exc: HTTPException):
    if _request.url.path.startswith('/api/v1'):
        import uuid
        detail = exc.detail if isinstance(exc.detail, dict) else {'code': 'REQUEST_FAILED', 'message': str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content={'error': {**detail, 'requestId': uuid.uuid4().hex}})
    return JSONResponse(status_code=exc.status_code, content={'error': exc.detail})


@app.exception_handler(RequestValidationError)
async def validation_error(_request, _exc):
    return JSONResponse(status_code=400, content={'error': '입력 내용을 확인해 주세요.'})


@app.get('/api/config')
def get_config():
    return storage_config()


@app.get('/api/health')
def health():
    return {'status': 'ok', 'mode': 'demo'}


@app.post('/api/prepare')
def prepare(data: PrepareRequest):
    return {'opening': '이야기하고 싶은 게 있는데, 잠깐 괜찮아?',
            'topic': f'“{data.situation}” 상황에서 내 기분과 바라는 점을 차분히 말해 보세요.',
            'followup': '내 이야기를 듣고 어떻게 느꼈어?', 'mode': 'demo'}


@app.post('/api/practice')
def practice(data: ConversationRequest):
    last = next((m.content for m in reversed(data.messages) if m.role == 'user'), '')
    if not last:
        raise HTTPException(400, '먼저 연습할 말을 입력해 주세요.')
    excerpt = last[:200] + ('…' if len(last) > 200 else '')
    return {'reply': f'“{excerpt}”라고 말해줬구나. 네 이야기를 더 듣고 싶어.', 'mode': 'demo'}


@app.post('/api/feedback')
def feedback(data: ConversationRequest):
    if not any(m.role == 'user' for m in data.messages):
        raise HTTPException(400, '먼저 대화를 연습해 주세요.')
    return {'strength': '자신의 생각을 전하며 대화를 시작했어요.',
            'suggestion': '상대의 답을 확인하고 내가 바라는 점을 구체적으로 말해 보세요.',
            'retry': '나는 조금 속상했어. 다음에는 미리 이야기해 주면 좋겠어.', 'mode': 'demo'}


@app.get('/api/missions')
def list_missions(authorization: str | None = Header(default=None)):
    config = storage_config()
    if config['storage'] == 'supabase':
        return {'missions': supabase_missions(config, authorization)}
    with connect() as db:
        rows = db.execute('SELECT id, mission, note, created_at FROM missions ORDER BY id DESC').fetchall()
    return {'missions': [dict(row) for row in rows]}


@app.post('/api/missions', status_code=201)
def create_mission(data: MissionRequest, authorization: str | None = Header(default=None)):
    config = storage_config()
    if config['storage'] == 'supabase':
        rows = supabase_missions(config, authorization, data.model_dump())
        if not isinstance(rows, list) or len(rows) != 1:
            raise HTTPException(503, '기록을 저장하지 못했어요.')
        return {'mission': rows[0]}
    created_at = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        cursor = db.execute('INSERT INTO missions (mission, note, created_at) VALUES (?, ?, ?)', (data.mission, data.note, created_at))
        return {'mission': {'id': cursor.lastrowid, 'mission': data.mission, 'note': data.note, 'created_at': created_at}}


@app.delete('/api/missions/{mission_id}')
def delete_mission(mission_id: int, authorization: str | None = Header(default=None)):
    if mission_id < 1:
        raise HTTPException(400, '입력 내용을 확인해 주세요.')
    config = storage_config()
    if config['storage'] == 'supabase':
        rows = supabase_missions(config, authorization, mission_id=mission_id)
        if not rows:
            raise HTTPException(404, '기록을 찾을 수 없어요.')
        return {'deleted': True}
    with connect() as db:
        cursor = db.execute('DELETE FROM missions WHERE id = ?', (mission_id,))
        if cursor.rowcount == 0:
            raise HTTPException(404, '기록을 찾을 수 없어요.')
    return {'deleted': True}


try:
    from .workflow import register
except ImportError:
    from workflow import register

workflow_store = register(app, lambda: DB)
app.mount('/', StaticFiles(directory=str(ROOT / 'frontend'), html=True), name='frontend')

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=int(os.environ.get('PORT', '8000')))
