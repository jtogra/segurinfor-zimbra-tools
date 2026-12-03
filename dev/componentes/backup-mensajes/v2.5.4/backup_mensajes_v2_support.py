#!/usr/bin/env python3
# Programa: backup_mensajes_v2_support.py
# Versión: 2.5.4; bundle: 1.0.0-rc1
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA
# País: Ecuador
# SPDX-License-Identifier: MPL-2.0
"""Validación/reportes locales V2; biblioteca estándar, sin llamadas a Zimbra.

Entradas: inventario TSV privado, estados por ID, bundles TGZ y config.
Salidas: informes atómicos, manifest JSON y catálogo SHA-256 de archivos válidos.
No extrae correos ni interpreta configuraciones como código. No imprime PII.
"""
import argparse
import base64
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

from backup_mensajes_v2_components import safe_tgz_member

HEADER = ['id', 'account', 'domain', 'mailbox_bytes', 'status', 'user_path_id']
COMPONENTS = ('messages', 'contacts', 'calendars', 'tasks', 'signatures', 'filters', 'tags')
ACCOUNT = re.compile(r'[A-Za-z0-9][A-Za-z0-9._+%\-]{0,63}@[A-Za-z0-9][A-Za-z0-9.\-]{0,251}\Z')


class TgzValidationError(ValueError):
    """Razón cerrada de rechazo; no incluye nombres internos del archivo."""


