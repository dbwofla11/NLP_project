"""Legacy mission routes backed by local SQLite or user-scoped Supabase."""
import base64
import binascii
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, field_validator


def clean(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError('empty field')
    return value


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
def connect(path):
    db = sqlite3.connect(path, timeout=10)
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


def register(app, local_path):
    router = APIRouter(prefix='/api')

    @router.get('/config')
    def get_config():
        return storage_config()

    @router.get('/missions')
    def list_missions(authorization: str | None = Header(default=None)):
        config = storage_config()
        if config['storage'] == 'supabase':
            return {'missions': supabase_missions(config, authorization)}
        with connect(local_path()) as db:
            rows = db.execute('SELECT id, mission, note, created_at FROM missions ORDER BY id DESC').fetchall()
        return {'missions': [dict(row) for row in rows]}


    @router.post('/missions', status_code=201)
    def create_mission(data: MissionRequest, authorization: str | None = Header(default=None)):
        config = storage_config()
        if config['storage'] == 'supabase':
            rows = supabase_missions(config, authorization, data.model_dump())
            if not isinstance(rows, list) or len(rows) != 1:
                raise HTTPException(503, '기록을 저장하지 못했어요.')
            return {'mission': rows[0]}
        created_at = datetime.now(timezone.utc).isoformat()
        with connect(local_path()) as db:
            cursor = db.execute('INSERT INTO missions (mission, note, created_at) VALUES (?, ?, ?)', (data.mission, data.note, created_at))
            return {'mission': {'id': cursor.lastrowid, 'mission': data.mission, 'note': data.note, 'created_at': created_at}}


    @router.delete('/missions/{mission_id}')
    def delete_mission(mission_id: int, authorization: str | None = Header(default=None)):
        if mission_id < 1:
            raise HTTPException(400, '입력 내용을 확인해 주세요.')
        config = storage_config()
        if config['storage'] == 'supabase':
            rows = supabase_missions(config, authorization, mission_id=mission_id)
            if not rows:
                raise HTTPException(404, '기록을 찾을 수 없어요.')
            return {'deleted': True}
        with connect(local_path()) as db:
            cursor = db.execute('DELETE FROM missions WHERE id = ?', (mission_id,))
            if cursor.rowcount == 0:
                raise HTTPException(404, '기록을 찾을 수 없어요.')
        return {'deleted': True}

    app.include_router(router)
