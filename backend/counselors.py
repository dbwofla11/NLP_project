"""Issue and manage counselor (counseling center admin) accounts. 상담사 계정은 이 명령으로만 만든다.

    python -m backend.counselors add --center daon-mind --email counselor@example.com --name 김상담
    python -m backend.counselors deactivate --email counselor@example.com
    python -m backend.counselors activate --email counselor@example.com
    python -m backend.counselors list

`add`는 이메일이 이미 회원이면 그 계정에 상담사 자격을 주고, 없으면 비밀번호를 받아 계정을 만든다. 비밀번호는
화면에 보이지 않게 묻는다(--password-stdin이면 표준 입력의 첫 줄). 로컬은 서버와 같은 SQLite(DAON_DB, 기본
backend/together.db)를, 배포 DB는 DAON_DATABASE_URL을 쓴다. 배포 DB에서는 대상 DB를 확인한 뒤 실행한다.
"""
import argparse
import getpass
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import counseling  # noqa: E402
from backend.ai import config  # noqa: E402
from backend.workflow import now, password_hash  # noqa: E402
from backend.workflow_store import Store  # noqa: E402


def local_path():
    return os.environ.get('DAON_DB', str(ROOT / 'backend' / 'together.db'))


def store():
    return Store(local_path)


def read_password(from_stdin):
    if from_stdin:
        return sys.stdin.readline().rstrip('\n')
    first = getpass.getpass('비밀번호: ')
    if first != getpass.getpass('비밀번호 확인: '):
        raise SystemExit('비밀번호 확인이 일치하지 않아요.')
    return first


def add(args):
    if not counseling.center(args.center):
        raise SystemExit(f"없는 센터예요: {args.center} (가능한 값: {', '.join(item['id'] for item in counseling.CENTERS)})")
    address = args.email.strip().lower()
    with store().connect() as db:
        row = db.execute('SELECT id FROM accounts WHERE email=?', (address,)).fetchone()
        if row:
            user_id = row['id']
        else:
            if not args.name:
                raise SystemExit('새 계정에는 --name이 필요해요.')
            value = read_password(args.password_stdin)
            if len(value) < int(os.environ.get('DAON_PASSWORD_MIN_LENGTH', '8')):
                raise SystemExit('비밀번호 길이를 확인해 주세요.')
            user_id = uuid.uuid4().hex
            db.execute('INSERT INTO accounts (id,name,email,password_hash,app_language) VALUES (?,?,?,?,?)',
                       (user_id, args.name.strip(), address, password_hash(value), 'ko'))
        db.execute('INSERT INTO counselor_admins (user_id,center_id,active,created_at) VALUES (?,?,1,?) '
                   'ON CONFLICT (user_id) DO UPDATE SET center_id=excluded.center_id, active=1',
                   (user_id, args.center, now()))
    print(f'상담사 자격을 저장했어요: {address} · {args.center}' + ('' if row else ' (새 계정)'))


def set_active(args, active):
    address = args.email.strip().lower()
    with store().connect() as db:
        changed = db.execute('UPDATE counselor_admins SET active=? WHERE user_id=(SELECT id FROM accounts WHERE email=?)',
                             (1 if active else 0, address)).rowcount
        if not active:  # 열려 있는 관리자 세션도 닫는다
            db.execute('DELETE FROM admin_tokens WHERE user_id=(SELECT id FROM accounts WHERE email=?)', (address,))
    if not changed:
        raise SystemExit(f'상담사 계정을 찾을 수 없어요: {address}')
    print(f"{address}: {'활성' if active else '비활성'}")


def show(_args):
    with store().connect() as db:
        rows = db.execute('SELECT a.email, a.name, c.center_id, c.active FROM counselor_admins c '
                          'JOIN accounts a ON a.id=c.user_id ORDER BY c.center_id, a.email').fetchall()
    for row in rows:
        print(f"{row['center_id']}\t{row['email']}\t{row['name']}\t{'활성' if row['active'] else '비활성'}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m backend.counselors', description='상담사 계정 발급과 관리')
    commands = parser.add_subparsers(dest='command', required=True)
    issue = commands.add_parser('add', help='상담사 자격 주기(계정이 없으면 만든다)')
    issue.add_argument('--center', required=True)
    issue.add_argument('--email', required=True)
    issue.add_argument('--name')
    issue.add_argument('--password-stdin', action='store_true')
    for name in ('activate', 'deactivate'):
        commands.add_parser(name).add_argument('--email', required=True)
    commands.add_parser('list')
    args = parser.parse_args(argv)
    config.load_dotenv()  # 서버와 같은 .env를 읽는다. 이미 설정된 환경변수가 우선한다
    print('대상: ' + ('DAON_DATABASE_URL (배포 DB)' if os.environ.get('DAON_DATABASE_URL') else f'SQLite {local_path()}'))
    {'add': add, 'activate': lambda a: set_active(a, True), 'deactivate': lambda a: set_active(a, False),
     'list': show}[args.command](args)


if __name__ == '__main__':
    main()
