"""Model access: OpenAI (or an OpenAI-compatible gateway) in AI mode, the rule-based demo model otherwise.

모든 호출은 run()을 거친다. 고정 시스템 프롬프트 + JSON 데이터 → Structured Outputs →
스키마·보안 표식·단계별 검증 → 실패하면 한 번 다시 생성 → 그래도 실패하면 기본값 또는 오류.

OpenAI에 직접 붙으면 Responses API(/v1/responses)를, Codyssey처럼 OpenAI 호환 Chat Completions만
제공하는 게이트웨이에 붙으면 /v1/chat/completions를 쓴다(config.openai_api_style).
"""
import contextvars
import json
import logging
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend.ai import config, prompts, schemas, texts
from backend.ai.schemas import OutputInvalid

log = logging.getLogger('daon.ai')
RETRYABLE_HTTP = {408, 409, 429, 500, 502, 503, 504}
JSON_MODES = ['schema', 'object', 'prompt']  # 구조화 출력을 강하게 거는 순서
PROBE_PROMPT = 'Reply with exactly this JSON object and nothing else: {"ok": true}'
PROBE_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['ok'],
                'properties': {'ok': {'type': 'boolean'}}}
_session_id = contextvars.ContextVar('daon_session_id', default='')
_gateway_features = {}  # (url, model) -> features the gateway was found to accept, once per process
_gateway_lock = threading.Lock()


def bind_session(session_id: str) -> None:
    """Remember the current conversation session for the optional usage-grouping header."""
    _session_id.set(session_id or '')


class ModelError(Exception):
    def __init__(self, message: str, retryable: bool = False, status: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


class StageFailed(Exception):
    def __init__(self, task: str):
        super().__init__(task)
        self.task = task


class OpenAIModel:
    """Calls OpenAI with a strict JSON schema: Responses API, or Chat Completions on compatible gateways."""

    def __init__(self):
        self.api_key = config.openai_api_key()
        self.model = config.model_name()
        self.effort = config.reasoning_effort()
        self.style = config.openai_api_style()
        self.json_override = config.openai_json_mode()
        self.token_override = config.openai_token_param()
        self.session_header = config.openai_session_header()
        self.url = config.base_url() + ('/responses' if self.style == 'responses' else '/chat/completions')
        self.timeout = config.timeout()
        self.usage = None

    def generate(self, *, task, system, data, schema, max_output_tokens=4000):
        self.usage = None
        user_text = json.dumps(data, ensure_ascii=False)
        if self.style == 'responses':
            payload = self._post(self._responses_body(task, system, user_text, schema, max_output_tokens))
            text, refused = responses_text(payload)
        else:
            payload = self._chat_request(task, system, user_text, schema, max_output_tokens)
            text, refused = chat_text(payload)
        self.usage = payload.get('usage')
        if refused:
            raise OutputInvalid('model refused')
        return parse_json(text)

    def key(self):
        return self.url, self.model

    def chat_features(self):
        """Chat Completions request features: .env pins first, then what the gateway was found to accept."""
        features = {'system_role': True, 'token_param': 'max_completion_tokens', 'reasoning_effort': True,
                    'json': 'schema'}
        features.update(_gateway_features.get(self.key()) or {})
        if self.json_override:
            features['json'] = self.json_override
        if self.token_override:
            features['token_param'] = None if self.token_override == 'none' else self.token_override
        if not self.effort or self.effort == 'off':
            features['reasoning_effort'] = False
        return features

    def _chat_request(self, task, system, user_text, schema, max_output_tokens):
        """Send with full features; on a first 400, find out what the gateway accepts and resend once."""
        known = self.key() in _gateway_features
        try:
            return self._post(self._chat_body(task, system, user_text, schema, max_output_tokens,
                                              self.chat_features()))
        except ModelError as exc:
            if exc.status != 400 or known:
                raise
            error = exc
        _, detail = detect_gateway_features(self)
        if not detail['results'].get('base', True):
            raise error  # 기본 요청부터 거절되면 기능 문제가 아니다(모델 ID나 키를 확인)
        features = self.chat_features()
        modes = [features['json']] if self.json_override else JSON_MODES[JSON_MODES.index(features['json']):]
        for mode in modes:  # 확인 요청은 통과해도 실제 스키마가 거절되면 더 느슨한 JSON 방식으로 내려간다
            try:
                payload = self._post(self._chat_body(task, system, user_text, schema, max_output_tokens,
                                                     {**features, 'json': mode}))
            except ModelError as exc:
                if exc.status != 400:
                    raise
                error = exc
                continue
            _gateway_features.setdefault(self.key(), {})['json'] = mode
            return payload
        raise error

    def _responses_body(self, task, system, user_text, schema, max_output_tokens):
        body = {
            'model': self.model,
            'instructions': system,
            'input': [{'role': 'user', 'content': [{'type': 'input_text', 'text': user_text}]}],
            'text': {'format': {'type': 'json_schema', 'name': f'daon_{task}', 'strict': True,
                                'schema': schemas.for_openai(schema)}},
            'max_output_tokens': max_output_tokens,
            'store': False,
        }
        if self.effort and self.effort != 'off':
            body['reasoning'] = {'effort': self.effort}
        return body

    def _chat_body(self, task, system, user_text, schema, max_output_tokens, features):
        """Chat Completions: the fixed prompt is the system message, the data is the only user message."""
        strict_schema = schemas.for_openai(schema)
        if features['json'] != 'schema':
            system = (f'{system}\n\n[출력 형식]\n아래 JSON 스키마를 그대로 따르는 JSON 객체 하나만 출력한다. '
                      f'코드 블록이나 설명 없이 JSON만 쓴다.\n{json.dumps(strict_schema, ensure_ascii=False)}')
        if features['system_role']:
            messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_text}]
        else:  # system 역할을 받지 않는 게이트웨이: 지시문과 데이터를 구분해 한 메시지로 보낸다
            messages = [{'role': 'user', 'content': f'{system}\n\n[앱이 보낸 데이터(JSON)]\n{user_text}'}]
        body = {'model': self.model, 'messages': messages}
        if features['json'] == 'schema':
            body['response_format'] = {'type': 'json_schema',
                                       'json_schema': {'name': f'daon_{task}', 'strict': True, 'schema': strict_schema}}
        elif features['json'] == 'object':
            body['response_format'] = {'type': 'json_object'}
        if features['token_param']:
            body[features['token_param']] = max_output_tokens
        if features['reasoning_effort']:
            body['reasoning_effort'] = self.effort
        return body

    def _post(self, body):
        headers = {'Authorization': f'Bearer {self.api_key}', 'Content-Type': 'application/json'}
        if self.session_header and _session_id.get():
            headers[self.session_header] = f'daon-{_session_id.get()}'  # 사용량을 대화 세션 단위로 묶어 보기
        request = Request(self.url, data=json.dumps(body, ensure_ascii=False).encode('utf-8'), method='POST',
                          headers=headers)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.load(response)
        except HTTPError as exc:
            raise ModelError(f'HTTP {exc.code}: {_error_message(exc)}', exc.code in RETRYABLE_HTTP, exc.code) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ModelError(f'connection failed: {exc}') from exc
        except ValueError as exc:
            raise ModelError('response was not JSON') from exc
        if not isinstance(payload, dict):
            raise ModelError('unexpected response shape')
        return payload


