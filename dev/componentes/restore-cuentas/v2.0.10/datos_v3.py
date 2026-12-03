"""Normaliza exclusivamente los datos necesarios del respaldo lógico V3."""
from __future__ import annotations
import io
from pathlib import Path
import re

import lectura_v3 as core
from infraestructura import Error, secure_path

UUID = re.compile(r'^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$')
BASIC = ('givenName', 'sn', 'displayName')
SIGNATURE_CONTENT = ('zimbraPrefMailSignature', 'zimbraPrefMailSignatureHTML')
SIGNATURE_LINKS = ('zimbraPrefDefaultSignatureId', 'zimbraPrefForwardReplySignatureId')
NO_SIGNATURE_ID = '11111111-1111-1111-1111-111111111111'  # ZmIdentity.SIG_ID_NONE.
IDENTITY_FIELDS = ('zimbraPrefFromDisplay', 'zimbraPrefFromAddress', 'zimbraPrefReplyToEnabled',
                   'zimbraPrefReplyToAddress', 'zimbraPrefReplyToDisplay')
FILTER_FIELDS = ('zimbraMailSieveScript', 'zimbraMailOutgoingSieveScript')
SOURCE_STATES = {'active', 'locked', 'lockout', 'closed', 'pending', 'maintenance'}
OMITTED = {core.PEM_OMITTED, core.ENCODED_OMITTED, core.OPAQUE_OMITTED}


def address(value: str) -> str:
    """Valida dirección como dato/argumento, nunca como una ruta o un comando."""
    core.validate_address(value, 'dirección')
    if any(not char.isprintable() for char in value) or any(char in value for char in '"\'<>;|`$'):
        raise Error('DIRECCION_NO_ADMITIDA')
    return value


def name(value: str) -> str:
    """Nombre COS/identidad sin controles ni flags; no publica el valor al rechazarlo."""
    core.validate_name(value, 'nombre de objeto')
    if not all(c.isprintable() for c in value) or '\t' in value:
        raise Error('NOMBRE_NO_ADMITIDO')
    return value


def one(attrs, key: str, default='') -> str:
    """Exige cardinalidad simple y valor no opaco; no devuelve cuerpos omitidos como datos."""
    values = [value for field, value in attrs if field == key]
    if len(values) > 1:
        raise Error('ATRIBUTO_SIMPLE_DUPLICADO')
    value = values[0] if values else default
    if value in OMITTED:
        raise Error('ATRIBUTO_CODIFICADO_NO_SOPORTADO')
    return value


def many(attrs, key: str) -> set:
    """Recupera conjunto multivaluado sin duplicados; los valores opacos requieren revisión."""
    values = {value for field, value in attrs if field == key}
    if values & OMITTED:
        raise Error('ATRIBUTO_CODIFICADO_NO_SOPORTADO')
    return values


class TextAttrs:
    """Adaptador de texto en memoria para el lector probado, sin escribir contenido sensible."""
    name = 'respuesta.attrs'

    def __init__(self, text: str):
        self.text = text

    def is_file(self):
        return True

    def is_symlink(self):
        return False

    def open(self, *_args, **_kwargs):
        return io.StringIO(self.text)


def blocks_from_text(text: str):
    """Interpreta respuestas con el mismo contrato multilínea que los archivos V3."""
    try:
        return core.parse_attrs(TextAttrs(text))
    except (core.RestoreError, UnicodeError, ValueError):
        raise Error('RESPUESTA_ATTRS_NO_INTERPRETABLE') from None


def attrs_from_text(text: str):
    """Una consulta simple no puede devolver múltiples objetos sin revisión."""
    blocks = blocks_from_text(text)
    if len(blocks) != 1:
        raise Error('RESPUESTA_OBJETO_NO_UNICA')
    return blocks[0][1]


