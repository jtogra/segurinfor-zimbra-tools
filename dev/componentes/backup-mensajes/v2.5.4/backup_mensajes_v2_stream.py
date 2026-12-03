#!/usr/bin/env python3
# Programa: backup_mensajes_v2_stream.py
# Versión: 2.5.4; bundle: 1.0.0-rc1
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA
# País: Ecuador
# SPDX-License-Identifier: MPL-2.0
"""Cliente REST/SOAP acotado en memoria. Secretos exclusivamente en memoria.

El modo CLI conserva stdout exclusivamente para el TGZ de mensajes. La clase
Exporter permite al capturador 2.3.0-rc1 obtener componentes con una sola sesión
delegada por cuenta. stderr usa diagnósticos cerrados.
"""
import argparse
import http.client
import os
import re
import ssl
import sys
import xml.etree.ElementTree as ET
from urllib.parse import quote, urlencode, urlsplit

SOAP = 'http://www.w3.org/2003/05/soap-envelope'
ADMIN = 'urn:zimbraAdmin'
MAIL = 'urn:zimbraMail'
ACCOUNT = 'urn:zimbraAccount'
CHUNK = 1024 * 1024
SOAP_LIMIT = 16 * 1024 * 1024


class ExportError(Exception):
    """Solo mensajes controlados: nunca incluir respuesta ni URL remotas."""


def origin(value):
    p = urlsplit(value)
    if (p.scheme != 'https' or not p.hostname or p.username or p.password
            or p.path not in ('', '/') or p.query or p.fragment
            or any(c.isspace() for c in value)):
        raise ExportError('configuracion: endpoint HTTPS invalido')
    return p.hostname, p.port or 443


def request(endpoint, context, method, path, body=None, headers=None):
    host, port = origin(endpoint)
    conn = http.client.HTTPSConnection(host, port, context=context, timeout=60)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        return conn, conn.getresponse()
    except Exception:
        conn.close()
        raise


def soap_document(endpoint, context, operation, token=None,
                  path='/service/admin/soap'):
    envelope = ET.Element(ET.QName(SOAP, 'Envelope'))
    header = ET.SubElement(envelope, ET.QName(SOAP, 'Header'))
    if token:
        ctx = ET.SubElement(header, '{urn:zimbra}context')
        ET.SubElement(ctx, '{urn:zimbra}authToken').text = token
    ET.SubElement(envelope, ET.QName(SOAP, 'Body')).append(operation)
    conn, response = request(endpoint, context, 'POST', path,
                             ET.tostring(envelope, encoding='utf-8'),
                             {'Content-Type': 'application/soap+xml; charset=utf-8'})
    try:
        if response.status != 200:
            raise ExportError(f'autenticacion: HTTP {response.status}')
        raw = response.read(SOAP_LIMIT + 1)
        if (len(raw) > SOAP_LIMIT or b'<!DOCTYPE' in raw.upper()
                or b'<!ENTITY' in raw.upper()):
            raise ExportError('soap: respuesta invalida o demasiado grande')
        root = ET.fromstring(raw)
        if root.find(f'.//{{{SOAP}}}Fault') is not None:
            raise ExportError('soap: respuesta con Fault')
        return root
    finally:
        conn.close()


def soap(endpoint, context, operation, token=None):
    root = soap_document(endpoint, context, operation, token)
    try:
        auth = root.find(f'.//{{{ADMIN}}}authToken')
        if auth is None:
            raise ExportError('autenticacion: token ausente o SOAP Fault')
        value = auth.text or ''
        if not re.fullmatch(r'[A-Za-z0-9._~-]+', value):
            raise ExportError('autenticacion: formato de token invalido')
        return value
    except ExportError:
        raise


def credentials():
    # Mismo usuario/password local que utiliza zmmailbox -z; no subprocess,
    # argumentos secretos, ficheros temporales de tokens ni carga con source.
    root = ET.parse('/opt/zimbra/conf/localconfig.xml').getroot()
    values = {k.get('name'): k.findtext('value') for k in root.findall('key')
              if k.get('name') in ('zimbra_ldap_user', 'zimbra_ldap_password')}
    # LC.java define zimbra_ldap_user="zimbra" cuando no existe la clave.
    # Una clave explícita vacía es inválida; nunca inventar una contraseña.
    user = values.get('zimbra_ldap_user', 'zimbra')
    if not user or not user.strip():
        raise ExportError('autenticacion: usuario local explicito vacio')
    if not values.get('zimbra_ldap_password'):
        raise ExportError('autenticacion: password local ausente o vacio')
    return user, values['zimbra_ldap_password']


def copy_response(response, output, allow_empty=False):
    if response.status == 204 and allow_empty:
        return 204, 0
    if response.status != 200:
        raise ExportError(f'exportacion: HTTP {response.status}; no se publica respaldo')
    length = response.getheader('Content-Length')
    if length is not None and not re.fullmatch(r'[0-9]+', length):
        raise ExportError('exportacion: longitud HTTP invalida')
    total = 0
    while True:
        block = response.read(CHUNK)
        if not block:
            break
        output.write(block)
        output.flush()
        total += len(block)
    if total == 0 or (length is not None and total != int(length)):
        raise ExportError('exportacion: respuesta vacia o truncada')
    return 200, total


def valid_account(account):
    return bool(re.fullmatch(
        r'[A-Za-z0-9][A-Za-z0-9._+%\-]*@[A-Za-z0-9.-]+', account))


def valid_cli_relative(relative):
    return bool(re.fullmatch(
        r'/\?fmt=tgz&types=message(?:&meta=1)?'
        r'(?:&query=(?:after:[0-9]+|is:anywhere|'
        r'after:[0-9]+(?:%20| )is:anywhere))?', relative))


