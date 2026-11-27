"""Shared validation for web API requests and errors."""
import json
import os

from fastapi import HTTPException


def fail(status, code, message):
    raise HTTPException(status, {'code': code, 'message': message})


def text(data, key, required=True):
    value = data.get(key)
    if not isinstance(value, str) or (required and not value.strip()):
        fail(422, 'INVALID_INPUT', '입력 내용을 확인해 주세요.')
    return value  # Preserve original content, including line breaks and spaces.


async def body(request):
    if request.headers.get('x-daon-request') != '1':
        fail(403, 'INVALID_REQUEST_ORIGIN', '요청을 확인해 주세요.')
    origin = request.headers.get('origin')
    if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
        fail(403, 'INVALID_REQUEST_ORIGIN', '같은 서비스에서 요청해 주세요.')
    if request.headers.get('content-type', '').split(';')[0] != 'application/json':
        fail(400, 'JSON_REQUIRED', 'JSON 요청이 필요해요.')
    chunks, length = [], 0
    async for chunk in request.stream():
        length += len(chunk)
        if length > int(os.environ.get('DAON_MAX_BODY_BYTES', str(2 * 1024 * 1024))):
            fail(413, 'REQUEST_TOO_LARGE', '서버가 처리할 수 있는 요청 크기를 초과했어요. 내용은 잘라 저장하지 않았어요.')
        chunks.append(chunk)
    try:
        value = json.loads(b''.join(chunks))
    except (ValueError, UnicodeDecodeError):
        fail(400, 'INVALID_JSON', '요청 형식을 확인해 주세요.')
    if not isinstance(value, dict):
        fail(400, 'INVALID_JSON', '요청 형식을 확인해 주세요.')
    return value
