"""Respaldo V3 y servidor simulados; solo datos ficticios example.invalid."""
from __future__ import annotations
import base64
import hashlib
import json
from pathlib import Path
import uuid

from infraestructura import Error
from datos_v3 import UUID

SOURCE_SIGNATURE = '33333333-3333-4333-8333-333333333333'
COS = '22222222-2222-2222-2222-222222222222'
HASH = '{SSHA}' + base64.b64encode(b'fixture-no-es-una-credencial-real').decode('ascii')
HASH512 = '{SSHA512}' + base64.b64encode(hashlib.sha512(b'fixture-passwordsaltfake').digest() + b'saltfake').decode('ascii')
POLICY = {'zimbraPasswordMinLength': '10', 'zimbraPasswordMaxLength': '64',
          'zimbraPasswordMinUpperCaseChars': '1', 'zimbraPasswordMinLowerCaseChars': '1',
          'zimbraPasswordMinNumericChars': '1', 'zimbraPasswordMinPunctuationChars': '1'}


def seal(root):
    """Genera checksums de archivos ficticios para verificar el contrato real del lector."""
    files = sorted(p for p in root.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
    text = ''.join(hashlib.sha256(p.read_bytes()).hexdigest() + '  ./' + p.relative_to(root).as_posix() + '\n' for p in files)
    (root / 'SHA256SUMS').write_text(text, encoding='utf-8')


def backup(root):
    """Dos cuentas, una bloqueada, firma texto/HTML, identidad, filtro y lista estática."""
    data = {
        'RUN_STATUS.tsv': 'complete\t2026-10-28T00:00:00Z\n',
        'inventory/accounts-index.tsv': 'id\taccount\n00000001\tuno@example.invalid\n00000002\tdos@example.invalid\n',
        'inventory/domains-index.tsv': 'id\tdomain\n00000001\texample.invalid\n',
        'inventory/servers-index.tsv': 'id\tserver\n00000001\tmail.example.invalid\n',
        'inventory/distribution-lists-index.tsv': 'id\tdistribution_list\n00000001\tgrupo@example.invalid\n',
        'zimbra/distribution-lists/00000001.attrs': '# distributionList grupo@example.invalid memberCount=2\ndisplayName: Grupo ficticio\nzimbraMailForwardingAddress: uno@example.invalid\nzimbraMailForwardingAddress: dos@example.invalid\nzimbraMailStatus: enabled\n\nmembers\nuno@example.invalid\ndos@example.invalid\n',
        'zimbra/distribution-lists/00000001.members': 'uno@example.invalid\ndos@example.invalid\n',
    }
    for index, local, state in [('00000001', 'uno', 'active'), ('00000002', 'dos', 'locked')]:
        folder = 'zimbra/accounts/' + index + '/'
        data[folder + 'account.attrs'] = ('# name ' + local + '@example.invalid\ngivenName: Persona\nsn: Ficticia\n'
            'displayName: Persona ficticia\nzimbraAccountStatus: ' + state + '\n'
            'zimbraMailQuota: 10485760\nzimbraMailAlias: alias-' + local + '@example.invalid\n'
            'zimbraMailSieveScript: require ["fileinto"];\n\n# Filtro ficticio\nif header :contains "Subject" "Prueba" {\n'
            '  fileinto "Pruebas";\n  stop;\n}\nzimbraPrefDefaultSignatureId: ' + SOURCE_SIGNATURE + '\n')
        data[folder + 'signatures.attrs'] = ('# name Laboratorio\nzimbraSignatureName: Laboratorio\nzimbraSignatureId: ' + SOURCE_SIGNATURE + '\n'
            'zimbraPrefMailSignature: Persona ficticia\nEquipo\n\nTelef: 000\nzimbraPrefMailSignatureHTML: <p>Persona ficticia</p>\n<p>Equipo</p>\n')
        data[folder + 'identities.attrs'] = ('# name DEFAULT\nzimbraPrefIdentityName: DEFAULT\nzimbraPrefFromAddress: ' + local + '@example.invalid\n'
            'zimbraPrefFromDisplay: Persona ficticia\nzimbraPrefDefaultSignatureId: ' + SOURCE_SIGNATURE + '\n')
        data[folder + 'data-sources.attrs'] = ''
        data[folder + 'memberships.txt'] = 'grupo@example.invalid\n'
        data['zimbra/sensitive/password-hashes/' + index + '.attrs'] = 'userPassword: ' + HASH + '\n'
        data['status/accounts/' + index + '.ok'] = ''
    manifest = {'schema_version': '1.1', 'backup_id': 'BackupConfig-zimbra88-v3-fixture-lab',
                'backup_type': 'zimbra-ose-logical-configuration', 'status': 'complete',
                'scope': {'mailbox_content': False, 'password_hashes': True},
                'protection': {'password_hashes_stored_plaintext': True},
                'counts': {'accounts': 2, 'domains': 1, 'servers': 1, 'distribution_lists': 1, 'calendar_resources': 0},
                'integrity': {'algorithm': 'SHA-256', 'index': 'SHA256SUMS'}}
    data['MANIFEST.json'] = json.dumps(manifest)
    for relative, text in data.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        path.chmod(0o600)
    seal(root)


def target():
    return {'host': 'mail.example.invalid', 'mailhost': 'mail.example.invalid',
            'version': 'Release 10.1.0 FOSS fixture', 'kernel': 'fixture', 'architecture': 'fixture',
            'ubuntu': '22.04', 'cos': 'migracion-fixture', 'cos_id': COS, 'policy': dict(POLICY),
            'audit': {'zimbraPasswordLockoutEnabled': 'TRUE'}}


class FakeZimbra:
    """Servidor en memoria con comprobaciones de ownership y fallos inyectables."""
    def __init__(self, *args, **kwargs):
        self.accounts = {}
        self.lists = {}
        self.calls = []
        self.fail = None
        self.before_write = kwargs.get('before_write', lambda: None)

    def preflight(self, *_, **_kwargs):
        return target()

    def inventory(self, domains):
        self.calls.append(('inventory', len(domains)))
        return set(self.accounts)

    def add_existing(self, account, status='active'):
        self.accounts[account] = {'zimbraId': str(uuid.uuid4()), 'zimbraCOSId': COS,
                                  'zimbraAccountStatus': status, 'userPassword': 'FOREIGN_CREDENTIAL',
                                  'aliases': set(), 'signatures': {}, 'identities': {'DEFAULT': {}}}

    def create(self, account, destination, created=None):
        if self.fail == 'create':
            raise Error('account.INVALID_PASSWORD')
        if account in self.accounts:
            raise Error('account.ACCOUNT_EXISTS')
        self.calls.append(('create', account))
        self.add_existing(account, 'locked')
        if created:
            created(self.accounts[account]['zimbraId'])
        return self.accounts[account]['zimbraId']

    def account(self, account, *fields, missing_ok=False):
        actual = self.accounts.get(account)
        if actual is None:
            actual = next((row for row in self.accounts.values() if account in row['aliases']), None)
        if actual is None:
            if missing_ok:
                return None
            raise Error('account.NO_SUCH_ACCOUNT')
        rows = []
        for field in fields or ('zimbraId', 'zimbraAccountStatus', 'zimbraCOSId'):
            if field == 'zimbraMailAlias':
                rows.extend((field, value) for value in sorted(actual['aliases']))
            elif field in actual:
                rows.append((field, actual[field]))
        return rows

    def attrs(self, operation, value, *fields, missing_ok=False):
        if operation == 'gdl':
            row = self.lists.get(value)
            if row is None:
                if missing_ok:
                    return None
                raise Error('account.NO_SUCH_DISTRIBUTION_LIST')
            rows = []
            for field in fields or ('zimbraId',):
                if field == 'zimbraMailAlias':
                    rows.extend((field, alias) for alias in row['aliases'])
                elif field == 'zimbraMailForwardingAddress':
                    rows.extend((field, member) for member in row['members'])
                elif field in row:
                    rows.append((field, row[field]))
            return rows
        return [('zimbraId', COS)]

    def set_attr(self, account, field, value):
        self.command('ma', account, field, value, write=True)

    def check_hash(self, account, expected):
        return self.accounts[account]['userPassword'] == expected

    def apply_hash(self, account, expected):
        if self.fail == 'hash':
            raise Error('HASH_NO_VERIFICADO')
        self.calls.append(('hash', account))
        self.accounts[account]['userPassword'] = expected

    def command(self, op, *args, write=False):
        self.calls.append((op, args[0] if args else ''))
        if self.fail == op:
            raise Error('service.INVALID_REQUEST')
        if op == 'ma':
            self.accounts[args[0]].update(dict(zip(args[1::2], args[2::2])))
            return ''
        if op == 'aaa':
            self.accounts[args[0]]['aliases'].add(args[1])
            return ''
        if op in ('gsig', 'gid'):
            key = 'signatures' if op == 'gsig' else 'identities'
            result = []
            for label, attrs in self.accounts[args[0]][key].items():
                result.append('# name ' + label)
                result.extend(field + ': ' + value for field, value in attrs.items())
            return '\n'.join(result) + ('\n' if result else '')
        if op == 'csig':
            self.accounts[args[0]]['signatures'][args[1]] = {'zimbraSignatureName': args[1], 'zimbraSignatureId': str(uuid.uuid4()), **dict(zip(args[2::2], args[3::2]))}
            return self.accounts[args[0]]['signatures'][args[1]]['zimbraSignatureId']
        if op in ('mid', 'cid'):
            self.accounts[args[0]]['identities'][args[1]] = {'zimbraPrefIdentityName': args[1], **dict(zip(args[2::2], args[3::2]))}
            return ''
        if op == 'cdl':
            self.lists[args[0]] = {'zimbraId': str(uuid.uuid4()), 'members': set(), 'aliases': set()}
            return self.lists[args[0]]['zimbraId']
        if op == 'adlm':
            self.lists[args[0]]['members'].add(args[1])
            return ''
        if op == 'adla':
            self.lists[args[0]]['aliases'].add(args[1])
            return ''
        raise AssertionError('Operación inesperada en fixture')
