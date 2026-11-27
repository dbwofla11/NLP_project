"""Transactional storage shared by SQLite development and private Postgres deployment."""
import json
import os
import sqlite3
from contextlib import contextmanager

from fastapi import HTTPException

from backend.utils.env import ROOT

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, app_language TEXT NOT NULL DEFAULT 'ko')",
    'CREATE TABLE IF NOT EXISTS auth_tokens (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, expires_at TEXT NOT NULL)',
    'CREATE TABLE IF NOT EXISTS conversation_sessions (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, version INTEGER NOT NULL, updated_at TEXT NOT NULL, document TEXT NOT NULL)',
    'CREATE INDEX IF NOT EXISTS sessions_owner_updated ON conversation_sessions(user_id, updated_at DESC)',
    'CREATE INDEX IF NOT EXISTS tokens_owner ON auth_tokens(user_id)',
    'CREATE TABLE IF NOT EXISTS request_keys (user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, request_key TEXT NOT NULL, fingerprint TEXT NOT NULL, session_id TEXT NOT NULL REFERENCES conversation_sessions(id) ON DELETE CASCADE, PRIMARY KEY(user_id, request_key))',
    # Counseling applications (backend/web/counseling.py): the latest checked report per conversation with a version,
    # one application per conversation with the report as submitted, counselor access per center, admin sessions.
    'CREATE TABLE IF NOT EXISTS counseling_reports (session_id TEXT PRIMARY KEY REFERENCES conversation_sessions(id) ON DELETE CASCADE, user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, version INTEGER NOT NULL, document TEXT NOT NULL, updated_at TEXT NOT NULL)',
    'CREATE TABLE IF NOT EXISTS counseling_applications (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, session_id TEXT NOT NULL REFERENCES conversation_sessions(id) ON DELETE CASCADE, center_id TEXT NOT NULL, request_key TEXT, preferred_language TEXT NOT NULL, applicant_name TEXT NOT NULL, report_version INTEGER NOT NULL, report TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, reviewed_at TEXT, reviewed_by TEXT REFERENCES accounts(id) ON DELETE SET NULL, UNIQUE (user_id, session_id))',
    'CREATE UNIQUE INDEX IF NOT EXISTS applications_request_key ON counseling_applications(user_id, request_key)',
    'CREATE INDEX IF NOT EXISTS applications_center ON counseling_applications(center_id, created_at DESC)',
    'CREATE TABLE IF NOT EXISTS counselor_admins (user_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, center_id TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL)',
    'CREATE TABLE IF NOT EXISTS admin_tokens (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, expires_at TEXT NOT NULL)',
    'CREATE INDEX IF NOT EXISTS admin_tokens_owner ON admin_tokens(user_id)',
]
TABLES = ('accounts', 'auth_tokens', 'conversation_sessions', 'request_keys', 'counseling_reports',
          'counseling_applications', 'counselor_admins', 'admin_tokens')
# Columns added after a table was first created. CREATE TABLE IF NOT EXISTS leaves existing tables as they are.
ADDED_COLUMNS = [('accounts', 'app_language', "TEXT NOT NULL DEFAULT 'ko'")]


def migrate_sqlite(raw):
    for table, column, definition in ADDED_COLUMNS:
        if column not in {row[1] for row in raw.execute(f'PRAGMA table_info({table})')}:
            raw.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')


class Connection:
    def __init__(self, raw, postgres=False):
        self.raw, self.postgres = raw, postgres

    def execute(self, sql, values=()):
        return self.raw.execute(sql.replace('?', '%s') if self.postgres else sql, values)


def local_db_path():
    return os.environ.get('DAON_DB', str(ROOT / 'backend' / 'together.db'))


class Store:
    def __init__(self, local_path):
        self.local_path = local_path

    @contextmanager
    def connect(self):
        url = os.environ.get('DAON_DATABASE_URL')
        if url:
            try:
                import psycopg
                from psycopg import sql
                from psycopg.rows import dict_row
                raw = psycopg.connect(url, row_factory=dict_row, prepare_threshold=None, connect_timeout=10)
            except Exception as exc:
                raise HTTPException(503, {'code': 'DATABASE_UNAVAILABLE', 'message': '회원 저장소에 연결하지 못했어요.'}) from exc
            db = Connection(raw, True)
            try:
                with raw:
                    # Schema is bootstrapped explicitly; never silently create hosted tables.
                    schema = sql.Identifier(os.environ.get('DAON_DATABASE_SCHEMA', 'daon_private'))
                    raw.execute(sql.SQL('SET LOCAL search_path TO {}').format(schema))
                    yield db
            finally:
                raw.close()
        else:
            if os.environ.get('VERCEL') or os.environ.get('DAON_STORAGE') == 'supabase' or os.environ.get('SUPABASE_URL'):
                raise HTTPException(503, {'code': 'DATABASE_NOT_CONFIGURED', 'message': '회원 저장소 설정이 필요해요.'})
            raw = sqlite3.connect(self.local_path(), timeout=10)
            raw.row_factory = sqlite3.Row
            raw.execute('PRAGMA foreign_keys=ON')
            try:
                with raw:
                    for statement in SCHEMA:
                        raw.execute(statement)
                    migrate_sqlite(raw)
                    raw.execute('BEGIN IMMEDIATE')
                    yield Connection(raw)
            finally:
                raw.close()

    def bootstrap_postgres(self):
        import psycopg
        from psycopg import sql

        schema = sql.Identifier(os.environ.get('DAON_DATABASE_SCHEMA', 'daon_private'))
        with psycopg.connect(os.environ['DAON_DATABASE_URL'], prepare_threshold=None) as raw:
            raw.execute(sql.SQL('CREATE SCHEMA IF NOT EXISTS {}').format(schema))
            roles = ['PUBLIC'] + [row[0] for row in raw.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon','authenticated')").fetchall()]
            for role in roles:
                raw.execute(sql.SQL('REVOKE ALL ON SCHEMA {} FROM {}').format(schema, sql.SQL(role)))
            raw.execute(sql.SQL('SET LOCAL search_path TO {}').format(schema))
            for statement in SCHEMA:
                raw.execute(statement)
            for table, column, definition in ADDED_COLUMNS:
                raw.execute(f'ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {definition}')
            for table in TABLES:
                raw.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
                for role in roles:
                    raw.execute(f'REVOKE ALL ON {table} FROM {role}')


def load_session(db, user_id, session_id):
    row = db.execute('SELECT document FROM conversation_sessions WHERE id=? AND user_id=?', (session_id, user_id)).fetchone()
    if not row:
        raise HTTPException(404, {'code': 'SESSION_NOT_FOUND', 'message': '대화를 찾을 수 없어요.'})
    return json.loads(row['document'])


def save_session(db, user_id, document, previous_version):
    document['version'] = previous_version + 1
    cursor = db.execute('UPDATE conversation_sessions SET document=?, version=?, updated_at=? WHERE id=? AND user_id=? AND version=?',
                        (json.dumps(document, ensure_ascii=False), document['version'], document['updatedAt'], document['sessionId'], user_id, previous_version))
    if cursor.rowcount != 1:
        raise HTTPException(409, {'code': 'VERSION_CONFLICT', 'message': '다른 화면에서 변경됐어요. 입력을 보존한 뒤 최신 기록을 다시 열어 주세요.'})


def main():
    Store(lambda: '').bootstrap_postgres()
    print('Private workflow schema initialized.')


if __name__ == '__main__':
    main()
