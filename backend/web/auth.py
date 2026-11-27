"""Member authentication, session cookies, and account routes."""
import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Request, Response

from backend.ai import texts
from backend.utils import i18n
from backend.utils.http import body, fail, text
from backend.utils.time import now


COOKIE = 'daon_auth_v1'
LANGUAGES = ('ko', 'en')


def email(data):
    value = text(data, 'email').strip().lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
        fail(422, 'INVALID_EMAIL', '이메일 형식을 확인해 주세요.')
    return value


def password(data, key='password'):
    value = text(data, key)
    if len(value) < int(os.environ.get('DAON_PASSWORD_MIN_LENGTH', '8')):
        fail(422, 'INVALID_PASSWORD', '비밀번호 길이를 확인해 주세요.')
    return value


def password_hash(value, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', value.encode(), salt.encode(), 600_000).hex()
    return salt + ':' + digest


def password_matches(value, stored):
    return hmac.compare_digest(password_hash(value, stored.split(':')[0]), stored)


DUMMY_PASSWORD_HASH = password_hash('unused-account-password', '0'*32)


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def profile(row):
    # app_language: 계정에 저장한 앱 언어(ko·en). 열을 추가하는 DB 준비 전의 행도 한국어로 읽는다.
    language = row['app_language'] if 'app_language' in row.keys() else 'ko'
    return {**{key: row[key] for key in ('id', 'name', 'email')}, 'appLanguage': texts.normalize(language)}


def register(router, store):
    """Attach member routes and return their shared authentication check."""
    def user(request):
        token = request.cookies.get(COOKIE, '')
        with store.connect() as db:
            row = db.execute('SELECT a.* FROM accounts a JOIN auth_tokens t ON a.id=t.user_id WHERE t.token_hash=? AND t.expires_at>?', (token_hash(token), now())).fetchone()
        if not row: fail(401, 'AUTH_REQUIRED', '로그인이 필요해요.')
        return profile(row)

    def login_cookie(db, request, response, user_id):
        token = secrets.token_urlsafe(32)
        expiry = (datetime.now(timezone.utc)+timedelta(days=7)).isoformat()
        db.execute('INSERT INTO auth_tokens (token_hash,user_id,expires_at) VALUES (?,?,?)', (token_hash(token), user_id, expiry))
        response.set_cookie(COOKIE, token, max_age=7*86400, httponly=True, secure=request.url.scheme=='https', samesite='strict', path='/api/v1')

    @router.post('/auth/{action}')
    async def auth(action: str, request: Request, response: Response):
        data = await body(request)
        with store.connect() as db:
            if action == 'logout':
                db.execute('DELETE FROM auth_tokens WHERE token_hash=?', (token_hash(request.cookies.get(COOKIE, '')),))
                response.delete_cookie(COOKIE, path='/api/v1')
                return {'data': {'loggedOut': True}}
            if action not in ('sign-up','login'): fail(404, 'NOT_FOUND', '요청을 찾을 수 없어요.')
            address = email(data)
            row = db.execute('SELECT * FROM accounts WHERE email=?', (address,)).fetchone()
            if action == 'sign-up':
                if row: fail(409, 'EMAIL_IN_USE', '이미 가입한 이메일이에요.')
                value = password(data)
                if value != text(data, 'passwordConfirmation'): fail(422, 'PASSWORD_MISMATCH', '비밀번호 확인이 일치하지 않아요.')
                # 가입할 때의 화면 언어를 계정의 앱 언어로 저장한다(헤더가 없으면 한국어)
                account = {'id': uuid.uuid4().hex, 'name': text(data, 'name'), 'email': address, 'appLanguage': i18n.request_language(request)}
                db.execute('INSERT INTO accounts (id,name,email,password_hash,app_language) VALUES (?,?,?,?,?)', (account['id'], account['name'], address, password_hash(value), account['appLanguage']))
            else:
                supplied = text(data, 'password')
                # Equal work for unknown and existing accounts.
                stored = row['password_hash'] if row else DUMMY_PASSWORD_HASH
                valid = password_matches(supplied, stored)
                if not row or not valid: fail(401, 'INVALID_CREDENTIALS', '이메일과 비밀번호를 확인해 주세요.')
                account = profile(row)
            login_cookie(db, request, response, account['id'])
        return {'data': account}

    @router.get('/me')
    def me(request: Request):
        return {'data': user(request)}

    @router.api_route('/me', methods=['PATCH','DELETE'])
    async def update_me(request: Request, response: Response):
        account, data = user(request), await body(request)
        with store.connect() as db:
            if request.method == 'DELETE':
                if data.get('confirmation') != 'DELETE': fail(422, 'CONFIRMATION_REQUIRED', '탈퇴 안내를 확인한 뒤 최종 확인해 주세요.')
                db.execute('DELETE FROM accounts WHERE id=?', (account['id'],))
                response.delete_cookie(COOKIE, path='/api/v1')
                return {'data': {'deleted': True}}
            address = email(data)
            other = db.execute('SELECT id FROM accounts WHERE email=? AND id<>?', (address, account['id'])).fetchone()
            if other: fail(409, 'EMAIL_IN_USE', '이미 가입한 이메일이에요.')
            name = text(data, 'name')
            db.execute('UPDATE accounts SET name=?,email=? WHERE id=?', (name,address,account['id']))
        return {'data': {**account, 'name': name, 'email': address}}

    @router.post('/me/password')
    async def change_password(request: Request, response: Response):
        account, data = user(request), await body(request)
        with store.connect() as db:
            row = db.execute('SELECT password_hash FROM accounts WHERE id=?', (account['id'],)).fetchone()
            if not row or not password_matches(text(data,'currentPassword'),row['password_hash']): fail(422,'INVALID_PASSWORD','현재 비밀번호를 확인해 주세요.')
            new = password(data,'newPassword')
            if new != text(data,'passwordConfirmation'): fail(422,'PASSWORD_MISMATCH','비밀번호 확인이 일치하지 않아요.')
            db.execute('UPDATE accounts SET password_hash=? WHERE id=?',(password_hash(new),account['id']))
            db.execute('DELETE FROM auth_tokens WHERE user_id=?',(account['id'],))
            login_cookie(db,request,response,account['id'])
        return {'data': {'changed': True}}

    @router.patch('/me/preferences/language')
    async def save_language(request: Request):
        account, data = user(request), await body(request)
        value = data.get('appLanguage')
        if value not in LANGUAGES:
            fail(422, 'INVALID_LANGUAGE', '언어를 확인해 주세요.')
        with store.connect() as db:
            db.execute('UPDATE accounts SET app_language=? WHERE id=?', (value, account['id']))
        return {'data': {'appLanguage': value}}

    return user
