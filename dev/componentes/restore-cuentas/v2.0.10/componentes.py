"""Alias, firmas, identidades y filtros de cuentas que pertenecen a la corrida."""
from __future__ import annotations

from datos_v3 import (UUID, SIGNATURE_CONTENT, SIGNATURE_LINKS, IDENTITY_FIELDS, NO_SIGNATURE_ID,
                      address, name, one, many, blocks_from_text)
from infraestructura import Error
from zimbra_destino import uuid_from_output


def identity_pending_fields(account, attrs, ordinal):
    """Devuelve referencias sin PII de direcciones válidas no autorizadas; inválidas fallan."""
    permitted = {value.casefold() for value in (account['address'], *account['aliases'])}
    pending = []
    for field in ('zimbraPrefFromAddress', 'zimbraPrefReplyToAddress'):
        value = one(attrs, field)
        if value and address(value).casefold() not in permitted:
            pending.append({'identity': ordinal, 'field': field,
                            'code': 'IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION'})
    return pending


def mapped_signature_id(source_id: str, mapping: dict, error_code: str) -> str:
    """Conserva SIG_ID_NONE solo como preferencia; otras referencias exigen mapa."""
    if source_id == NO_SIGNATURE_ID:
        return NO_SIGNATURE_ID
    if source_id not in mapping:
        raise Error(error_code)
    return mapping[source_id]


def named_objects(output: str, field: str) -> dict:
    """Normaliza objetos nombrados de una respuesta; nombres duplicados son ambiguos."""
    result = {}
    for marker, attrs in blocks_from_text(output):
        label = one(attrs, field, marker or '')
        if not label or label in result:
            raise Error('OBJETOS_NOMBRADOS_AMBIGUOS')
        result[name(label)] = attrs
    return result


def signature_uuid(attrs) -> str:
    """Extrae ID de firma sin reutilizar nunca el UUID origen como destino."""
    value = one(attrs, 'zimbraSignatureId') or one(attrs, 'zimbraId')
    if not UUID.fullmatch(value) or value == NO_SIGNATURE_ID:
        raise Error('FIRMA_DESTINO_ID_NO_VERIFICABLE')
    return value


def signatures_wanted(account: dict) -> list:
    """Contenido texto/HTML y clave origen; firma clásica se convierte solo si no hay nombradas."""
    result = []
    for index, (marker, attrs) in enumerate(account['signatures']):
        label = name(one(attrs, 'zimbraSignatureName', marker or ''))
        values = {field: one(attrs, field) for field in SIGNATURE_CONTENT if any(k == field for k, _ in attrs)}
        if not values:
            raise Error('FIRMA_SIN_CONTENIDO_SOPORTADO')
        explicit_id = one(attrs, 'zimbraSignatureId') or one(attrs, 'zimbraId')
        if explicit_id == NO_SIGNATURE_ID:
            raise Error('FIRMA_ORIGEN_ID_RESERVADO')
        if explicit_id and not UUID.fullmatch(explicit_id):
            raise Error('FIRMA_ORIGEN_ID_INVALIDO')
        source_id = explicit_id or 'index-' + str(index)
        result.append((source_id, label, values))
    if not result:
        values = {field: one(account['attrs'], field) for field in SIGNATURE_CONTENT
                  if any(k == field for k, _ in account['attrs']) and one(account['attrs'], field)}
        if values:
            result.append(('legacy', 'Firma recuperada V3', values))
    if len({label for _, label, _ in result}) != len(result):
        raise Error('FIRMAS_ORIGEN_DUPLICADAS')
    return result


