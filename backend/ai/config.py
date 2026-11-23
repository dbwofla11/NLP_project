"""Runtime settings for Daon AI, read from environment variables at call time.

API 키와 비밀값은 코드에 직접 쓰지 않는다. 저장소 루트의 .env.example을 .env로 복사하고
'여기에_…' 자리를 채우거나(로컬), Vercel 프로젝트의 환경변수에 같은 이름으로 넣는다.
값이 비어 있거나 '여기에'로 시작하는 자리 표시 그대로면 설정하지 않은 것으로 본다.
"""
import logging
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger('daon.ai')

PLACEHOLDER_MARK = '여기에'
DEFAULT_MODEL = 'gpt-6.1-terra'  # Codex가 쓰는 GPT-6 계열 중 빠르고 글이 자연스러운 모델. OPENAI_MODEL로 바꾼다.
DEFAULT_EFFORT = 'low'
DEFAULT_BASE_URL = 'https://api.openai.com/v1'
_LOCAL_SECRET = secrets.token_bytes(32)
_warned = set()


def load_dotenv(path: Path = ROOT / '.env') -> None:
    """Load KEY=VALUE lines from a local .env file without overriding real environment variables."""
    try:
        text = path.read_text(encoding='utf-8-sig')
    except OSError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.removeprefix('export ').strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        else:
            value = re.split(r'\s+#', value, maxsplit=1)[0].strip()  # 값 뒤에 붙은 주석
        if key:
            os.environ.setdefault(key, value)


def env(name: str, default: str = '') -> str:
    value = os.environ.get(name, '').strip()
    return default if not value or value.startswith(PLACEHOLDER_MARK) else value


def openai_api_key() -> str:
    # ▼ OpenAI API 키: 여기에 직접 쓰지 말고 .env 또는 Vercel 환경변수 OPENAI_API_KEY에 채워 주세요.
    return env('OPENAI_API_KEY')


def ai_mode() -> str:
    """'ai' when an OpenAI key is configured, otherwise the rule-based 'demo' mode."""
    return 'ai' if openai_api_key() else 'demo'


def model_name() -> str:
    return env('OPENAI_MODEL', DEFAULT_MODEL)


def reasoning_effort() -> str:
    """Reasoning effort sent to the model; 'off' omits the parameter for models without reasoning."""
    return env('OPENAI_REASONING_EFFORT', DEFAULT_EFFORT).lower()


def base_url() -> str:
    return env('OPENAI_BASE_URL', DEFAULT_BASE_URL).rstrip('/')


def is_openai_direct() -> bool:
    return urlparse(base_url()).hostname == 'api.openai.com'


def openai_api_style() -> str:
    """'responses' for api.openai.com, 'chat' (Chat Completions) for OpenAI-compatible gateways such as Codyssey.

    OPENAI_API_STYLE=responses|chat로 직접 정할 수도 있다.
    """
    value = env('OPENAI_API_STYLE').lower()
    if value in ('responses', 'chat'):
        return value
    return 'responses' if is_openai_direct() else 'chat'


def openai_json_mode() -> str:
    """Pinned JSON mode for Chat Completions, or '' to use what the gateway was found to accept.

    schema: response_format json_schema(strict) / object: response_format json_object + 프롬프트 속 스키마 /
    prompt: response_format 없이 프롬프트 속 스키마만. 어느 경우든 서버가 출력 스키마를 다시 검사한다.
    """
    value = env('OPENAI_JSON_MODE').lower()
    return value if value in ('schema', 'object', 'prompt') else ''


def openai_token_param() -> str:
    """Pinned output-limit parameter: max_completion_tokens, max_tokens or none; '' to detect."""
    value = env('OPENAI_TOKEN_PARAM').lower()
    return value if value in ('max_completion_tokens', 'max_tokens', 'none') else ''


def openai_session_header() -> str:
    """Optional header that carries the conversation session id, e.g. X-Codyssey-Session-Id (usage per session)."""
    value = env('OPENAI_SESSION_HEADER')
    return value if re.fullmatch(r'[A-Za-z0-9-]{1,64}', value) else ''


def relay_host() -> str:
    """Host of the API gateway that relays requests to OpenAI, or '' when calling OpenAI directly."""
    return '' if is_openai_direct() else (urlparse(base_url()).hostname or '')


def timeout() -> float:
    try:
        return max(5.0, float(env('OPENAI_TIMEOUT', '45')))
    except ValueError:
        return 45.0


def region() -> str:
    return env('DAON_REGION', 'KR').upper()


def log_content() -> bool:
    """Model inputs and outputs contain sensitive text, so they are logged only when explicitly enabled."""
    return env('DAON_LOG_CONTENT') == '1'


def session_secret() -> bytes | None:
    """Key for signing session tokens. Hosted deployments must set DAON_SESSION_SECRET."""
    # ▼ 세션 서명 키: .env 또는 Vercel 환경변수 DAON_SESSION_SECRET에 32자 이상의 무작위 문자열을 채워 주세요.
    value = env('DAON_SESSION_SECRET')
    if len(value) >= 32:
        return value.encode('utf-8')
    if os.environ.get('VERCEL'):
        return None
    if 'secret' not in _warned:
        _warned.add('secret')
        log.warning('DAON_SESSION_SECRET is not set; using a per-process key (local development only).')
    return _LOCAL_SECRET