def distribution_list_attrs(text: str, expected_members=None):
    """Lee gdl en memoria; valida pie members y contrasta conjunto externo si se proporciona.

    Uso exclusivo para listas: no relaja el lector genérico. Errores son códigos
    sin valores; la cola solo admite direcciones y líneas vacías, nunca comandos.
    """
    lines = text.splitlines()
    markers = [index for index, line in enumerate(lines) if line == 'members']
    footer = None
    if markers:
        if len(markers) != 1 or markers[0] == 0 or lines[markers[0] - 1].strip():
            raise Error('LISTA_SECCION_MEMBERS_INVALIDA')
        position = markers[0]
        footer = {address(line.strip()) for line in lines[position + 1:] if line.strip()}
        text = '\n'.join(lines[:position]) + '\n'
    attrs = attrs_from_text(text)
    has_members_attribute = any(field == 'zimbraMailForwardingAddress' for field, _ in attrs)
    attribute_members = {address(value) for value in many(attrs, 'zimbraMailForwardingAddress')}
    if footer is not None and has_members_attribute and footer != attribute_members:
        raise Error('LISTA_MEMBERS_ATRIBUTOS_DIFIEREN')
    if expected_members is not None:
        if ((footer is not None and footer != expected_members) or
                (has_members_attribute and attribute_members != expected_members)):
            raise Error('LISTA_MEMBERS_ARCHIVO_DIFIERE')
    if footer is not None and not has_members_attribute:
        attrs.extend(('zimbraMailForwardingAddress', value) for value in sorted(footer))
    return attrs


