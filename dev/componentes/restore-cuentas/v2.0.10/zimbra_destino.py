"""Adaptador de Zimbra con lista permitida, relay sin secretos en argv y lecturas acotadas."""
from __future__ import annotations
import hmac
import os
from pathlib import Path
import platform
import re
import signal
import subprocess
import time

import lectura_v3 as core
from datos_v3 import UUID, address, attrs_from_text, blocks_from_text, one, name, distribution_list_attrs
from infraestructura import Error
from progreso import waiting

READS = {'ga', 'gc', 'gd', 'gaa', 'gs', 'gdl', 'gsig', 'gid'}
WRITES = {'ma', 'aaa', 'csig', 'cid', 'mid', 'cdl', 'adlm', 'adla'}
MISSING = {'ga': 'account.NO_SUCH_ACCOUNT', 'gc': 'account.NO_SUCH_COS',
           'gd': 'account.NO_SUCH_DOMAIN', 'gdl': 'account.NO_SUCH_DISTRIBUTION_LIST'}
AUDIT_FIELDS = ('zimbraPasswordLockoutEnabled', 'zimbraPasswordLockoutMaxFailures',
                'zimbraPasswordMaxAge', 'zimbraPasswordEnforceHistory')
core.KNOWN_ZIMBRA_CODES |= {'account.NO_SUCH_SIGNATURE', 'account.NO_SUCH_IDENTITY',
                           'account.NO_SUCH_ALIAS', 'account.ALIAS_EXISTS', 'account.MEMBER_EXISTS'}

PASSWORD_REASONS = {
    'password contains username': 'PASSWORD_CONTIENE_USUARIO',
    'too common': 'PASSWORD_COMUN_RECHAZADA',
    'too short': 'PASSWORD_DEMASIADO_CORTA',
    'too long': 'PASSWORD_DEMASIADO_LARGA',
    'not enough upper case characters': 'PASSWORD_FALTAN_MAYUSCULAS',
    'not enough lower case characters': 'PASSWORD_FALTAN_MINUSCULAS',
    'not enough numeric characters': 'PASSWORD_FALTAN_NUMEROS',
    'not enough punctuation characters': 'PASSWORD_FALTA_PUNTUACION',
    'not enough alpha characters': 'PASSWORD_FALTAN_LETRAS',
    'not enough numeric or punctuation characters': 'PASSWORD_FALTAN_NUMEROS_O_PUNTUACION',
    'is not an allowed character': 'PASSWORD_CARACTER_NO_PERMITIDO',
    'is not valid regex': 'PASSWORD_POLITICA_REGEX_INVALIDA',
}


class PasswordRejected(Error):
    """Rechazo con motivo de lista cerrada; nunca conserva la respuesta o secreto."""
    def __init__(self, reason_code):
        super().__init__('account.INVALID_PASSWORD')
        self.reason_code = reason_code if reason_code in PASSWORD_REASONS.values() else 'PASSWORD_MOTIVO_NO_IDENTIFICADO'


def password_rejection_reason(output: str) -> str:
    """Clasifica solo la primera línea ERROR de contraseña mediante frases fijas."""
    match = re.search(r'(?im)^(?:\s*prov>\s*)?\s*ERROR:\s*account\.INVALID_PASSWORD\b[^\r\n]*', output)
    if match:
        line = match.group(0).lower()
        for phrase, code in PASSWORD_REASONS.items():
            if phrase in line:
                return code
    return 'PASSWORD_MOTIVO_NO_IDENTIFICADO'


def temporary_password_for_account(account: str, policy: dict) -> str:
    """Genera sin localpart hasta64 veces; conserva CSPRNG y validación previa de política."""
    localpart = address(account).split('@', 1)[0].casefold()
    for _ in range(64):
        secret = core.generate_temporary_password(policy)
        if localpart not in secret.casefold():
            return secret
    raise Error('GENERADOR_USUARIO_NO_SATISFACIBLE', True)


def uuid_from_output(text: str) -> str:
    """Extrae un único UUID de salida de creación, sin aceptar ERROR o respuestas vacías."""
    values = []
    for line in text.splitlines():
        value = line.strip()
        if value.startswith('prov>'):
            value = value[5:].strip()
        if UUID.fullmatch(value):
            values.append(value)
    if len(values) != 1:
        raise Error('CREACION_UUID_NO_VERIFICABLE')
    return values[0]


