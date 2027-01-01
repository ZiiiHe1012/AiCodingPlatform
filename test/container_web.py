"""Exercise a disposable Compose classroom on the Linux Docker host."""
import argparse
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = '127.0.0.1'
COOKIE = 'codelab_session'
PID = 'E1002'


def check(ok, description):
    if not ok:
        raise RuntimeError(description)


class Api:
    def __init__(self, port):
        self.port = port
        self.cookie = None

    def call(self, method, path, data=None, status=200, headers=None, static=False):
        http = HTTPConnection(HOST, self.port, timeout=90)
        fields = {'X-Forwarded-Proto': 'https', 'Host': 'codelab.test:80'}
        if self.cookie:
            fields['Cookie'] = self.cookie
        if method != 'GET':
            fields['Origin'] = 'https://codelab.test:80'
            fields['Content-Type'] = 'application/json'
        fields.update(headers or {})
        raw = None if data is None else json.dumps(data).encode()
        try:
            http.request(method, path if static else '/api/v1' + path, raw, fields)
            response = http.getresponse()
            body = response.read()
            check(response.status == status, f'{method} {path} returned {response.status}, expected {status}')
            if static:
                return body
            payload = json.loads(body)
            check(response.getheader('X-Request-ID') == payload['request_id'], 'request ID mismatch')
            if status >= 400:
                return
            if path in ('/auth/login', '/auth/register'):
                cookie = SimpleCookie(response.getheader('Set-Cookie'))[COOKIE]
                check(cookie['secure'] and cookie['httponly'] and cookie['samesite'].lower() == 'lax',
                      'session cookie lacks Secure / HttpOnly / SameSite=Lax')
                self.cookie = f'{COOKIE}={cookie.value}'
            return payload['data']
        finally:
            http.close()

    def login(self, name, password, role):
        user = self.call('POST', '/auth/login', {'username': name, 'password': password})
        check(user['role'] == role and self.call('GET', '/users/me')['id'] == user['id'], 'login role or cookie mismatch')
        return user

    def lease(self, path):
        result = self.call('POST', path + '/sessions', {'client_id': 'web_smoke', 'fresh_document': True})
        return {'X-Exam-Session': result['session_id']} if not result['read_only'] else {}


def bootstrap(port, admin_pwd, teacher_pwd):
    admin = Api(port)
    check(admin.call('GET', '/health')['status'] == 'ok', 'health')
    html = admin.call('GET', '/login', static=True).decode()
    asset = re.search(r'src="(/assets/index-[\w-]+\.js)"', html)
    check(asset and len(admin.call('GET', asset[1], static=True)) > 1000, 'frontend entry unavailable')
    admin.call('GET', '/users/me', status=401)
    admin.login('admin', admin_pwd, 'admin')
    settings = admin.call('GET', '/settings/ai')
    check(not settings['configured'] and not settings['key_configured'],
          'Only a disposable database with no model credentials can be used.')
    teacher = Api(port)
    teacher.login('teacher', teacher_pwd, 'teacher')
    teacher.call('GET', '/settings/ai', status=403)
    print('OK health, login page + JS, HTTPS origin, Secure cookie, admin/teacher roles', flush=True)
    return teacher


def prepare(port, teacher):
    label = secrets.token_hex(5)
    room = teacher.call('POST', '/classes', {'name': 'Web临时测试班' + label}, 201)
    student = Api(port)
    name, pwd = 'smoke_' + label, secrets.token_urlsafe(20)
    user = student.call('POST', '/auth/register', {
        'username': name, 'password': pwd, 'nickname': '临时学生', 'code': room['code']
    }, 201)
    check(user['role'] == 'student' and any(r['id'] == room['id'] for r in student.call('GET', '/classes')),
          'invitation did not enroll student')
    now = datetime.now(timezone.utc)
    seconds = 45
    exam = teacher.call('POST', '/exams', {
        'classId': room['id'], 'title': '容器重建验证', 'problemIds': [PID], 'weights': [100],
        'start': (now - timedelta(minutes=1)).isoformat(), 'end': (now + timedelta(seconds=seconds)).isoformat()
    }, 201)
    endpoint = '/exams/' + exam['id']
    teacher.call('POST', endpoint + '/publish', {})
    lease = student.lease(endpoint)
    check(lease, 'cannot obtain an editor lease')
    task = student.call('GET', endpoint)['snapshots'][0]
    source = task['entryFile']
    files = task['files']
    files[source] += f'\n# temporary smoke test {label}\n'
    draft = f"/drafts/{user['id']}:{exam['id']}:{PID}"
    payload = {'version': 0, 'activeFile': source, 'files': files, 'explanation': '重启后应保留本次修改'}
    result = student.call('PUT', draft, payload, headers=lease)
    check(result['version'] == 1 and result['files'] == files, 'save failed')
    student.call('PUT', draft, payload, 409, headers=lease)
    print('OK registration, exam publication, draft and stale write rejection')
    return {'name': name, 'password': pwd, 'uid': user['id'], 'room': room['id'], 'exam': endpoint,
            'draft': draft, 'source': source, 'answer': files[source]}