def atomic(path, data):
    """Publicar informes de control con fsync y replace en el mismo filesystem."""
    fd, temp = tempfile.mkstemp(prefix='.report.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def valid_account(value):
    if not ACCOUNT.fullmatch(value) or '..' in value:
        return False
    labels = value.split('@')[1].split('.')
    return len(labels) > 1 and all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', x) for x in labels)


def encoded(account):
    return base64.urlsafe_b64encode(account.split('@')[0].encode()).decode().rstrip('=')


REQUEST_HEADER = 'linea\tcuenta\tresultado\n'
REQUEST_REASONS = ('direccion-invalida', 'duplicada', 'fuera-del-dominio', 'excluida-cuenta-tecnica', 'no-existe')


def printable(value):
    """Cuenta solicitada apta para un informe TSV de una línea."""
    return ''.join('?' if (ord(c) < 32 or ord(c) == 127) else c for c in value)[:320]


def requested_selection(root, requested, existing, excluded, domain):
    """Cruzar la lista del operador con zmprov gaa; nunca adivinar cuentas.

    Devuelve las cuentas que existen (con la grafía de Zimbra) y escribe
    informes/cuentas_solicitadas.tsv (todas las líneas) y
    informes/cuentas_no_encontradas.tsv (las que no se respaldarán y por qué;
    una línea duplicada no cuenta, porque la cuenta ya se respalda una vez).
    """
    by_key = {a.lower(): a for a in existing if a}
    selected, seen, report = [], set(), []
    for number, line in enumerate(requested.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
        value = line.strip()
        if not value or value.startswith('#'):
            continue
        key = value.lower()
        if any(c in value for c in '\t\r\x00') or not valid_account(value):
            result = 'direccion-invalida'
        elif key in seen:
            result = 'duplicada'
        elif domain and key.rsplit('@', 1)[-1] != domain.lower():
            result = 'fuera-del-dominio'
        elif key in excluded:
            result = 'excluida-cuenta-tecnica'
        elif key not in by_key:
            result = 'no-existe'
        else:
            result = 'incluida'
            selected.append(by_key[key])
        if result != 'direccion-invalida':
            seen.add(key)
        report.append((str(number), printable(value), result))
    atomic(root/'informes/cuentas_solicitadas.tsv', REQUEST_HEADER+''.join('\t'.join(r)+'\n' for r in report))
    atomic(root/'informes/cuentas_no_encontradas.tsv', REQUEST_HEADER+''.join('\t'.join(r)+'\n' for r in report if r[2] not in ('incluida', 'duplicada')))
    if not report:
        raise ValueError('lista de cuentas vacía')
    return selected


def requested_summary(root):
    path = root/'informes/cuentas_solicitadas.tsv'
    if not path.exists():
        return None
    results = [line.split('\t')[2] for line in path.read_text().splitlines()[1:] if line]
    summary = {'requested': len(results), 'included': results.count('incluida')}
    summary['not_included'] = summary['requested'] - summary['included'] - results.count('duplicada')
    for reason in REQUEST_REASONS:
        summary[reason.replace('-', '_')] = results.count(reason)
    return summary


def inventory(root, raw, exclusions, domain, requested=None):
    excluded = {x.strip().lower() for x in exclusions.read_text().splitlines() if x.strip() and not x.startswith('#')}
    existing = sorted(set(raw.read_text().splitlines()))
    records, omitted = [], []
    if requested is not None:
        # Con lista del operador solo se respaldan cuentas que zmprov confirma.
        existing = sorted(requested_selection(root, requested, existing, excluded, domain))
        omitted = sorted(a for a in set(raw.read_text().splitlines()) if a.lower() in excluded)
    for account in existing:
        if not account:
            continue
        # Cuentas inválidas no se pasan al shell; se preservan como pendientes.
        if domain and account.rsplit('@', 1)[-1].lower() != domain.lower():
            continue
        if account.lower() in excluded:
            if requested is None:
                omitted.append(account)
            continue
        valid = valid_account(account)
        records.append([f'{len(records)+1:08d}', account, account.split('@')[-1] if valid else '-', '-1', 'pending' if valid else 'invalid', encoded(account) if valid else '-'])
    if requested is not None:
        omitted = [a for a in omitted if not domain or a.rsplit('@', 1)[-1].lower() == domain.lower()]
    if not records:
        raise ValueError('sin cuentas en alcance')
    # CSV quoting no compatible con read Bash: rechazar controles en nombres.
    if any(any(c in row[1] for c in '\t\r\n\x00') for row in records):
        raise ValueError('entrada de inventario con caracteres de control')
    atomic(root/'inventario/cuentas.tsv', '\t'.join(HEADER)+'\n'+''.join('\t'.join(r)+'\n' for r in records))
    atomic(root/'informes/cuentas_tecnicas_excluidas.txt', ''.join(x+'\n' for x in omitted))


def rows(root):
    with (root/'inventario/cuentas.tsv').open(newline='') as stream:
        reader = csv.DictReader(stream, delimiter='\t')
        if reader.fieldnames != HEADER:
            raise ValueError('cabecera inválida')
        data = list(reader)
    seen = set()
    for n, row in enumerate(data, 1):
        if None in row or None in row.values() or row['id'] != f'{n:08d}' or row['account'] in seen:
            raise ValueError('inventario inválido')
        seen.add(row['account'])
        if row['status'] != 'invalid' and (not valid_account(row['account']) or row['domain'] != row['account'].split('@')[1] or row['user_path_id'] != encoded(row['account'])):
            raise ValueError('ruta de cuenta inválida')
    if not data:
        raise ValueError('inventario vacío')
    return data


def states(root):
    result = []
    for row in rows(root):
        path = root/'estado/cuentas'/f"{row['id']}.tsv"
        status = path.read_text().strip().split('\t') if path.exists() else ['pending', 'sin-intentar', '-', '-', '-']
        if len(status) != 5:
            raise ValueError('estado inválido')
        result.append((row, status))
    return result


def reports(root):
    data = states(root)
    atomic(root/'informes/cuentas_exitosas.txt', ''.join(r['account']+'\n' for r, s in data if s[0] == 'ok'))
    atomic(root/'informes/cuentas_no_respaldadas.txt', ''.join(r['account']+'\n' for r, s in data if s[0] != 'ok'))
    atomic(root/'informes/cuentas_no_respaldadas.tsv', 'id\tcuenta\testado\tfase\tcodigo\tcausa\tdiagnostico\n'+''.join('\t'.join([r['id'], r['account']]+s)+'\n' for r, s in data if s[0] != 'ok'))


def config(root):
    result = {}
    for line in (root/'RUN_CONFIG.tsv').read_text().splitlines():
        key, value = line.split('\t', 1)
        result[key] = value
    return result


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def artifacts(root):
    run_config = config(root)
    if run_config.get('artifact_format') != 'account-bundle-v1':
        raise ValueError('formato de artefacto no compatible')
    ext = '.gpg' if run_config['protection'] == 'gpg' else ''
    for row, state in states(root):
        if state[0] == 'ok':
            path = root/'dominios'/row['domain']/'usuarios'/row['user_path_id']/('cuenta.tgz'+ext)
            if path.is_symlink() or root.resolve() not in path.resolve().parents:
                raise ValueError('artefacto fuera del conjunto')
            yield path


def catalog(root):
    lines = []
    for path in artifacts(root):
        actual = digest(path)
        if actual != Path(str(path)+'.sha256').read_text().split()[0]:
            raise ValueError('checksum no coincide')
        lines.append(actual+'  '+path.relative_to(root).as_posix()+'\n')
    for path in [root/'MANIFEST.json', root/'RUN_CONFIG.tsv', root/'inventario/cuentas.tsv', *sorted((root/'informes').glob('*'))]:
        lines.append(digest(path)+'  '+path.relative_to(root).as_posix()+'\n')
    atomic(root/'SHA256SUMS', ''.join(lines))


def validate_tar(path):
    members = messages = 0
    # Leer sin extraer con las mismas reglas que el capturador.
    seen, windows_seen = set(), set()
    with gzip.open(path, 'rb') as compressed:
        with tarfile.open(fileobj=compressed, mode='r|') as archive:
            for entry in archive:
                reason = safe_tgz_member(entry, seen, windows_seen)
                if reason:
                    raise TgzValidationError('miembro TGZ inseguro (' + reason + ')')
                seen.add(entry.name)
                windows_seen.add(str(PureWindowsPath(entry.name)).casefold())
                members += 1
                if entry.isfile():
                    messages += entry.name.lower().endswith('.eml')
                    stream = archive.extractfile(entry)
                    for _ in iter(lambda: stream.read(1024*1024), b''):
                        pass
        # Agotar GZIP para comprobar su CRC, sin releer el archivo completo.
        for _ in iter(lambda: compressed.read(1024*1024), b''):
            pass
    print(json.dumps({'members': members, 'eml_files': messages, 'restore_test': 'not-tested'}))


def safe_member_name(name):
    """Normalizar el prefijo ./ de tar sin permitir rutas ambiguas."""
    while name.startswith('./'):
        name = name[2:]
    value = PurePosixPath(name)
    if (not name or value.is_absolute() or '..' in value.parts
            or '\\' in name or any(part in ('', '.') for part in value.parts)):
        raise ValueError('ruta interna insegura')
    return value.as_posix()


def validate_bundle(path, expected_components=''):
    """Validar estructura, inventario y hashes internos sin extraer archivos."""
    seen, regular = set(), {}
    with tarfile.open(path, mode='r:gz') as archive:
        for entry in archive:
            if entry.name in ('.', './') and entry.isdir():
                continue
            name = safe_member_name(entry.name)
            if name in seen or not (entry.isfile() or entry.isdir()):
                raise ValueError('miembro bundle inseguro o duplicado')
            seen.add(name)
            if entry.isfile():
                regular[name] = entry
        manifest_entry = regular.get('COMPONENTS.json')
        if manifest_entry is None or manifest_entry.size > 8 * 1024 * 1024:
            raise ValueError('manifest de componentes ausente o excesivo')
        source = archive.extractfile(manifest_entry)
        if source is None:
            raise ValueError('manifest de componentes ilegible')
        manifest = json.load(source)
        selected = manifest.get('components')
        if (manifest.get('schema_version') != '1'
                or manifest.get('artifact_format') != 'account-bundle-v1'
                or manifest.get('capture_status') != 'complete'
                or not isinstance(selected, list) or not selected
                or len(selected) != len(set(selected))
                or any(item not in COMPONENTS for item in selected)):
            raise ValueError('manifest de componentes inválido')
        canonical = [item for item in COMPONENTS if item in selected]
        if selected != canonical:
            raise ValueError('orden de componentes no canónico')
        if expected_components and selected != expected_components.split(','):
            raise ValueError('componentes no coinciden con la ejecución')
        records = manifest.get('artifacts')
        if not isinstance(records, list) or not records:
            raise ValueError('inventario de artefactos vacío')
        listed = set()
        represented = set()
        for record in records:
            if not isinstance(record, dict):
                raise ValueError('registro de artefacto inválido')
            name = safe_member_name(str(record.get('path', '')))
            member = regular.get(name)
            expected = record.get('sha256')
            size = record.get('size')
            component = record.get('component')
            if (name in listed or member is None or type(size) is not int
                    or size < 0 or member.size != size
                    or not isinstance(expected, str)
                    or not re.fullmatch(r'[a-f0-9]{64}', expected)
                    or component not in (*COMPONENTS, 'inventory')):
                raise ValueError('registro o miembro interno inválido')
            listed.add(name)
            represented.add(component)
            value = hashlib.sha256()
            source = archive.extractfile(member)
            if source is None:
                raise ValueError('artefacto interno ilegible')
            for block in iter(lambda: source.read(1024 * 1024), b''):
                value.update(block)
            if value.hexdigest() != expected:
                raise ValueError('checksum interno no coincide')
        if set(regular) != listed | {'COMPONENTS.json'}:
            raise ValueError('archivo interno no inventariado')
        if 'inventory' not in represented or any(x not in represented for x in selected):
            raise ValueError('componente seleccionado no representado')
    print(json.dumps({'components': selected, 'artifacts': len(records),
                      'restore_test': 'not-tested'}, sort_keys=True))


def classify(path, rc):
    if rc in ('124', '137'):
        return 'timeout'
    with path.open(errors='replace') as stream:
        text = stream.read(65536).lower()
    for needle, category in [('outofmemoryerror', 'memoria-java-agotada'), ('http 204', 'sin-contenido-http-204'), ('tls:', 'tls'), ('autenticacion:', 'autenticacion')]:
        if needle in text:
            return category
    for needle, category in [('no space left', 'sin-espacio'), ('quota', 'cuota'), ('permission denied', 'permiso-denegado'), ('auth', 'autenticacion'), ('timeout', 'timeout'), ('timed out', 'timeout'), ('connection', 'conexion'), ('ssl', 'tls'), ('certificate', 'tls'), ('no such', 'objeto-no-encontrado')]:
        if needle in text:
            return category
    return 'fallo-comando'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['inventory', 'requested', 'validate', 'reports', 'manifest', 'catalog', 'tar', 'bundle', 'classify'])
    parser.add_argument('path', type=Path)
    parser.add_argument('extra', nargs='*')
    args = parser.parse_args()
    root = args.path
    if args.action == 'inventory':
        inventory(root, Path(args.extra[0]), Path(args.extra[1]), args.extra[2],
                  Path(args.extra[3]) if len(args.extra) > 3 and args.extra[3] else None)
    elif args.action == 'requested':
        summary = requested_summary(root)
        print(summary['not_included'] if summary else 0)
    elif args.action == 'validate':
        print(len(rows(root)))
    elif args.action == 'reports':
        reports(root)
    elif args.action == 'catalog':
        catalog(root)
    elif args.action == 'tar':
        validate_tar(root)
    elif args.action == 'bundle':
        validate_bundle(root, args.extra[0] if args.extra else '')
    elif args.action == 'classify':
        print(classify(root, args.extra[0]))
    else:
        data = states(root)
        ok = sum(s[0] == 'ok' for _, s in data)
        value = {'schema_version': '3', 'tool_version': args.extra[0], 'source_and_scope': config(root), 'completed_at': datetime.now(timezone.utc).isoformat(), 'accounts': len(data), 'successful': ok, 'pending': len(data)-ok, 'capture_status': 'complete' if ok == len(data) else 'partial', 'verification_status': 'structural-for-successful-accounts', 'restore_test_status': 'not-tested', 'authenticity': 'not-signed', 'known_pending_bytes': int(args.extra[1]), 'captured_bytes': int(args.extra[2])}
        summary = requested_summary(root)
        if summary:
            value['requested_accounts'] = summary
            requested_file = root/'inventario/cuentas_solicitadas.txt'
            value['requested_accounts_sha256'] = hashlib.sha256(requested_file.read_bytes()).hexdigest()
            if summary['not_included']:
                value['capture_status'] = 'partial'
        atomic(root/'MANIFEST.json', json.dumps(value, ensure_ascii=True, indent=2)+'\n')


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except TgzValidationError as exc:
        print('ERROR: ' + str(exc), file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, KeyError, IndexError, csv.Error, tarfile.TarError, EOFError):
        print('ERROR: validación o escritura local fallida (detalle sensible omitido).', file=sys.stderr)
        sys.exit(1)