class Components:
    """Verifica cada escritura y registra mapas; ninguna operación actúa sobre cuentas ajenas."""
    def __init__(self, backend, state, event, domains=None):
        self.backend = backend
        self.state = state
        self.event = event
        self.domains = domains

    def aliases(self, account, record, key, verify_only=False):
        """Agrega alias libres, nunca mueve una dirección perteneciente a otro objeto."""
        if not account['aliases']:
            return
        current = self.backend.account(account['address'], 'zimbraId', 'zimbraMailAlias')
        present = many(current, 'zimbraMailAlias')
        for alias in account['aliases']:
            if alias.rsplit('@', 1)[1] not in (self.domains or {account['address'].rsplit('@', 1)[1]}):
                raise Error('ALIAS_FUERA_DOMINIO_SELECCIONADO')
            if alias == account['address'] or alias in present:
                continue
            if verify_only:
                raise Error('ALIAS_NO_VERIFICADO')
            if self.backend.account(alias, missing_ok=True) is not None or self.backend.attrs('gdl', alias, 'zimbraId', missing_ok=True) is not None:
                raise Error('ALIAS_EN_CONFLICTO')
            self.backend.command('aaa', account['address'], alias, write=True)
            actual = self.backend.account(account['address'], 'zimbraId', 'zimbraMailAlias')
            if alias not in many(actual, 'zimbraMailAlias'):
                raise Error('ALIAS_NO_VERIFICADO')

    def signatures(self, account, record, key, verify_only=False):
        """Crea ambas representaciones y traduce preferencias; resume reconoce objetos idénticos."""
        if account.get('component_errors', {}).get('signatures'):
            raise Error(account['component_errors']['signatures'])
        wanted = signatures_wanted(account)
        if not wanted and not any(one(account['attrs'], field) for field in SIGNATURE_LINKS):
            return
        present = named_objects(self.backend.command('gsig', account['address']), 'zimbraSignatureName')
        mapping = record.setdefault('maps', {}).setdefault('signatures', {})
        for source_id, label, values in wanted:
            attrs = present.get(label)
            if attrs is None:
                if verify_only:
                    raise Error('FIRMA_NO_VERIFICADA')
                args = [account['address'], label]
                for field, value in values.items():
                    args.extend([field, value])
                self.backend.command('csig', *args, write=True)
                present = named_objects(self.backend.command('gsig', account['address']), 'zimbraSignatureName')
                attrs = present.get(label)
            if attrs is None or any(one(attrs, field) != value for field, value in values.items()):
                raise Error('FIRMA_EXISTENTE_DIFERENTE')
            destination_id = signature_uuid(attrs)
            if source_id in mapping and mapping[source_id] != destination_id:
                raise Error('FIRMA_ID_CAMBIO')
            mapping[source_id] = destination_id
            if not verify_only:
                self.state.save(key, record)
        links = {}
        for field in SIGNATURE_LINKS:
            source_id = one(account['attrs'], field)
            if source_id:
                links[field] = mapped_signature_id(source_id, mapping, 'REFERENCIA_FIRMA_SIN_MAPEO')
        if wanted and wanted[0][0] == 'legacy' and not links:
            links['zimbraPrefDefaultSignatureId'] = mapping['legacy']
        for field, value in links.items():
            actual = self.backend.account(account['address'], field)
            if one(actual, field) != value:
                if verify_only:
                    raise Error('REFERENCIA_FIRMA_NO_VERIFICADA')
                self.backend.set_attr(account['address'], field, value)

    def identities(self, account, record, key, verify_only=False):
        """Identidades de envío restringidas a dirección principal/alias; referencias de firma traducidas."""
        if account.get('component_errors', {}).get('identities'):
            raise Error(account['component_errors']['identities'])
        if not account['identities']:
            return []
        pending = []
        present = named_objects(self.backend.command('gid', account['address']), 'zimbraPrefIdentityName')
        mapping = record.get('maps', {}).get('signatures', {})
        for ordinal, (marker, attrs) in enumerate(account['identities'], 1):
            label = name(one(attrs, 'zimbraPrefIdentityName', marker or ''))
            values = {field: one(attrs, field) for field in IDENTITY_FIELDS if any(k == field for k, _ in attrs)}
            unauthorized = identity_pending_fields(account, attrs, ordinal)
            if unauthorized:
                pending.extend(unauthorized)
                continue  # No crear/modificar esta identidad ni conceder permisos de envío.
            for field in SIGNATURE_LINKS:
                value = one(attrs, field)
                if value:
                    values[field] = mapped_signature_id(value, mapping, 'IDENTIDAD_FIRMA_SIN_MAPEO')
            current = present.get(label)
            equal = current is not None and all(one(current, field) == value for field, value in values.items())
            if equal:
                continue
            if verify_only:
                raise Error('IDENTIDAD_NO_VERIFICADA')
            if current is not None and label != 'DEFAULT':
                raise Error('IDENTIDAD_EXISTENTE_DIFERENTE')
            if not values:
                continue
            args = [account['address'], label]
            for field, value in values.items():
                args.extend([field, value])
            self.backend.command('mid' if current is not None else 'cid', *args, write=True)
            present = named_objects(self.backend.command('gid', account['address']), 'zimbraPrefIdentityName')
            current = present.get(label)
            if current is None or any(one(current, field) != value for field, value in values.items()):
                raise Error('IDENTIDAD_NO_VERIFICADA')

        return pending

    def filters(self, account, record, key, verify_only=False):
        """Aplica y compara Sieve como un argumento completo, sin ejecutar contenido como shell."""
        for field, value in account['filters'].items():
            actual = self.backend.account(account['address'], field)
            if one(actual, field) == value:
                continue
            if verify_only:
                raise Error('FILTRO_NO_VERIFICADO')
            self.event('atributo_inicio', object_id=account['id'], phase=field)
            self.backend.set_attr(account['address'], field, value)