def responses_text(payload: dict) -> tuple[str, bool]:
    if payload.get('status') not in (None, 'completed'):
        raise ModelError(f"response {payload.get('status')}: {payload.get('incomplete_details')}")
    texts, refused = [], False
    for item in payload.get('output') or []:
        if item.get('type') != 'message':
            continue
        for part in item.get('content') or []:
            if part.get('type') == 'output_text':
                texts.append(part.get('text') or '')
            elif part.get('type') == 'refusal':
                refused = True
    return ''.join(texts), refused


def chat_text(payload: dict) -> tuple[str, bool]:
    choices = payload.get('choices') or []
    if not choices:
        raise ModelError('response had no choices')
    choice = choices[0]
    message = choice.get('message') or {}
    if message.get('refusal') or choice.get('finish_reason') == 'content_filter':
        return '', True
    if choice.get('finish_reason') == 'length':
        raise ModelError('response cut off at max_completion_tokens')
    content = message.get('content') or ''
    if isinstance(content, list):  # some gateways return content parts
        content = ''.join(part.get('text') or '' for part in content if isinstance(part, dict))
    return content, False


def parse_json(text: str):
    """Parse the model's JSON, tolerating a ```json code fence or a sentence around the object."""
    text = (text or '').strip()
    if text.startswith('```'):
        text = text.split('\n', 1)[1] if '\n' in text else ''
        text = text.rsplit('```', 1)[0]
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find('{'), text.rfind('}')
        if 0 <= start < end:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                pass
    raise OutputInvalid('output was not JSON')