class Zimbra:
    """Todas las operaciones pasan por este adaptador y no publican argv ni respuestas crudas."""
    def __init__(self, timeout=120, event=None, before_write=None):
        self.timeout = timeout
        self.event = event or (lambda *args, **kwargs: None)
        self.before_write = before_write or (lambda: None)

    def _run(self, argv: list, payload=None):
        """Captura con timeout y termina grupo POSIX ante interrupción; no usa shell."""
        started = time.monotonic()
        operation = 'batch' if payload is not None else 'consulta'
        self.event('proceso_inicio', phase=operation)
        try:
            process = subprocess.Popen(argv, stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True, encoding='utf-8', errors='replace',
                                       start_new_session=os.name == 'posix')
        except OSError:
            raise Error('PROCESO_NO_INICIADO', True) from None
        try:
            with waiting(self.event, operation, started):
                output, errors = process.communicate(payload, timeout=self.timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            if os.name == 'posix':
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            process.communicate()
            self.event('proceso_fin', phase=operation, status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'timeout',
                       returncode=process.returncode, duration_ms=int((time.monotonic() - started) * 1000))
            if isinstance(exc, KeyboardInterrupt):
                raise
            raise Error('TIMEOUT_ZIMBRA', True) from None
        self.event('proceso_fin', phase=operation, returncode=process.returncode,
                   duration_ms=int((time.monotonic() - started) * 1000))
        if len(output.encode('utf-8')) + len(errors.encode('utf-8')) > 32 * 1024 * 1024:
            raise Error('RESPUESTA_DEMASIADO_GRANDE', True)
        result = subprocess.CompletedProcess(argv, process.returncode, output, errors)
        code = core.response_issue(result)
        if code:
            if code == 'account.INVALID_PASSWORD':
                reason = password_rejection_reason(output + '\n' + errors)
                self.event('password_rechazada', phase='password_policy', reason_code=reason)
                raise PasswordRejected(reason)
            raise Error(code, code in {'service.FAILURE', 'service.UNAVAILABLE', 'zclient.IO_ERROR', 'relay.TIMEOUT'})
        return output

    def command(self, operation: str, *args, write=False):
        """Lista cerrada de comandos; valores multilinea son argumentos completos, nunca shell."""
        if operation not in (WRITES if write else READS):
            raise Error('OPERACION_NO_PERMITIDA', True)
        if any(not isinstance(value, str) or '\0' in value or len(value.encode('utf-8')) > 100000 for value in args):
            raise Error('ARGUMENTO_NO_ADMITIDO')
        if write:
            self.before_write()
        self.event('comando_inicio', operation=operation)
        return self._run(['/usr/sbin/runuser', '-u', 'zimbra', '--', '/opt/zimbra/bin/zmprov', '-l', operation, *args])

    def batch(self, operation: str, payload: str):
        """Solo ca/ma sensibles por relay propietario zimbra; no guarda secretos en disco."""
        if operation not in {'ca', 'ma'} or not payload.startswith(operation + ' ') or '\0' in payload:
            raise Error('BATCH_NO_PERMITIDO', True)
        if len(payload.encode('utf-8')) > 16000:
            raise Error('BATCH_DEMASIADO_GRANDE')
        self.before_write()
        self.event('comando_inicio', operation=operation)
        relay = core.BATCH_RELAY.replace('timeout=110', 'timeout=' + str(max(1, self.timeout - 5)))
        return self._run(['/usr/sbin/runuser', '-u', 'zimbra', '--', '/usr/bin/python3', '-I', '-c', relay],
                         payload.rstrip('\n') + '\nexit\n')

    def attrs(self, operation: str, target: str, *fields, missing_ok=False):
        """Consulta un objeto; solo NO_SUCH esperado significa ausencia, no conexión fallida."""
        try:
            output = self.command(operation, target, *fields)
            return distribution_list_attrs(output) if operation == 'gdl' else attrs_from_text(output)
        except Error as exc:
            if missing_ok and exc.code == MISSING.get(operation):
                return None
            raise

    def account(self, account: str, *fields, missing_ok=False):
        """Lectura mínima de cuenta con estado/COS/UUID, sin contraseñas salvo solicitud explícita privada."""
        address(account)
        return self.attrs('ga', account, *(fields or ('zimbraId', 'zimbraAccountStatus', 'zimbraCOSId')), missing_ok=missing_ok)

    def inventory(self, domains: set) -> set:
        """Una consulta gaa por dominio, en lugar de una ga por cada cuenta del plan."""
        found = set()
        for domain in sorted(domains):
            self.attrs('gd', domain, 'zimbraId')
            for line in self.command('gaa', domain).splitlines():
                if not line.strip() or line.startswith('#'):
                    continue
                value = address(line.strip())
                if value.rsplit('@', 1)[1] != domain:
                    raise Error('INVENTARIO_DESTINO_FUERA_DOMINIO', True)
                found.add(value)
        return found

    def preflight(self, cos: str, mailhost=None, validate_policy=True):
        """Detecta Ubuntu/build/nodo mailbox y política COS sin cambiar configuración global."""
        core.ensure_root()
        if platform.system() != 'Linux':
            raise Error('DESTINO_REQUIERE_LINUX', True)
        release = Path('/etc/os-release').read_text(encoding='utf-8')
        if not any(line in ('ID=ubuntu', 'ID="ubuntu"') for line in release.splitlines()):
            raise Error('DESTINO_REQUIERE_UBUNTU', True)
        version = self._run(['/usr/sbin/runuser', '-u', 'zimbra', '--', '/opt/zimbra/bin/zmcontrol', '-v']).strip()
        import re
        if not re.search(r'\b10\.\d+', version) or not ('foss' in version.lower() or 'open source' in version.lower()) or 'network edition' in version.lower():
            raise Error('BUILD_O_EDICION_NO_SOPORTADA', True)
        host = name(self._run(['/usr/sbin/runuser', '-u', 'zimbra', '--', '/opt/zimbra/bin/zmhostname']).strip())
        node = name(mailhost or host)
        if any(c.isspace() for c in node):
            raise Error('MAILHOST_INVALIDO', True)
        services = self.attrs('gs', node, 'zimbraServiceEnabled')
        if ('zimbraServiceEnabled', 'mailbox') not in services:
            raise Error('NODO_DESTINO_SIN_MAILBOX', True)
        cos_attrs = self.attrs('gc', name(cos), 'zimbraId', *core.PASSWORD_POLICY_FIELDS, *AUDIT_FIELDS)
        cos_id = one(cos_attrs, 'zimbraId')
        if not UUID.fullmatch(cos_id):
            raise Error('COS_DESTINO_UUID_INVALIDO', True)
        policy = {field: one(cos_attrs, field) for field in core.PASSWORD_POLICY_FIELDS if any(k == field for k, _ in cos_attrs)}
        if validate_policy:
            core.generate_temporary_password(policy)  # Comprobación local, sin publicar ni aplicar.
        return {'host': host, 'mailhost': node, 'version': version, 'kernel': platform.release(),
                'architecture': platform.machine(),
                'ubuntu': next((line.split('=', 1)[1].strip('"') for line in release.splitlines() if line.startswith('VERSION_ID=')), ''),
                'cos_id': cos_id, 'cos': cos, 'policy': policy,
                'audit': {field: one(cos_attrs, field) for field in AUDIT_FIELDS}}

    def create(self, account: str, target: dict, created=None) -> str:
        """Creación locked, COS y mailbox explícitos; verifica UUID/estado antes de devolver propiedad."""
        output = ''
        for attempt in range(1, 4):
            secret = temporary_password_for_account(account, target['policy'])
            try:
                output = self.batch('ca', 'ca {} {} zimbraAccountStatus locked zimbraCOSId {} zimbraMailHost {}\n'.format(
                    address(account), secret, target['cos_id'], target['mailhost']))
                break
            except PasswordRejected as exc:
                self.event('creacion_password_rechazada', current=attempt, total=3, reason_code=exc.reason_code)
                if attempt == 3 or exc.reason_code not in {'PASSWORD_CONTIENE_USUARIO', 'PASSWORD_COMUN_RECHAZADA'}:
                    raise
                if self.account(account, missing_ok=True) is not None:
                    raise Error('CREACION_AMBIGUA_REQUIERE_CONCILIACION', True) from None
                self.event('creacion_reintento', current=attempt + 1, total=3, reason_code=exc.reason_code)
        object_uuid = uuid_from_output(output)
        if created is not None:
            created(object_uuid)  # Persistir ID antes de una lectura que puede fallar transitoriamente.
        actual = self.account(account)
        if one(actual, 'zimbraId') != object_uuid or one(actual, 'zimbraAccountStatus') != 'locked' or one(actual, 'zimbraCOSId') != target['cos_id']:
            raise Error('CREACION_POSTCONDICION_INVALIDA')
        return object_uuid

    def set_attr(self, account: str, field: str, value: str):
        """Aplica un campo permitido por el llamador y verifica lectura posterior sin log de valor."""
        self.command('ma', account, field, value, write=True)
        actual = self.account(account, field)
        if one(actual, field) != value:
            raise Error('ATRIBUTO_NO_VERIFICADO')

    def check_hash(self, account: str, expected: str) -> bool:
        """Comparación constante en memoria; nunca retorna ni registra el hash actual."""
        value = one(self.account(account, 'userPassword'), 'userPassword')
        return hmac.compare_digest(value, expected)

    def apply_hash(self, account: str, expected: str):
        """Hash por pipe, con lectura privada de verificación antes de marcar la etapa completa."""
        if not core.valid_password_hash(expected):
            raise Error('HASH_NO_SOPORTADO')
        self.batch('ma', 'ma {} userPassword {}\n'.format(address(account), expected))
        if not self.check_hash(account, expected):
            raise Error('HASH_NO_VERIFICADO')