class Source:
    """Respaldo completo verificado; selección en memoria, sin editar índices o hashes."""
    def __init__(self, root: str):
        secure_path(Path(root))
        if any(path.is_file() and path.stat().st_size > 16 * 1024 * 1024
               for path in [Path(root) / 'MANIFEST.json', Path(root) / 'SHA256SUMS', Path(root) / 'RUN_STATUS.tsv',
                            *Path(root).joinpath('inventory').glob('*-index.tsv')]):
            raise Error('METADATOS_RESPALDO_DEMASIADO_GRANDES', True)
        self.backup = core.validate_backup(root)
        self.root = self.backup.root
        self.accounts = self.backup.accounts
        self.list_index = self.backup.distribution_lists
        # El lector V1 verificaba todas las entradas declaradas; además exigimos cobertura.
        entries = self.root.joinpath('SHA256SUMS').read_text(encoding='utf-8').splitlines()
        self.covered = {Path(line[66:]).as_posix() for line in entries if line.strip()}
        self.require('MANIFEST.json')
        self.require('RUN_STATUS.tsv')
        for filename in ('accounts-index.tsv', 'domains-index.tsv', 'servers-index.tsv', 'distribution-lists-index.tsv'):
            self.require('inventory/' + filename)
        if (self.root / 'inventory/calendar-resources-index.tsv').exists():
            self.require('inventory/calendar-resources-index.tsv')
        self.cache = {}

    def require(self, relative: str) -> Path:
        """Rechaza datos usados que no tengan entrada en el índice SHA verificado."""
        if relative not in self.covered:
            raise Error('FUENTE_SIN_CHECKSUM', True)
        return self.root / relative

    def attrs(self, relative: str):
        """Lee un objeto desde ruta controlada y cubierta por checksum, sin publicar valores."""
        path = self.require(relative)
        if path.stat().st_size > 8 * 1024 * 1024:
            raise Error('ATRIBUTOS_DEMASIADO_GRANDES')
        try:
            return core.attrs_for_single_object(path)
        except (core.RestoreError, UnicodeError, ValueError):
            raise Error('ATRIBUTOS_ORIGEN_NO_INTERPRETABLES') from None

    def blocks(self, relative: str):
        """Lee firmas/identidades sin convertir texto vacío en un fallo de creación."""
        path = self.require(relative)
        if path.stat().st_size > 8 * 1024 * 1024:
            raise Error('COMPONENTE_DEMASIADO_GRANDE')
        try:
            return core.parse_attrs(path)
        except (core.RestoreError, UnicodeError, ValueError):
            raise Error('COMPONENTE_ORIGEN_NO_INTERPRETABLE') from None

    def select(self, domain=None, accounts_file=None, account_ids=None) -> list:
        """Selecciona con UN criterio explícito y valida inexistentes; nunca restaura todo implícitamente."""
        if sum(bool(value) for value in (domain, accounts_file, account_ids)) != 1:
            raise Error('SELECCION_OBLIGATORIA_Y_UNICA', True)
        if domain:
            name(domain)
            selected = [key for key, value in self.accounts.items() if value.rsplit('@', 1)[1] == domain]
        elif account_ids:
            if any(not re.fullmatch(r'[0-9]{8}', key) or key not in self.accounts for key in account_ids):
                raise Error('ID_SELECCION_NO_EXISTE', True)
            selected = sorted(set(account_ids))
        else:
            path = secure_path(Path(accounts_file))
            from infraestructura import private_file
            private_file(path)
            if path.stat().st_size > 1024 * 1024:
                raise Error('SELECCION_DEMASIADO_GRANDE', True)
            values = {address(line.strip()) for line in path.read_text(encoding='utf-8').splitlines()
                      if line.strip() and not line.lstrip().startswith('#')}
            reverse = {value: key for key, value in self.accounts.items()}
            if values - reverse.keys():
                raise Error('CUENTAS_SELECCION_NO_EXISTEN', True)
            selected = sorted(reverse[value] for value in values)
        if not selected:
            raise Error('SELECCION_VACIA', True)
        return selected

    def account(self, object_id: str) -> dict:
        """Datos en memoria: solo campos básicos y componentes explícitos; nada se copia ciegamente."""
        if object_id in self.cache:
            return self.cache[object_id]
        folder = 'zimbra/accounts/' + object_id + '/'
        attrs = self.attrs(folder + 'account.attrs')
        state = one(attrs, 'zimbraAccountStatus').lower()
        if state not in SOURCE_STATES:
            raise Error('ESTADO_ORIGEN_NO_RECONOCIDO')
        basic = {field: one(attrs, field) for field in BASIC if any(k == field for k, _ in attrs)}
        if any(len(value) > 4096 or not all(c.isprintable() for c in value) for value in basic.values()):
            raise Error('ATRIBUTO_BASICO_NO_VALIDO')
        aliases = sorted(address(value) for value in many(attrs, 'zimbraMailAlias'))
        component_errors = {}
        parsed = {}
        for component, filename in (('signatures', 'signatures.attrs'), ('identities', 'identities.attrs')):
            try:
                parsed[component] = self.blocks(folder + filename)
            except Error as exc:
                if exc.systemic:
                    raise
                parsed[component] = []
                component_errors[component] = exc.code
        signatures, identities = parsed['signatures'], parsed['identities']
        result = {'id': object_id, 'address': address(self.accounts[object_id]), 'state': state,
                  'basic': basic, 'aliases': aliases, 'attrs': attrs,
                  'signatures': signatures, 'identities': identities,
                  'component_errors': component_errors,
                  'filters': {field: one(attrs, field) for field in FILTER_FIELDS if any(k == field for k, _ in attrs)}}
        self.cache[object_id] = result
        return result

    def password_hash(self, object_id: str) -> str:
        """Recupera hash actual solo al aplicarlo; no se conserva en manifiesto, journal o reportes."""
        if not self.backup.has_password_hashes:
            raise Error('RESPALDO_SIN_HASHES', True)
        from infraestructura import private_file
        private_file(self.root / 'zimbra/sensitive/password-hashes' / (object_id + '.attrs'))
        attrs = self.attrs('zimbra/sensitive/password-hashes/' + object_id + '.attrs')
        value = one(attrs, 'userPassword')
        if not value:
            raise Error('HASH_ORIGEN_AUSENTE')
        if not core.valid_password_hash(value):
            raise Error('HASH_NO_SOPORTADO')
        return value

    def lists(self, selected: list, whole_domain=False):
        """Listas estáticas del dominio elegido o referenciadas por miembros seleccionados."""
        addresses = {self.accounts[key] for key in selected}
        domains = {value.rsplit('@', 1)[1] for value in addresses}
        rows = []
        for key, value in self.list_index.items():
            folder = 'zimbra/distribution-lists/' + key
            members_path = self.require(folder + '.members')
            if members_path.stat().st_size > 8 * 1024 * 1024:
                raise Error('MIEMBROS_DEMASIADO_GRANDES', True)
            members = {address(line.strip()) for line in members_path.read_text(encoding='utf-8').splitlines() if line.strip()}
            if not members & addresses and not (whole_domain and value.rsplit('@', 1)[1] in domains):
                continue
            attrs_path = self.require(folder + '.attrs')
            if attrs_path.stat().st_size > 8 * 1024 * 1024:
                raise Error('ATRIBUTOS_DEMASIADO_GRANDES')
            try:
                attrs = distribution_list_attrs(attrs_path.read_text(encoding='utf-8'), members)
            except (UnicodeError, ValueError):
                raise Error('ATRIBUTOS_ORIGEN_NO_INTERPRETABLES') from None
            rows.append({'id': key, 'address': address(value), 'members': members,
                         'attrs': attrs, 'outside_domain': value.rsplit('@', 1)[1] not in domains,
                         'dynamic': one(attrs, 'zimbraIsDynamicGroup', 'FALSE').upper() == 'TRUE' or bool(one(attrs, 'memberURL')),
                         'aliases': sorted(address(a) for a in many(attrs, 'zimbraMailAlias'))})
        return rows