def detect_gateway_features(model, force=False):
    """Find which Chat Completions features an OpenAI-compatible gateway accepts, with tiny probe requests.

    한 번 확인한 결과는 프로세스 안에서 기억한다. 인증·연결 오류는 그대로 올리고, 400류만 '지원 안 함'으로 본다.
    Returns (features, {'results': {...}, 'errors': {...}}).
    """
    with _gateway_lock:
        if model.key() in _gateway_features and not force:
            return _gateway_features[model.key()], {'results': {}, 'errors': {}}
        results, errors = {}, {}

        def probe(name, extra=None, system=False):
            messages = ([{'role': 'system', 'content': 'Answer only in JSON.'}] if system else []) + \
                [{'role': 'user', 'content': PROBE_PROMPT}]
            try:
                model._post({'model': model.model, 'messages': messages, **(extra or {})})
                results[name] = True
            except ModelError as exc:
                if exc.status not in (400, 404, 415, 422):
                    raise
                results[name], errors[name] = False, str(exc)
        probe('base')
        features = {}
        if results['base']:
            probe('system_role', system=True)
            probe('max_completion_tokens', {'max_completion_tokens': 256})
            if not results['max_completion_tokens']:
                probe('max_tokens', {'max_tokens': 256})
            probe('reasoning_effort', {'reasoning_effort': 'low'})
            probe('json_schema', {'response_format': {'type': 'json_schema', 'json_schema': {
                'name': 'daon_probe', 'strict': True, 'schema': PROBE_SCHEMA}}})
            if not results['json_schema']:
                probe('json_object', {'response_format': {'type': 'json_object'}})
            features = {
                'system_role': results['system_role'],
                'token_param': 'max_completion_tokens' if results['max_completion_tokens']
                else ('max_tokens' if results.get('max_tokens') else None),
                'reasoning_effort': results['reasoning_effort'],
                'json': 'schema' if results['json_schema'] else ('object' if results.get('json_object') else 'prompt'),
            }
        _gateway_features[model.key()] = features
        log.warning(json.dumps({'event': 'daon_gateway_features', 'model': model.model, 'probes': results,
                                'features': features}, ensure_ascii=False))
        return features, {'results': results, 'errors': errors}


def env_lines(features: dict) -> list[str]:
    """.env lines that pin detected features so a fresh server does not need to probe again."""
    lines = [f"OPENAI_JSON_MODE={features['json']}", f"OPENAI_TOKEN_PARAM={features['token_param'] or 'none'}"]
    if not features['reasoning_effort']:
        lines.append('OPENAI_REASONING_EFFORT=off')
    return lines


def _error_message(exc: HTTPError) -> str:
    try:
        return json.loads(exc.read().decode('utf-8'))['error']['message'][:300]
    except Exception:  # the error body is only used for logs
        return exc.reason or ''


def get_model():
    if config.ai_mode() == 'ai':
        return OpenAIModel()
    from backend.ai.demo import DemoModel
    return DemoModel()


def run(task: str, data: dict, *, validate=None, fallback=None, max_output_tokens: int = 4000):
    """Generate, validate and (once) regenerate a task output.

    validate(output, final) returns a cleaned output or raises OutputInvalid; on the final attempt it
    should drop invalid items instead of raising when that is enough (설계 2장 원칙 5).
    fallback is used when both attempts fail; without one, StageFailed is raised.
    """
    model = get_model()
    version, system = prompts.system_prompt(task)
    schema = schemas.SCHEMAS[task]
    scale = 2 if texts.current() == 'en' and task not in prompts.LANGUAGE_FREE_TASKS else 1
    last_error = None
    for attempt in (1, 2):
        started = time.monotonic()
        try:
            output = schemas.check(model.generate(task=task, system=system, data=data, schema=schema,
                                                  max_output_tokens=max_output_tokens), schema, scale=scale)
            if prompts.leaks(output):
                raise OutputInvalid('security marker in output')
            if validate:
                output = validate(output, attempt == 2)
            _record(task, version, model, attempt, started, 'ok', data=data, output=output)
            return output
        except OutputInvalid as exc:
            last_error = exc
            _record(task, version, model, attempt, started, 'invalid', error=exc, data=data)
        except ModelError as exc:
            last_error = exc
            _record(task, version, model, attempt, started, 'error', error=exc)
            if not exc.retryable:
                break
            if attempt == 1:
                time.sleep(0.5)
    if fallback is not None:
        log.info(json.dumps({'event': 'daon_llm_fallback', 'task': task, 'prompt': version}))
        return fallback() if callable(fallback) else fallback
    raise StageFailed(task) from last_error


def _record(task, version, model, attempt, started, outcome, error=None, data=None, output=None):
    """Operational log: prompt version, model, latency, outcome. Content only with DAON_LOG_CONTENT=1."""
    entry = {'event': 'daon_llm', 'task': task, 'prompt': version, 'model': getattr(model, 'model', 'demo'),
             'attempt': attempt, 'ms': round((time.monotonic() - started) * 1000), 'outcome': outcome}
    if error is not None:
        entry['error'] = str(error)[:300]
    usage = getattr(model, 'usage', None)
    if isinstance(usage, dict):  # Responses API: input/output_tokens, Chat Completions: prompt/completion_tokens
        entry['tokens'] = {'input': usage.get('input_tokens', usage.get('prompt_tokens')),
                           'output': usage.get('output_tokens', usage.get('completion_tokens')),
                           'total': usage.get('total_tokens')}
    if config.log_content():
        entry['input'] = data
        entry['output'] = output
    (log.info if outcome == 'ok' else log.warning)(json.dumps(entry, ensure_ascii=False))
