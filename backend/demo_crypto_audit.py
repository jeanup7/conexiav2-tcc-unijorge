"""Executable, isolated evidence for the six encryption acceptance scenarios.

Never loads dotenv, cloud credentials or an existing database. All messages and
keys are synthetic. HTTP uses the application's real Handler on loopback only.
"""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
from threading import Thread
import time
from unittest.mock import patch

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from data_crypto import DataCrypto, CryptoError, PREFIX, b64
from migrate_data_crypto import migrate
from repository import Repository
from server import Handler
from service import Service


TEXT = 'Mensagem fictícia da banca: encontro no laboratório às 14h.'
ROOT = Path(__file__).resolve().parent.parent


def require(condition, description):
    """Assertions must also run when Python is started with -O."""
    if not condition:
        raise AssertionError(description)


def key_config():
    return {'active': {'messages': 'v1', 'pii': 'v1'}, 'keys': {
        purpose: {'v1': b64(AESGCM.generate_key(bit_length=256))}
        for purpose in ('messages', 'pii')}}


class LocalAPI:
    def __init__(self, repo):
        self.service = Service(repo, development=True)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.origins = set()
        self.server.service = self.service
        self.thread = Thread(target=self.server.serve_forever,
                             kwargs={'poll_interval': 0.05}, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()

    def request(self, method, path, data=None, session=None):
        headers = {'Content-Type': 'application/json'}
        if session:
            headers['Authorization'] = 'Bearer ' + session['accessToken']
        connection = HTTPConnection(*self.server.server_address, timeout=10)
        try:
            connection.request(method, path,
                               json.dumps(data) if data is not None else None,
                               headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def ok(self, *args, **kwargs):
        status, body = self.request(*args, **kwargs)
        require(status == 200, f'Unexpected HTTP status {status}')
        return body

    def register(self, label):
        payload = {'email': label + '@example.com', 'name': label.title(),
                   'birth': '2000-01-01', 'password': 'Synthetic-lab-only!2026'}
        result = self.ok('POST', '/auth/register', payload)
        self.ok('POST', '/auth/verify', {'token': result['developmentToken']})
        return self.ok('POST', '/auth/login', payload)


@contextmanager
def repository(path, crypto=None):
    repo = Repository(str(path), cryptor=crypto)
    try:
        yield repo
    finally:
        repo.db.close()


def raw_message(path, mid):
    # An independent standard SQLite connection proves the committed storage.
    connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        return dict(connection.execute('SELECT * FROM messages WHERE id=?',
                                       (mid,)).fetchone())
    finally:
        connection.close()


def stats(samples):
    ordered = sorted(samples)
    return {'samples': len(samples), 'mean_ms': statistics.mean(samples),
            'median_ms': statistics.median(samples),
            'p95_ms': ordered[math.ceil(len(ordered) * 0.95) - 1]}


def benchmark(folder, iterations, repeats):
    """Real file I/O, equal schemas/settings/payloads; no HTTP/auth overhead."""
    payload = ('Dado fictício de benchmark. ' * 16)[:400]
    samples = {mode: {operation: [] for operation in ('write', 'read')}
               for mode in ('plain', 'aes256gcm')}
    with repository(folder / 'bench-plain.db') as plain, \
            repository(folder / 'bench-aes.db', DataCrypto(key_config())) as encrypted:
        repos = {'plain': plain, 'aes256gcm': encrypted}
        for repo in repos.values():
            with repo.transaction():
                for uid in ('sender', 'recipient'):
                    birth = repo.protect('pii', ['users', uid, 'birth'], '2000-01-01')
                    repo.db.execute('INSERT INTO users(id,email,password,name,birth) VALUES(?,?,?,?,?)',
                                    (uid, uid + '@example.com', 'unused', uid, birth))
        def write(repo, mid):
            with repo.transaction():
                value = repo.protect('messages', ['messages', mid, 'sender', 'recipient', 123.0], payload)
                repo.db.execute('INSERT INTO messages(id,sender,recipient,text,created) VALUES(?,?,?,?,?)',
                                (mid, 'sender', 'recipient', value, 123.0))
        def read(repo, mid):
            row = repo.one('SELECT * FROM messages WHERE id=?', (mid,))
            return repo.cryptor.message(row)['text'] if repo.cryptor else row['text']
        for repo in repos.values():
            for i in range(20):
                write(repo, 'warmup-' + str(i))
                require(read(repo, 'warmup-' + str(i)) == payload, 'Warmup mismatch')
        for repeat in range(repeats):
            # Alternate the order to reduce systematic cache/order bias.
            modes = ('plain', 'aes256gcm') if repeat % 2 == 0 else ('aes256gcm', 'plain')
            for mode in modes:
                repo = repos[mode]
                for i in range(iterations):
                    mid = f'{repeat}-{i}'
                    start = time.perf_counter_ns()
                    write(repo, mid)
                    samples[mode]['write'].append((time.perf_counter_ns() - start) / 1e6)
                for i in range(iterations):
                    start = time.perf_counter_ns()
                    value = read(repo, f'{repeat}-{i}')
                    samples[mode]['read'].append((time.perf_counter_ns() - start) / 1e6)
                    require(value == payload, 'Benchmark read mismatch')
        settings = {mode: {pragma: repo.db.execute('PRAGMA ' + pragma).fetchone()[0]
                          for pragma in ('journal_mode', 'synchronous', 'page_size')}
                    for mode, repo in repos.items()}
        require(settings['plain'] == settings['aes256gcm'], 'Unequal SQLite settings')
    summary = {mode: {op: stats(values) for op, values in ops.items()}
               for mode, ops in samples.items()}
    delta = {}
    for operation in ('write', 'read'):
        baseline = summary['plain'][operation]['mean_ms']
        secured = summary['aes256gcm'][operation]['mean_ms']
        delta[operation] = {'mean_delta_ms': secured - baseline,
                            'mean_delta_percent': (secured / baseline - 1) * 100}
    return {'iterations_per_repeat': iterations, 'repeats': repeats,
            'warmup_per_mode': 20, 'payload_bytes': len(payload.encode()),
            'settings': settings, 'summary': summary, 'delta': delta,
            'samples_ms': samples,
            'method': 'File SQLite; write includes BEGIN/COMMIT with synchronous=FULL, '
                      'nonce ledger and AES envelope; read includes SELECT and decrypt. '
                      'Warm-cache read, no HTTP/Firebase/network; local measurement, not SLA.'}


def source_metadata():
    files = ['backend/demo_crypto_audit.py', 'backend/data_crypto.py',
             'backend/repository.py', 'backend/service.py', 'backend/server.py',
             'backend/migrate_data_crypto.py', 'backend/security.py']
    result = {'python': platform.python_version(), 'platform': platform.platform(),
              'sqlite': sqlite3.sqlite_version, 'cryptography': version('cryptography'),
              'source_sha256': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                                for name in files}}
    try:
        result['git_commit'] = subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
        result['git_dirty'] = bool(subprocess.check_output(
            ['git', 'status', '--porcelain'], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip())
    except (OSError, subprocess.CalledProcessError):
        result['git_commit'] = None
    return result


def run_scenarios(report, folder, iterations, repeats):
    def passed(number, title, evidence):
        report['scenarios'].append({'id': number, 'title': title,
                                    'status': 'PASS', 'evidence': evidence})
        print(f'\n[{number}/6] PASS - {title}')
        print(json.dumps(evidence, ensure_ascii=False, indent=2))

    config = key_config()
    crypto = DataCrypto(config)
    path = folder / 'conexia-audit.db'
    with repository(path, crypto) as repo:
        with LocalAPI(repo) as api:
            alice, bob, outsider = [api.register(label) for label in ('alice', 'beto', 'carol')]
            aid, bid = alice['user']['id'], bob['user']['id']
            api.ok('POST', '/contacts', {'target': bid}, alice)
            api.ok('POST', '/contacts/approve', {'target': aid}, bob)
            for user in (alice, bob):
                api.ok('PATCH', '/me', {'messages': True}, user)
            mid = api.ok('POST', '/messages/' + bid, {'text': TEXT}, alice)['id']
            raw = raw_message(path, mid)
            envelope = json.loads(raw['text'][len(PREFIX):])
            require(raw['text'].startswith(PREFIX) and TEXT not in raw['text'], 'Plaintext in storage')
            require(len(base64.b64decode(envelope['nonce'])) == 12, 'Invalid nonce length')
            require(len(base64.b64decode(envelope['tag'])) == 16, 'Invalid tag length')
            passed(1, 'Persistência criptografada no SQLite',
                   {'sql': 'SELECT text FROM messages WHERE id = ?',
                    'committed_value': raw['text'], 'envelope': envelope,
                    'plaintext_absent_from_field': True})

            with patch.object(crypto, 'message', wraps=crypto.message) as decrypt:
                unauth_status, _ = api.request('GET', '/messages/' + aid)
                denied_status, _ = api.request('GET', '/messages/' + aid, session=outsider)
                denied_calls = decrypt.call_count
                require(unauth_status == 401 and denied_status == 403, 'API access control failed')
                require(denied_calls == 0, 'Decryption occurred before authorization')
                body = api.ok('GET', '/messages/' + aid, session=bob)
                require(body['items'][0]['text'] == TEXT and decrypt.call_count == 1, 'Authorized read failed')
            passed(2, 'Autorização antes da descriptografia na API HTTP',
                   {'unauthenticated_http': unauth_status, 'outsider_http': denied_status,
                    'unauthorized_decrypt_calls': denied_calls, 'participant_http': 200,
                    'participant_plaintext': body['items'][0]['text'],
                    'auth_scope': 'Sessões locais reais do modo de desenvolvimento; Firebase não é exercitado.'})

            damaged = dict(envelope)
            original_bytes = base64.b64decode(damaged['ciphertext'])
            damaged['ciphertext'] = b64(bytes([original_bytes[0] ^ 1]) + original_bytes[1:])
            damaged_value = PREFIX + json.dumps(damaged, separators=(',', ':'))
            repo.execute('UPDATE messages SET text=? WHERE id=?', (damaged_value, mid))
            require(raw_message(path, mid)['text'] == damaged_value, 'Tampering not persisted')
            try:
                crypto.message(raw_message(path, mid))
            except CryptoError:
                pass
            else:
                raise AssertionError('Tampered ciphertext decrypted')
            status, error = api.request('GET', '/messages/' + aid, session=bob)
            require(status == 503 and 'items' not in error and TEXT not in json.dumps(error), 'Integrity failure leaked data')
            passed(3, 'Violação de um byte bloqueada pelo AES-GCM',
                   {'changed_ciphertext_bytes': 1, 'direct_error': 'CryptoError',
                    'api_http': status, 'api_error': error['error']['message'],
                    'partial_plaintext_returned': False})
            repo.execute('UPDATE messages SET text=? WHERE id=?', (raw['text'], mid))

            wrong = json.loads(json.dumps(config))
            wrong['keys']['messages']['v1'] = b64(AESGCM.generate_key(bit_length=256))
            bad_crypto = DataCrypto(wrong)
            try:
                bad_crypto.message(raw_message(path, mid))
            except CryptoError:
                pass
            else:
                raise AssertionError('Wrong key decrypted a message')
            # Keep the correct PII key so that authorization succeeds first.
            with patch.object(repo, 'cryptor', bad_crypto):
                status, error = api.request('GET', '/messages/' + aid, session=bob)
            require(status == 503 and 'items' not in error and TEXT not in json.dumps(error), 'Wrong-key failure leaked data')
            passed(4, 'Chave incorreta produz falha controlada',
                   {'direct_error': 'CryptoError', 'api_http': status,
                    'api_error': error['error']['message'], 'plaintext_returned': False})

    rotated = json.loads(json.dumps(config))
    for purpose in ('messages', 'pii'):
        rotated['keys'][purpose]['v2'] = b64(AESGCM.generate_key(bit_length=256))
        rotated['active'][purpose] = 'v2'
    v2 = DataCrypto(rotated)
    require(v2.message(raw)['text'] == TEXT, 'Historical v1 key lost')
    with patch.dict(os.environ, {'CONEXIA_MAINTENANCE': '1'}):
        migration = migrate(path, folder / 'before-rotation.db', v2)
    with repository(path, v2) as repo, LocalAPI(repo) as api:
        new_text = 'Mensagem fictícia criada após rotação v2.'
        new_mid = api.ok('POST', '/messages/' + bid, {'text': new_text}, alice)['id']
        items = api.ok('GET', '/messages/' + aid, session=bob)['items']
        require({item['text'] for item in items} == {TEXT, new_text}, 'Rotation lost access')
        versions = [json.loads(raw_message(path, value)['text'][len(PREFIX):])['key_version']
                    for value in (mid, new_mid)]
        require(versions == ['v2', 'v2'], 'Incomplete message rotation')
        require(migration['plaintext'] == 0, 'Plaintext left after migration')
        passed(5, 'Rotação v1 para v2 preserva mensagens antigas e novas',
               {'historical_v1_readable_with_retained_key': True,
                'migrated_message_key_version': versions[0], 'new_message_key_version': versions[1],
                'api_http': 200, 'readable_messages': len(items), 'migration': migration,
                'api_reopened_after_migration': True})
    measurements = benchmark(folder, iterations, repeats)
    # Full raw timing samples go to JSON; terminal stays readable.
    passed(6, 'Benchmark de gravação e leitura em milissegundos',
           {key: value for key, value in measurements.items() if key != 'samples_ms'})
    report['scenarios'][-1]['evidence']['samples_ms'] = measurements['samples_ms']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='NEW audit JSON, no keys or tokens')
    parser.add_argument('--iterations', type=int, default=200)
    parser.add_argument('--repeats', type=int, default=5)
    args = parser.parse_args(argv)
    if not 10 <= args.iterations <= 10000 or not 1 <= args.repeats <= 20:
        parser.error('Use 10..10000 iterations and 1..20 repeats')
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    # Reserve before executing: never overwrite existing evidence.
    with output.open('x', encoding='utf-8') as evidence_file:
        report = {'schema_version': 1, 'started_at_utc': datetime.now(timezone.utc).isoformat(),
                  'status': 'FAIL', 'environment': source_metadata(), 'scenarios': [],
                  'scope': 'Synthetic data, ephemeral keys and temporary file databases. '
                           'Local HTTP only, no cloud/Firebase/TLS test. SHA256 is not a digital signature.'}
        print('CONEXIA - DEMONSTRAÇÃO AUDITÁVEL DE CRIPTOGRAFIA\n'
              'Dados fictícios; bancos temporários; nenhuma chave/token é exibido.\n'
              'Autenticação local de laboratório; ambiente publicado não é acessado.')
        try:
            # Ignore real key configuration without modifying the parent process.
            with patch.dict(os.environ, {'CONEXIA_DATA_KEYS': '', 'CONEXIA_DATA_ENCRYPTION': 'disabled'}), \
                    tempfile.TemporaryDirectory(prefix='conexia-crypto-audit-') as temp:
                run_scenarios(report, Path(temp).resolve(), args.iterations, args.repeats)
            report['status'] = 'PASS'
        except Exception as error:
            report['failure'] = {'scenario': len(report['scenarios']) + 1,
                                 'error_type': type(error).__name__}
            print('\nFAIL - execução interrompida; verifique o cenário indicado no JSON.')
        finally:
            report['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
            json.dump(report, evidence_file, ensure_ascii=False, indent=2)
            evidence_file.write('\n')
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f'\nResultado: {report["status"]} ({len(report["scenarios"])}/6 cenários aprovados)')
    print(f'Evidência JSON: {output}\nSHA-256: {digest}')
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
