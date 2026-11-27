"""Compose the Daon web and AI routers into one FastAPI application."""
import logging
import os
import sys
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request as FastAPIRequest
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

if not __package__:  # allow python backend/server.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ai.routes import router as ai_router  # noqa: E402
from backend.utils import i18n  # noqa: E402
from backend.utils.env import ROOT, load_dotenv  # noqa: E402
from backend.web import missions, workflow  # noqa: E402
from backend.web.store import local_db_path  # noqa: E402


load_dotenv()
_ai_log = logging.getLogger('daon.ai')  # 호출 메타데이터(프롬프트 버전, 모델, 지연 시간) 운영 로그
if not _ai_log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter('%(levelname)s %(name)s %(message)s'))
    _ai_log.addHandler(_handler)
    _ai_log.setLevel(logging.INFO)
    _ai_log.propagate = False
DB = local_db_path()
app = FastAPI(title='Daon API', docs_url=None, redoc_url=None)


@app.exception_handler(Exception)
async def server_error(_request: FastAPIRequest, _exc: Exception):
    if _request.url.path.startswith('/api/v1'):
        message = i18n.localize('저장 여부를 확인하지 못했어요. 입력을 유지하고 기록을 다시 열어 주세요.', i18n.request_language(_request))
        return JSONResponse(status_code=500, content={'error': {'code': 'SERVER_ERROR', 'message': message}})
    return JSONResponse(status_code=500, content={'error': '요청을 처리하지 못했어요.'})


@app.exception_handler(HTTPException)
async def http_error(_request: FastAPIRequest, exc: HTTPException):
    if _request.url.path.startswith('/api/v1'):
        detail = exc.detail if isinstance(exc.detail, dict) else {'code': 'REQUEST_FAILED', 'message': str(exc.detail)}
        detail = i18n.localize_error(detail, i18n.request_language(_request))  # 화면 언어(X-Daon-Language)로
        return JSONResponse(status_code=exc.status_code, content={'error': {**detail, 'requestId': uuid.uuid4().hex}})
    return JSONResponse(status_code=exc.status_code, content={'error': exc.detail})


@app.exception_handler(RequestValidationError)
async def validation_error(_request, _exc):
    return JSONResponse(status_code=400, content={'error': '입력 내용을 확인해 주세요.'})


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if path == '.' or path.endswith(('.html', '.js', '.css')):
            response.headers['Cache-Control'] = 'no-cache'
        return response


missions.register(app, lambda: DB)
app.include_router(ai_router)
workflow_store = workflow.register(app, lambda: DB)
app.mount('/', FrontendFiles(directory=str(ROOT / 'frontend'), html=True), name='frontend')

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=int(os.environ.get('PORT', '8000')))
