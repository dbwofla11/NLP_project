"""Repository paths and shared local environment loading."""
import os
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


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
