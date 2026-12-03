#!/usr/bin/env python3
# Programa: backup_mensajes_v2_components.py
# Versión: 2.5.4; bundle: 1.0.0-rc1
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA
# País: Ecuador
# SPDX-License-Identifier: MPL-2.0
"""Captura componentes lógicos de una cuenta Zimbra en un staging privado.

No publica el backup final ni cifra. El motor Bash controla timeout, capacidad,
empaquetado, cifrado, checksum, estado y publicación sin sobrescritura.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET

import backup_mensajes_v2_stream as stream


VERSION = '2.5.4'
COMPATIBLE_RECORD_VERSIONS = ('2.5.0-rc1', '2.5.1-rc1', '2.5.2-rc1', '2.5.3-rc1', VERSION)
COMPONENT_ORDER = (
    'messages', 'contacts', 'calendars', 'tasks',
    'signatures', 'filters', 'tags',
)
MAIL = stream.MAIL
ACCOUNT = stream.ACCOUNT


class CaptureError(Exception):
    """Error cerrado; no debe contener cuenta, URL, contenido ni token."""


def local_name(tag):
    return tag.rsplit('}', 1)[-1]


def atomic_bytes(path, data):
    fd, temp = tempfile.mkstemp(prefix='.component.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temp, 0o600)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def atomic_text(path, text):
    atomic_bytes(path, text.encode('utf-8'))


def xml_bytes(element):
    return ET.tostring(element, encoding='utf-8', xml_declaration=True)


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def safe_tgz_member(entry, seen, windows_seen):
    """Validate one opaque Zimbra TGZ member; never extract it locally.

    A backslash is allowed only inside a regular-file basename, including
    repeated backslashes. Both POSIX and Windows interpretations must remain
    relative, traversal-free and unique.
    Return a fixed reason code without exposing the member name.
    """
    name = entry.name
    posix = PurePosixPath(name)
    windows = PureWindowsPath(name)
    if not name or '\x00' in name or posix.is_absolute() or '..' in posix.parts:
        return 'ruta-posix-insegura'
    if windows.is_absolute() or windows.drive or '..' in windows.parts:
        return 'ruta-windows-insegura'
    if name in seen or str(windows).casefold() in windows_seen:
        return 'ruta-duplicada'
    if not (entry.isfile() or entry.isdir()):
        return 'tipo-no-permitido'
    if '\\' in name:
        parts = name.split('/')
        leaf = parts[-1]
        if (not entry.isfile() or any('\\' in part for part in parts[:-1])
                or leaf.startswith('\\') or leaf.endswith('\\')
                or any(part in ('.', '..') for part in leaf.split('\\'))):
            return 'barra-invertida-fuera-de-nombre-regular'
    return None


def validate_tgz(path, require_message=False):
    seen, windows_seen = set(), set()
    files = 0
    messages = 0
    with tarfile.open(path, mode='r:gz') as archive:
        for entry in archive:
            reason = safe_tgz_member(entry, seen, windows_seen)
            if reason:
                raise CaptureError('validacion: TGZ inseguro (' + reason + ')')
            seen.add(entry.name)
            windows_seen.add(str(PureWindowsPath(entry.name)).casefold())
            if entry.isfile():
                files += 1
                messages += entry.name.lower().endswith('.eml')
                source = archive.extractfile(entry)
                if source is None:
                    raise CaptureError('validacion: miembro TGZ ilegible')
                for _ in iter(lambda: source.read(1024 * 1024), b''):
                    pass
    if files == 0:
        raise CaptureError('validacion: TGZ sin archivos')
    if require_message and messages == 0:
        raise CaptureError('validacion: TGZ de mensajes sin EML')


def validate_ics(path):
    if path.stat().st_size > 512 * 1024 * 1024:
        raise CaptureError('validacion: ICS excede limite')
    with path.open('rb') as source:
        start = source.read(65536).replace(b'\r', b'')
        if b'BEGIN:VCALENDAR\n' not in start:
            raise CaptureError('validacion: ICS sin cabecera')
        source.seek(max(0, path.stat().st_size - 65536))
        end = source.read().replace(b'\r', b'')
        if b'END:VCALENDAR\n' not in end and not end.rstrip().endswith(
                b'END:VCALENDAR'):
            raise CaptureError('validacion: ICS incompleto')


def parse_count(value):
    if value is None:
        return None
    if not re.fullmatch(r'[0-9]+', value):
        raise CaptureError('inventario: conteo de carpeta invalido')
    return int(value)


def folder_inventory(response):
    records = []

    def walk(node, parent):
        if local_name(node.tag) != 'folder':
            return
        name = node.get('name', '')
        folder_id = node.get('id', '')
        if (not name or any(ord(c) < 32 for c in name)
                or '/' in name or '\\' in name):
            raise CaptureError('inventario: nombre de carpeta invalido')
        is_root = folder_id == '1' or name == 'USER_ROOT'
        path = parent if is_root else parent + '/' + name
        if not is_root:
            if not re.fullmatch(r'[0-9]+', folder_id):
                raise CaptureError('inventario: id de carpeta invalido')
            records.append({
                'id': folder_id,
                'path': path,
                'view': node.get('view', 'unknown'),
                'count': parse_count(node.get('n')),
            })
        for child in node:
            if local_name(child.tag) == 'folder':
                walk(child, path)

    roots = [node for node in response if local_name(node.tag) == 'folder']
    if len(roots) != 1:
        raise CaptureError('inventario: raiz de carpetas inesperada')
    walk(roots[0], '')
    records.sort(key=lambda item: int(item['id']))
    return records


def selected_components(value):
    if value == 'all':
        return list(COMPONENT_ORDER)
    parts = value.split(',')
    if (not parts or any(not part or part not in COMPONENT_ORDER
                         for part in parts) or len(parts) != len(set(parts))):
        raise CaptureError('entrada: componentes invalidos')
    return [name for name in COMPONENT_ORDER if name in parts]


def add_record(records, root, component, path, fmt, status='captured',
               folder=None):
    relative = path.relative_to(root).as_posix()
    record = {
        'component': component,
        'path': relative,
        'format': fmt,
        'status': status,
        'size': path.stat().st_size,
        'sha256': digest(path),
    }
    if folder is not None:
        record['folder'] = {
            'id': folder['id'], 'path': folder['path'],
            'view': folder['view'], 'count': folder['count'],
        }
    records.append(record)


def empty_marker(path, kind, detail):
    atomic_text(path, json.dumps({
        'schema_version': '1', 'status': 'empty-verified',
        'kind': kind, 'evidence': detail,
    }, sort_keys=True, ensure_ascii=True) + '\n')


def unlink_if_exists(path):
    """Compatibilidad con Python 3.6 de Ubuntu 18.04."""
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def set_progress(root, value):
    atomic_text(root / '.progress', value + '\n')


def safe_target(directory, folder_id, suffix):
    if not re.fullmatch(r'[0-9]+', folder_id):
        raise CaptureError('inventario: id inseguro')
    return directory / (folder_id + suffix)


def capture_messages(session, root, scope, cutoff, records):
    directory = root / 'messages'
    directory.mkdir(mode=0o700)
    query = 'is:anywhere'
    if scope in ('last365', 'days'):
        if not re.fullmatch(r'[0-9]{13}', cutoff):
            raise CaptureError('entrada: corte temporal invalido')
        query = f'after:{cutoff} is:anywhere'

    request = ET.Element(f'{{{MAIL}}}SearchRequest',
                         {'types': 'message', 'limit': '1'})
    ET.SubElement(request, f'{{{MAIL}}}query').text = query
    response = session.mailbox_soap(request)
    inventory_path = directory / 'search.xml'
    atomic_bytes(inventory_path, xml_bytes(response))
    add_record(records, root, 'messages', inventory_path, 'soap-xml')
    has_item = any(local_name(node.tag) in ('m', 'c')
                   for node in response.iter())

    target = directory / 'messages.tgz'
    with target.open('wb') as output:
        status, _ = session.download_messages(output, query)
    if status == 204:
        unlink_if_exists(target)
        if has_item:
            raise CaptureError('mensajes: HTTP 204 contradice inventario')
        marker = directory / 'EMPTY.json'
        empty_marker(marker, 'messages', 'soap-search-zero-and-http-204')
        add_record(records, root, 'messages', marker, 'empty-marker',
                   status='empty-verified')
        return
    validate_tgz(target, require_message=has_item)
    add_record(records, root, 'messages', target, 'tgz')


def capture_folder_component(session, root, component, view, fmt, folders,
                             records):
    directory = root / component
    directory.mkdir(mode=0o700)
    selected = [folder for folder in folders if folder['view'] == view]
    if not selected:
        marker = directory / 'EMPTY.json'
        empty_marker(marker, component, 'no-local-folders-of-view')
        add_record(records, root, component, marker, 'empty-marker',
                   status='empty-verified')
        return
    for folder in selected:
        set_progress(root, f'{component}:folder-id={folder["id"]}')
        suffix = '.tgz' if fmt == 'tgz' else '.ics'
        target = safe_target(directory, folder['id'], suffix)
        with target.open('wb') as output:
            status, _ = session.download_folder(
                folder['path'], fmt, output, allow_empty=True)
        if status == 204:
            unlink_if_exists(target)
            if folder['count'] != 0:
                raise CaptureError(
                    f'{component}: HTTP 204 sin conteo cero verificable')
            marker = safe_target(directory, folder['id'], '.empty.json')
            empty_marker(marker, component, 'folder-count-zero-and-http-204')
            add_record(records, root, component, marker, 'empty-marker',
                       status='empty-verified', folder=folder)
            continue
        if fmt == 'tgz':
            validate_tgz(target)
        else:
            validate_ics(target)
        add_record(records, root, component, target, fmt, folder=folder)


def capture_soap(session, root, component, specs, records):
    directory = root / component
    directory.mkdir(mode=0o700)
    for filename, namespace, request_name in specs:
        set_progress(root, f'{component}:{request_name}')
        request = ET.Element(f'{{{namespace}}}{request_name}')
        response = session.mailbox_soap(request)
        target = directory / filename
        atomic_bytes(target, xml_bytes(response))
        # Releer para demostrar XML bien formado antes del manifest.
        ET.parse(target)
        add_record(records, root, component, target, 'soap-xml')


def capture(args):
    root = args.output_dir
    if (not root.is_absolute() or root.is_symlink() or not root.is_dir()
            or any(root.iterdir())):
        raise CaptureError('entrada: staging inseguro o no vacio')
    days_text = getattr(args, 'days', '')
    if args.scope == 'days':
        if (not re.fullmatch(r'[1-9][0-9]{0,3}', days_text)
                or int(days_text) > 3650
                or not re.fullmatch(r'[0-9]{13}', args.cutoff)):
            raise CaptureError('entrada: dias o corte temporal invalidos')
        days = int(days_text)
    elif args.scope == 'last365':
        if days_text not in ('', '365') or not re.fullmatch(r'[0-9]{13}', args.cutoff):
            raise CaptureError('entrada: corte last365 invalido')
        days = 365
    else:
        if days_text or args.cutoff:
            raise CaptureError('entrada: alcance full con corte temporal')
        days = None
    os.chmod(root, 0o700)
    components = selected_components(args.components)
    set_progress(root, 'authentication')
    session = stream.Exporter(args.account)

    set_progress(root, 'folder-inventory')
    folder_request = ET.Element(f'{{{MAIL}}}GetFolderRequest')
    folder_response = session.mailbox_soap(folder_request)
    folders = folder_inventory(folder_response)
    records = []
    folder_path = root / 'folders.xml'
    atomic_bytes(folder_path, xml_bytes(folder_response))
    add_record(records, root, 'inventory', folder_path, 'soap-xml')

    if 'messages' in components:
        set_progress(root, 'messages')
        capture_messages(session, root, args.scope, args.cutoff, records)
    if 'contacts' in components:
        set_progress(root, 'contacts')
        capture_folder_component(session, root, 'contacts', 'contact', 'tgz',
                                 folders, records)
    if 'calendars' in components:
        set_progress(root, 'calendars')
        capture_folder_component(session, root, 'calendars', 'appointment',
                                 'ics', folders, records)
    if 'tasks' in components:
        set_progress(root, 'tasks')
        capture_folder_component(session, root, 'tasks', 'task', 'ics',
                                 folders, records)
    if 'signatures' in components:
        set_progress(root, 'signatures')
        capture_soap(session, root, 'signatures', [
            ('signatures.xml', ACCOUNT, 'GetSignaturesRequest'),
            ('identities.xml', ACCOUNT, 'GetIdentitiesRequest'),
        ], records)
    if 'filters' in components:
        set_progress(root, 'filters')
        capture_soap(session, root, 'filters', [
            ('incoming.xml', MAIL, 'GetFilterRulesRequest'),
            ('outgoing.xml', MAIL, 'GetOutgoingFilterRulesRequest'),
        ], records)
    if 'tags' in components:
        set_progress(root, 'tags')
        capture_soap(session, root, 'tags', [
            ('tags.xml', MAIL, 'GetTagRequest'),
        ], records)

    manifest = {
        'schema_version': '1',
        'tool_version': getattr(args, 'record_version', VERSION),
        'artifact_format': 'account-bundle-v1',
        'components': components,
        'scope': args.scope,
        'days': days,
        'cutoff_epoch_ms': args.cutoff if days is not None else '',
        'folder_inventory': folders,
        'artifacts': records,
        'capture_status': 'complete',
        'verification_status': 'structural',
        'restore_test_status': 'not-tested',
    }
    (root / '.progress').unlink()
    atomic_text(root / 'COMPONENTS.json', json.dumps(
        manifest, ensure_ascii=True, indent=2, sort_keys=True) + '\n')
    print(json.dumps({
        'components': len(components), 'artifacts': len(records),
        'status': 'complete',
    }, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account', required=True)
    parser.add_argument('--components', required=True)
    parser.add_argument('--scope', choices=('full', 'last365', 'days'), required=True)
    parser.add_argument('--days', default='')
    parser.add_argument('--cutoff', default='')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--record-version', choices=COMPATIBLE_RECORD_VERSIONS,
                        default=VERSION, help='Versión del conjunto conservada al reanudar')
    args = parser.parse_args()
    try:
        capture(args)
    except (CaptureError, stream.ExportError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except stream.ssl.SSLError:
        print('tls: fallo de certificado o negociacion', file=sys.stderr)
        return 1
    except (OSError, ValueError, ET.ParseError, tarfile.TarError,
            stream.http.client.HTTPException):
        print('captura: fallo local, SOAP o REST; detalle sensible omitido',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    os.umask(0o077)
    sys.exit(main())