def verify(port, teacher, state, expected):
    student = Api(port)
    user = student.login(state['name'], state['password'], 'student')
    check(user['id'] == state['uid'], 'student did not persist')
    check(any(r['id'] == state['room'] for r in student.call('GET', '/classes')), 'class did not persist')
    exam = state['exam']
    draft = student.call('GET', state['draft'])
    check(draft['version'] == 1 and draft['files'][state['source']] == state['answer'], 'draft did not persist')
    lease = student.lease(exam)
    if lease:
        receipt = student.call('POST', exam + '/answer-sheet', {'versions': {PID: 1}}, 201, lease)
    else:
        receipt = student.call('GET', exam + '/answer-sheet')
    check(receipt['drafts'][PID]['files'][state['source']] == state['answer'], 'receipt content differs')
    same = student.call('POST', exam + '/answer-sheet', {}, headers=lease)
    check(same['receipt'] == receipt['receipt'] and len(receipt['submissions']) == 1,
          'duplicate hand-in produced a different receipt')
    progress = teacher.call('GET', exam + '/progress')
    check(progress['total'] == progress['submitted'] == 1, 'teacher received incorrect number of submissions')
    print('OK re-login, class + draft persistence, ' + ('automatic' if receipt['auto'] else 'manual') +
          ' hand-in, duplicate receipt and teacher progress', flush=True)
    base = '/submissions/' + receipt['submissions'][PID]
    end = time.monotonic() + 120
    while True:
        report = teacher.call('GET', base + '/report')
        if report['status'] in ('PENDING_REVIEW', 'COMPLETED', 'SYSTEM_FAILED'):
            break
        check(time.monotonic() < end, 'background grading timed out')
        time.sleep(0.75)
    scores = {d['id']: d['score'] for d in report['dimensions']}
    check(report['status'] == 'PENDING_REVIEW' and scores == {'D1': expected[0], 'D2': expected[1]},
          f"objective grading incomplete, state={report['status']}, scores={scores}")
    print('OK background Docker grading, offline review state, objective dimensions', scores, flush=True)
    teacher.call('POST', base + '/adjustments', {
        'grade_version': report['grade_version'], 'dimensions': [71] * 6, 'reason': '隔离库测试人工复核'
    })
    private = student.call('GET', base + '/report')
    check(not private['score_visible'] and private['score'] is None, 'score visible before publication')
    check(teacher.call('GET', exam + '/grades')['items'][0]['score'] == 71, 'teacher grade mismatch')
    timeout = time.monotonic() + 80
    while True:
        clock = student.call('GET', exam + '/clock')
        if clock['server_time'] >= clock['deadline']:
            break
        check(time.monotonic() < timeout, 'exam clock did not reach the deadline')
        time.sleep(0.5)
    teacher.call('POST', exam + '/grades/publish', {})
    report = student.call('GET', base + '/report')
    check(report['score_visible'] and report['score'] == report['exam_result']['score'] == 71 and
          report['grading_method'] == 'manual', 'student did not receive reviewed results')
    print('OK teacher review, unpublished privacy, grade release and student report', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-e1002', nargs=2, type=float, default=(50.0, 25.0), metavar=('D1', 'D2'),
                        help='E1002 baseline scores measured on the same release before containerization')
    parser.add_argument('--bridge', action='store_true', help='Exercise the isolated rootless network path')
    args = parser.parse_args()
    # Never use a configured classroom, credentials or data volume.
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, COMPOSE_PROJECT_NAME='codelabtest' + secrets.token_hex(8),
               CODELAB_WEB_ENV=str(ROOT / 'deploy/codelab.env'), CODELAB_WEB_PORT=str(port))
    env.pop('CODELAB_BRIDGE_DIR', None)
    env.pop('CODELAB_PROXY_PORT', None)

    def deploy(*args, passwords=None):
        subprocess.run([str(ROOT / 'deploy/web.sh'), *args], cwd=ROOT, env=env,
                       check=True, input=passwords, text=True)
    admin, teacher_pwd = secrets.token_urlsafe(28), secrets.token_urlsafe(28)
    with ExitStack() as stack:
        if args.bridge:
            links = stack.enter_context(tempfile.TemporaryDirectory(prefix='web-test-'))
            env['CODELAB_BRIDGE_DIR'] = links
            server = stack.enter_context(subprocess.Popen(
                [sys.executable, 'deploy/web-bridge.py', 'host', links, str(port), '0'], cwd=ROOT))
            stack.callback(server.terminate)
            for _ in range(100):
                check(server.poll() is None, 'loopback relay failed')
                if (Path(links) / 'proxy').is_dir():
                    break
                time.sleep(0.05)
        try:
            deploy('init', '-T', passwords=f'{admin}\n{admin}\n{teacher_pwd}\n{teacher_pwd}\n')
            deploy('up')
            state = prepare(port, bootstrap(port, admin, teacher_pwd))
            deploy('up', '--force-recreate')
            verify(port, bootstrap(port, admin, teacher_pwd), state, args.expected_e1002)
            deploy('exec', '-T', 'web', 'python', '-m', 'flask', '--app', 'app', 'backup')
        finally:
            # Only the randomly named throw-away project above is removed.
            deploy('down', '--volumes')


if __name__ == '__main__':
    main()