def encoded_folder(folder):
    if (not folder.startswith('/') or folder == '/' or '//' in folder
            or '\\' in folder or any(ord(c) < 32 for c in folder)):
        raise ExportError('entrada: ruta de carpeta invalida')
    parts = folder.split('/')[1:]
    if not parts or any(part in ('', '.', '..') for part in parts):
        raise ExportError('entrada: ruta de carpeta invalida')
    return '/' + '/'.join(quote(part, safe='') for part in parts)


class Exporter:
    """Sesión delegada de una cuenta, reutilizable por todos sus componentes."""

    def __init__(self, account):
        if not valid_account(account):
            raise ExportError('entrada: cuenta invalida')
        self.account = account
        self.admin = os.environ.get('ZIMBRA_BACKUP_ADMIN_URL', '')
        self.rest = os.environ.get('ZIMBRA_BACKUP_REST_URL', '')
        origin(self.admin)
        origin(self.rest)
        self.context = ssl.create_default_context()
        ca = os.environ.get('ZIMBRA_BACKUP_CA_FILE')
        if ca:
            self.context.load_verify_locations(cafile=ca)
        name, password = credentials()
        auth = ET.Element(f'{{{ADMIN}}}AuthRequest',
                          {'name': name, 'password': password})
        admin_token = soap(self.admin, self.context, auth)
        delegate = ET.Element(f'{{{ADMIN}}}DelegateAuthRequest',
                              {'duration': '86400'})
        ET.SubElement(delegate, f'{{{ADMIN}}}account',
                      {'by': 'name'}).text = account
        self.token = soap(self.admin, self.context, delegate, admin_token)

    def _download_relative(self, relative, output, allow_empty=False):
        path = '/home/' + quote(self.account, safe='@') + relative
        conn, response = request(
            self.rest, self.context, 'GET', path,
            headers={'Cookie': 'ZM_AUTH_TOKEN=' + self.token,
                     'Accept-Encoding': 'identity'})
        try:
            # http.client nunca sigue redirects; el token no sale a otro origen.
            return copy_response(response, output, allow_empty=allow_empty)
        finally:
            conn.close()

    def download_messages(self, output, query):
        if not re.fullmatch(r'(?:is:anywhere|after:[0-9]+ is:anywhere)', query):
            raise ExportError('entrada: query de mensajes invalido')
        relative = '/?' + urlencode(
            [('fmt', 'tgz'), ('types', 'message'), ('meta', '1'),
             ('query', query)], quote_via=quote)
        return self._download_relative(relative, output, allow_empty=True)

    def download_folder(self, folder, fmt, output, allow_empty=False):
        if fmt not in ('tgz', 'ics'):
            raise ExportError('entrada: formato de componente invalido')
        params = [('fmt', fmt)]
        if fmt == 'tgz':
            params.append(('meta', '1'))
        relative = encoded_folder(folder) + '?' + urlencode(params)
        return self._download_relative(relative, output,
                                       allow_empty=allow_empty)

    def mailbox_soap(self, operation):
        namespace = operation.tag[1:].split('}', 1)[0] \
            if operation.tag.startswith('{') else ''
        name = operation.tag.rsplit('}', 1)[-1]
        allowed = {
            (MAIL, 'GetFolderRequest'), (MAIL, 'SearchRequest'),
            (MAIL, 'GetFilterRulesRequest'),
            (MAIL, 'GetOutgoingFilterRulesRequest'),
            (MAIL, 'GetTagRequest'),
            (ACCOUNT, 'GetSignaturesRequest'),
            (ACCOUNT, 'GetIdentitiesRequest'),
        }
        if (namespace, name) not in allowed:
            raise ExportError('soap: operacion no permitida')
        root = soap_document(self.rest, self.context, operation, self.token,
                             path='/service/soap')
        body = root.find(f'.//{{{SOAP}}}Body')
        if body is None or len(body) != 1:
            raise ExportError('soap: respuesta sin cuerpo unico')
        response = body[0]
        expected = name[:-7] + 'Response'
        if response.tag.rsplit('}', 1)[-1] != expected:
            raise ExportError('soap: tipo de respuesta inesperado')
        return response


def export(account, relative, output):
    if not valid_account(account):
        raise ExportError('entrada: cuenta invalida')
    if not valid_cli_relative(relative):
        raise ExportError('entrada: filtro REST invalido')
    session = Exporter(account)
    session._download_relative(relative, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Validar configuracion local sin conectar')
    parser.add_argument('account', nargs='?')
    parser.add_argument('relative_url', nargs='?')
    args = parser.parse_args()
    try:
        if args.check:
            origin(os.environ.get('ZIMBRA_BACKUP_ADMIN_URL', ''))
            origin(os.environ.get('ZIMBRA_BACKUP_REST_URL', ''))
            ctx = ssl.create_default_context()
            if os.environ.get('ZIMBRA_BACKUP_CA_FILE'):
                ctx.load_verify_locations(cafile=os.environ['ZIMBRA_BACKUP_CA_FILE'])
            credentials()
            return 0
        if not args.account or not args.relative_url:
            raise ExportError('entrada: faltan cuenta y filtro')
        export(args.account, args.relative_url, sys.stdout.buffer)
    except ExportError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ssl.SSLError:
        print('tls: fallo de certificado o negociacion; verificar CA y hostname', file=sys.stderr)
        return 1
    except TimeoutError:
        print('timeout: red sin respuesta durante 60 segundos', file=sys.stderr)
        return 1
    except (OSError, ValueError, ET.ParseError, http.client.HTTPException):
        print('conexion-o-lectura-local: descarga incompleta; revisar endpoints, red y permisos', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
