"""Pipeline por etapas, propiedad por UUID y conciliación de cuentas/listas."""
from __future__ import annotations
from pathlib import Path
import hmac

from componentes import Components, signatures_wanted, identity_pending_fields
from datos_v3 import BASIC, SIGNATURE_LINKS, UUID, one, many
from infraestructura import Error, State, csv_report, write_json, atomic_text, digest
import lectura_v3 as core


def final_state(origin: str, configured: str, credentials: bool) -> str:
    """Nunca promueve un estado bloqueado/cerrado/pendiente a active."""
    if origin == 'lockout':
        return 'locked'  # No trasladar un bloqueo temporal que pueda caducar en destino.
    if origin in {'locked', 'closed', 'pending', 'maintenance'}:
        return origin
    return 'active' if configured == 'source' and credentials else 'locked'


def credential_hold_state(origin: str) -> str:
    """Sin credencial, nunca active y conservar restricciones de entrega del origen."""
    return origin if origin in {'closed', 'pending', 'maintenance'} else 'locked'


def expected_partial_state(record: dict, origin: str) -> str:
    """Usa estado de contención verificado del journal; nunca acepta active por metadatos."""
    if (record.get('credential_missing') or record.get('identity_pending')) and record.get('final_state'):
        expected = credential_hold_state(origin)
        if record['final_state'] != expected:
            raise Error('ESTADO_PENDIENTE_INCOHERENTE', True)
        return expected
    return 'locked'


def audit_cos(target: dict) -> list:
    """Recomendaciones, no cambios de política ni afirmaciones sobre contraseñas importadas."""
    policy = target['policy']
    findings = []
    minimum = policy.get('zimbraPasswordMinLength', '0')
    if not minimum.isdecimal():
        findings.append('POLITICA_NUMERICA_NO_CONFIRMADA')
    elif int(minimum) < 12:
        findings.append('LONGITUD_MINIMA_MENOR_12_REVISAR_POLITICA')
    if any(policy.get(field) for field in ('zimbraPasswordAllowedChars', 'zimbraPasswordAllowedPunctuationChars')):
        findings.append('REGLAS_PERSONALIZADAS_REQUIEREN_REVISION_GENERADOR')
    if target.get('audit', {}).get('zimbraPasswordLockoutEnabled', '').upper() != 'TRUE':
        findings.append('BLOQUEO_INTENTOS_NO_CONFIRMADO')
    if target.get('cos', '').lower().startswith('default'):
        findings.append('COS_POSIBLEMENTE_COMPARTIDA_NO_MODIFICAR')
    findings.append('HASH_IMPORTADO_NO_DEMUESTRA_FORTALEZA_DE_CONTRASENA')
    return findings


class Runner:
    """No modifica objetos ajenos; cada escritura de estado se liga a una corrida privada."""
    def __init__(self, source, backend, job, target, state: State, event=None, fast_resume=False):
        self.fast_resume = fast_resume
        self.fast_completed = set()
        self.traversal_finished = False
        self.systemic_failure = False
        self.source = source
        self.backend = backend
        self.job = job
        self.target = target
        self.state = state
        self.event = event or (lambda *args, **kwargs: None)
        domains = {source.accounts[key].rsplit('@', 1)[1] for key in job['selected_ids']}
        self.components = Components(backend, state, self.event, domains)
        self.coverage = []
        self.conflicts = []
        self.account_rows = []
        self.list_rows = []
        self.selected = job['selected_ids']
        self.stages = ['basic'] + (['hash'] if job['restore_password_hashes'] else [])
        self.stages += [value for value in ('aliases', 'signatures', 'identities', 'filters') if value in job['components']]

    def make_plan(self):
        """Inventario agregado por dominio; sin consultas ga/gc repetidas por cada origen."""
        domains = {self.source.accounts[key].rsplit('@', 1)[1] for key in self.selected}
        existing = self.backend.inventory(domains)
        rows = []
        for key in self.selected:
            try:
                account = self.source.account(key)
                try:
                    signature_count = len(signatures_wanted(account))
                except Error as exc:
                    signature_count = 0
                    account['component_errors']['signatures'] = exc.code
                row = {'id': key, 'kind': 'account', 'action': 'skip' if account['address'] in existing else 'create',
                       'origin_state': account['state']}
                self.coverage.append({'id': key, 'aliases': len(account['aliases']),
                                      'signatures': signature_count, 'identities': len(account['identities']),
                                      'filters': len(account['filters']), 'status': 'captured_with_component_errors' if account['component_errors'] else 'captured'})
                rows.append(row)
                for component in self.stages:
                    if component == 'basic':
                        continue
                    count = {'aliases': len(account['aliases']), 'signatures': signature_count,
                             'identities': len(account['identities']), 'filters': len(account['filters']), 'hash': 1}[component]
                    reason = ''
                    deferred = False
                    if component in account['component_errors']:
                        reason = account['component_errors'][component]
                    if component == 'hash' and not self.source.backup.has_password_hashes:
                        reason = 'RESPALDO_SIN_HASHES'
                    if component == 'hash' and not reason and row['action'] != 'skip':
                        try:
                            self.source.password_hash(key)
                        except Error as exc:
                            reason = exc.code
                            deferred = reason == 'HASH_ORIGEN_AUSENTE'
                    if component == 'identities' and not reason and row['action'] != 'skip':
                        if any(identity_pending_fields(account, attrs, ordinal)
                               for ordinal, (_, attrs) in enumerate(account['identities'], 1)):
                            reason = 'IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION'
                            deferred = True
                    if component == 'aliases' and any(value.rsplit('@', 1)[1] not in domains for value in account['aliases']):
                        reason = 'ALIAS_FUERA_DOMINIO_SELECCIONADO'
                    rows.append({'id': key, 'kind': component, 'count': count,
                                 'action': 'skip' if row['action'] == 'skip' else ('deferred' if deferred else ('blocked' if reason else ('apply' if count else 'none'))),
                                 'reason': reason})
            except (Error, core.RestoreError) as exc:
                row = {'id': key, 'kind': 'account', 'action': 'blocked', 'reason': safe_code(exc)}
                self.coverage.append({'id': key, 'status': 'source_error'})
                rows.append(row)
        if 'lists' in self.job['components']:
            lists = self.source.lists(self.selected, bool(self.job.get('domain')))
            if len(lists) > self.job['max_lists']:
                raise Error('LIMITE_LISTAS_SUPERADO', True)
            for item in lists:
                reason = self.list_block_reason(item)
                current = self.backend.attrs('gdl', item['address'], 'zimbraId', missing_ok=True) if not reason else None
                rows.append({'id': item['id'], 'kind': 'list', 'action': 'blocked' if reason else ('skip' if current is not None else 'create'),
                             'reason': reason or ''})
        return {'schema': 'restore-cuentas-v2-plan-1', 'tool_version': '2.0.10',
                'backup_manifest_sha256': self.source.backup.manifest_hash,
                'selection_sha256': digest(self.selected), 'target': public_target(self.target), 'actions': rows}

    def list_block_reason(self, item):
        """No crea listas con ACL/dinámica desconocida o fuera del dominio autorizado."""
        if item['dynamic']:
            return 'LISTA_DINAMICA_NO_SOPORTADA'
        if item['outside_domain']:
            return 'LISTA_FUERA_DOMINIO_SELECCIONADO'
        if many(item['attrs'], 'zimbraACE'):
            return 'LISTA_CON_DERECHOS_REQUIERE_REVISION'
        addresses = {self.source.accounts[key] for key in self.selected}
        domains = {value.rsplit('@', 1)[1] for value in addresses}
        if any(alias.rsplit('@', 1)[1] not in domains for alias in item['aliases']):
            return 'LISTA_ALIAS_FUERA_DOMINIO'
        if item['members'] & set(self.source.list_index.values()):
            return 'LISTA_ANIDADA_REQUIERE_REVISION'
        if item['members'] - addresses and not self.job['allow_external_list_members']:
            return 'MIEMBRO_FUERA_SELECCION'
        return ''

    def owned_account(self, account, record, with_hash=False):
        """UUID del journal debe coincidir antes de tocar una cuenta creada anteriormente."""
        fields = ('zimbraId', 'zimbraAccountStatus', 'zimbraCOSId', 'userPassword') if with_hash else ()
        actual = self.backend.account(account['address'], *fields, missing_ok=True)
        if not record.get('uuid'):
            if actual is not None:
                if record.get('intent'):
                    raise Error('CREACION_AMBIGUA_REQUIERE_CONCILIACION')
                return None
            return False
        if actual is None or one(actual, 'zimbraId') != record['uuid']:
            raise Error('UUID_PROPIEDAD_CAMBIO', True)
        if one(actual, 'zimbraCOSId') != self.target['cos_id']:
            raise Error('COS_CUENTA_CAMBIO', True)
        return actual

    def basic(self, account, verify_only=False):
        """Lista cerrada de atributos; cuotas solo opt-in y nunca privilegios del origen."""
        desired = dict(account['basic'])
        if self.job['restore_account_quotas']:
            value = one(account['attrs'], 'zimbraMailQuota')
            if value:
                if not value.isdecimal() or len(value) > 19 or int(value) > 2 ** 63 - 1:
                    raise Error('CUOTA_ORIGEN_INVALIDA')
                desired['zimbraMailQuota'] = value
        if not desired:
            return
        actual = self.backend.account(account['address'], *desired.keys())
        differences = {field: value for field, value in desired.items() if one(actual, field) != value}
        if not differences:
            return
        if verify_only:
            raise Error('ATRIBUTO_BASICO_CAMBIO')
        args = [account['address']]
        for field, value in differences.items():
            self.event('atributo_inicio', object_id=account['id'], phase=field)
            args.extend([field, value])
        self.backend.command('ma', *args, write=True)
        current = self.backend.account(account['address'], *desired.keys())
        if any(one(current, field) != value for field, value in desired.items()):
            raise Error('ATRIBUTO_BASICO_NO_VERIFICADO')

    def run_account(self, object_id, verify_only=False):
        """Reanuda etapas de objeto propio; nunca adopta cuenta ajena para completar una parcial."""
        key = 'account:' + object_id
        record = self.state.get(key)
        stage = 'source'
        try:
            account = self.source.account(object_id)
            stage = 'ownership'
            if self.fast_resume and not verify_only:
                done = set(record['done'])
                coherent = (record.get('uuid') and UUID.fullmatch(record['uuid'])
                            and record.get('origin_state') == account['state']
                            and set(self.stages) <= done
                            and not record.get('credential_missing') and not record.get('identity_pending'))
                if record.get('status') == 'skipped' and not record.get('uuid') and not record.get('intent'):
                    self.event('cuenta_omitida_journal', object_id=object_id, phase='skipped')
                    return record
                if coherent and record.get('status') == 'complete' and 'final' in done:
                    self.fast_completed.add(object_id)
                    self.event('cuenta_omitida_journal', object_id=object_id, phase='complete')
                    return record
                if coherent and record.get('status') == 'ready' and 'final' not in done:
                    self.event('cuenta_lista_para_finalizar', object_id=object_id)
                    return record
            actual = self.owned_account(account, record)
            if actual is None:
                record.update(status='skipped', code='EXISTENTE_AJENA_SIN_CAMBIOS')
                if not verify_only:
                    self.state.save(key, record)
                return record
            if actual is False:
                if verify_only:
                    raise Error('CUENTA_NO_CREADA')
                stage = 'create'
                record['origin_state'] = account['state']
                record['intent'] = True
                record['status'] = 'creating'
                self.state.save(key, record)
                def claim(object_uuid):
                    """Vincula ID devuelto por ca antes de continuar; no adopta IDs de ga ajenos."""
                    record.update(uuid=object_uuid, status='created_unverified')
                    self.state.save(key, record)
                record['uuid'] = self.backend.create(account['address'], self.target, created=claim)
                record['status'] = 'created_locked'
                self.state.save(key, record)
                actual = self.backend.account(account['address'])
            # Si se reanuda una unidad incompleta activa, no seguimos mutando en ese estado.
            if not verify_only and 'final' not in record['done'] and one(actual, 'zimbraAccountStatus') != expected_partial_state(record, account['state']):
                raise Error('PARCIAL_NO_ESTA_BLOQUEADA')
            credentials_missing = False
            for stage in self.stages:
                self.event('contexto_operativo', object_id=object_id, kind='account', phase='cuentas_' + stage)
                self.event('etapa_inicio', object_id=object_id, phase=stage)
                completed = stage in record['done']
                check = verify_only or completed
                if completed and self.fast_resume and not verify_only:
                    self.event('etapa_omitida_journal', object_id=object_id, phase=stage)
                    continue
                if stage == 'basic':
                    self.basic(account, check)
                elif stage == 'hash':
                    try:
                        value = self.source.password_hash(object_id)
                    except Error as exc:
                        if exc.code != 'HASH_ORIGEN_AUSENTE':
                            raise
                        if completed:
                            raise Error('HASH_ETAPA_COMPLETA_SIN_ORIGEN', True) from None
                        if one(actual, 'zimbraAccountStatus') != expected_partial_state(record, account['state']):
                            raise Error('CREDENCIAL_PENDIENTE_NO_BLOQUEADA', True) from None
                        credentials_missing = True
                        record['credential_missing'] = True
                        self.conflicts.append({'id': object_id, 'kind': 'account', 'code': exc.code})
                        self.event('credencial_pendiente', object_id=object_id, phase='hash', reason_code=exc.code)
                        continue  # No aplicar secreto ni marcar hash completo; continuar componentes.
                    record.pop('credential_missing', None)
                    if not self.backend.check_hash(account['address'], value):
                        if check:
                            raise Error('HASH_NO_COINCIDE')
                        self.backend.apply_hash(account['address'], value)
                else:
                    pending = getattr(self.components, stage)(account, record, key, verify_only=check)
                    if stage == 'identities':
                        if pending:
                            record['identity_pending'] = pending
                            self.conflicts.append({'id': object_id, 'kind': 'account',
                                                   'code': 'IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION'})
                            self.event('identidad_pendiente', object_id=object_id, count=len(pending))
                            continue  # Conservar etapa pendiente, sin consumir umbral de errores.
                        record.pop('identity_pending', None)
                if not check:
                    record['done'].append(stage)
                    record['status'] = 'basic_verified' if stage == 'basic' else 'components_pending'
                    self.state.save(key, record)
            # El estado final solo se cambia después de la pasada de listas y verificación global.
            if credentials_missing:
                record.update(status='credential_pending', code='HASH_ORIGEN_AUSENTE', stage='hash')
            elif record.get('identity_pending'):
                record.update(status='identity_pending', code='IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION', stage='identities')
            else:
                record['status'] = 'ready'
                record.pop('code', None)
            if not verify_only:
                self.state.save(key, record)
            return record
        except (Error, core.RestoreError) as exc:
            record.update(status='failed', stage=stage, code=safe_code(exc))
            self.conflicts.append({'id': object_id, 'kind': 'account', 'code': safe_code(exc)})
            self.event('objeto_error', object_id=object_id, phase=stage, reason_code=safe_code(exc))
            if not verify_only:
                self.state.save(key, record)
            if isinstance(exc, Error) and exc.systemic:
                raise
            return record

    def run_lists(self, verify_only=False):
        """Dos pasadas: contenedores y después miembros; objetos ajenos quedan sin modificar."""
        if 'lists' not in self.job['components']:
            return True
        items = self.source.lists(self.selected, bool(self.job.get('domain')))
        selected_addresses = {self.source.accounts[key] for key in self.selected}
        allowed_lists = {row['address'] for row in items if not self.list_block_reason(row)}
        overall = True
        self.event('fase_inicio', phase='listas_contenedores')
        for number, item in enumerate(items, 1):
            self.event('contexto_operativo', phase='listas_contenedores', kind='list', object_id=item['id'], current=number, total=len(items))
            self.event('progreso_objeto', status='inicio')
            key = 'list:' + item['id']
            record = self.state.get(key)
            record['expected_members'] = len(item['members'])
            record['expected_aliases'] = len(set(item['aliases']) - {item['address']})
            reason = self.list_block_reason(item)
            try:
                if reason:
                    raise Error(reason)
                current = self.backend.attrs('gdl', item['address'], 'zimbraId', 'zimbraMailForwardingAddress', 'zimbraMailAlias', missing_ok=True)
                if not record.get('uuid'):
                    if current is not None:
                        record.update(status='skipped', code='LISTA_EXISTENTE_NO_MODIFICADA')
                        record['verified_existing'] = item['members'] <= many(current, 'zimbraMailForwardingAddress') and (set(item['aliases']) - {item['address']}) <= many(current, 'zimbraMailAlias')
                        record['actual_members'] = len(many(current, 'zimbraMailForwardingAddress'))
                    elif verify_only:
                        raise Error('LISTA_NO_CREADA')
                    elif record.get('intent'):
                        raise Error('LISTA_CREACION_AMBIGUA')
                    else:
                        record.update(intent=True, status='creating')
                        self.state.save(key, record)
                        args = [item['address']]
                        for field in ('displayName', 'description', 'zimbraMailStatus'):
                            value = one(item['attrs'], field)
                            if value:
                                args.extend([field, value])
                        created_uuid = self.backend.command('cdl', *args, write=True)
                        from zimbra_destino import uuid_from_output
                        record['uuid'] = uuid_from_output(created_uuid)
                        current = self.backend.attrs('gdl', item['address'], 'zimbraId')
                        if one(current, 'zimbraId') != record['uuid']:
                            raise Error('LISTA_CREACION_NO_VERIFICADA')
                        record['status'] = 'created'
                elif current is None or one(current, 'zimbraId') != record['uuid']:
                    raise Error('LISTA_UUID_CAMBIO', True)
                elif not verify_only:
                    record['status'] = 'created'
                if not verify_only:
                    self.state.save(key, record)
            except (Error, core.RestoreError) as exc:
                record.update(status='failed', code=safe_code(exc))
                self.conflicts.append({'id': item['id'], 'kind': 'list', 'code': safe_code(exc)})
                self.event('objeto_error', object_id=item['id'], phase='list_create', reason_code=safe_code(exc))
                if not verify_only:
                    self.state.save(key, record)
                overall = False
                if isinstance(exc, Error) and exc.systemic:
                    raise
        self.event('fase_fin', phase='listas_contenedores')
        self.event('fase_inicio', phase='listas_miembros')
        for number, item in enumerate(items, 1):
            self.event('contexto_operativo', phase='listas_miembros', kind='list', object_id=item['id'], current=number, total=len(items))
            self.event('progreso_objeto', status='inicio')
            key = 'list:' + item['id']
            record = self.state.get(key)
            if record.get('status') in {'failed', 'skipped', 'creating'} or not record.get('uuid'):
                if record.get('status') == 'failed' or (record.get('status') == 'skipped' and not record.get('verified_existing')):
                    overall = False  # No confundir lista existente con membresías recuperadas.
                continue
            try:
                attrs = self.backend.attrs('gdl', item['address'], 'zimbraId', 'zimbraMailForwardingAddress', 'zimbraMailAlias')
                if one(attrs, 'zimbraId') != record['uuid']:
                    raise Error('LISTA_UUID_CAMBIO', True)
                aliases = many(attrs, 'zimbraMailAlias')
                for alias in item['aliases']:
                    if alias.rsplit('@', 1)[1] not in {self.source.accounts[oid].rsplit('@', 1)[1] for oid in self.selected}:
                        raise Error('LISTA_ALIAS_FUERA_DOMINIO')
                    if alias == item['address'] or alias in aliases:
                        continue
                    if verify_only:
                        raise Error('LISTA_ALIAS_NO_VERIFICADO')
                    if self.backend.account(alias, missing_ok=True) is not None or self.backend.attrs('gdl', alias, 'zimbraId', missing_ok=True) is not None:
                        raise Error('LISTA_ALIAS_EN_CONFLICTO')
                    self.backend.command('adla', item['address'], alias, write=True)
                members = many(attrs, 'zimbraMailForwardingAddress')
                for member in sorted(item['members']):
                    # V2 inicial deja anidadas para revisión, evitando introducir ciclos de correo.
                    if member in allowed_lists:
                        raise Error('LISTA_ANIDADA_REQUIERE_REVISION')
                    if member not in selected_addresses and not self.job['allow_external_list_members']:
                        raise Error('MIEMBRO_FUERA_SELECCION')
                    if member in members:
                        continue
                    if verify_only:
                        raise Error('MEMBRESIA_NO_VERIFICADA')
                    self.backend.command('adlm', item['address'], member, write=True)
                actual = self.backend.attrs('gdl', item['address'], 'zimbraId', 'zimbraMailForwardingAddress', 'zimbraMailAlias')
                if not item['members'] <= many(actual, 'zimbraMailForwardingAddress') or not set(item['aliases']) - {item['address']} <= many(actual, 'zimbraMailAlias'):
                    raise Error('LISTA_NO_VERIFICADA')
                record['status'] = 'complete'
                record['actual_members'] = len(many(actual, 'zimbraMailForwardingAddress'))
                record.pop('code', None)
                if not verify_only:
                    self.state.save(key, record)
            except (Error, core.RestoreError) as exc:
                record.update(status='failed', code=safe_code(exc))
                self.conflicts.append({'id': item['id'], 'kind': 'list', 'code': safe_code(exc)})
                self.event('objeto_error', object_id=item['id'], phase='list_members', reason_code=safe_code(exc))
                overall = False
                if not verify_only:
                    self.state.save(key, record)
                if isinstance(exc, Error) and exc.systemic:
                    raise
        self.event('fase_fin', phase='listas_miembros', status='ok' if overall else 'pending')
        return overall

    def execute(self, verify_only=False):
        """Procesa sin stdin; continúa fallos particulares hasta umbral y conserva estado persistido."""
        self.fast_completed.clear()
        self.traversal_finished = False
        self.systemic_failure = False
        if self.fast_resume and not verify_only:
            print("Resume eficiente: omitir completas; ejecutar etapas pendientes y comprobar antes de finalizar.", flush=True)
        errors = 0
        self.event('fase_inicio', phase='cuentas')
        for number, key in enumerate(self.selected, 1):
            self.event('contexto_operativo', phase='cuentas', kind='account', object_id=key, current=number, total=len(self.selected))
            self.event('cuenta_inicio', object_id=key, current=number, total=len(self.selected))
            print('Cuenta {}/{} | ID {}'.format(number, len(self.selected), key), flush=True)
            record = self.run_account(key, verify_only)
            self.event('cuenta_fin', object_id=key, status=record.get('status', 'pending'))
            if record.get('status') == 'failed':
                errors += 1
                if errors >= self.job['stop_after_errors']:
                    break
        self.event('fase_fin', phase='cuentas', status='failed' if errors else 'processed')
        if errors >= self.job['stop_after_errors']:
            return 2
        lists_ok = self.run_lists(verify_only)
        # No habilitar ninguna cuenta si la pasada de listas está pendiente.
        if not lists_ok:
            return 2
        self.event('fase_inicio', phase='finalizar_cuentas')
        for number, key in enumerate(self.selected, 1):
            self.event('contexto_operativo', phase='finalizar_cuentas', kind='account', object_id=key, current=number, total=len(self.selected))
            record = self.state.get('account:' + key)
            self.event('progreso_objeto', status=record.get('status', 'pending'))
            if record.get('status') == 'skipped' or (not verify_only and key in self.fast_completed):
                self.event('progreso_objeto', status='omitida_sin_cambios')
                continue
            if record.get('status') in {'credential_pending', 'identity_pending'}:
                errors += 1  # Resultado global incompleto; no consumir umbral de fallos durante captura.
                try:
                    account = self.source.account(key)
                    actual = self.owned_account(account, record)
                    current_state = one(actual, 'zimbraAccountStatus')
                    if current_state != expected_partial_state(record, account['state']):
                        raise Error('CREDENCIAL_PENDIENTE_NO_BLOQUEADA', True)
                    hold_state = credential_hold_state(account['state'])
                    if current_state != hold_state:
                        if verify_only:
                            raise Error('ESTADO_CONTENCION_NO_VERIFICADO')
                        self.backend.set_attr(account['address'], 'zimbraAccountStatus', hold_state)
                    if not verify_only:
                        record['final_state'] = hold_state
                        self.state.save('account:' + key, record)
                    self.event('progreso_objeto', status=record.get('status', 'pending'))
                except (Error, core.RestoreError) as exc:
                    self.conflicts.append({'id': key, 'kind': 'account', 'code': safe_code(exc)})
                    if not verify_only:
                        record.update(status='failed', stage='final', code=safe_code(exc))
                        self.state.save('account:' + key, record)
                    if isinstance(exc, Error) and exc.systemic:
                        raise
                continue
            if record.get('status') not in {'ready', 'complete'}:
                errors += 1
                continue
            account = self.source.account(key)
            desired = final_state(account['state'], self.job['final_state'], 'hash' in record['done'])
            try:
                actual = self.owned_account(account, record, with_hash=desired == 'active')
                if 'final' not in record['done'] and not verify_only:
                    if one(actual, 'zimbraAccountStatus') != expected_partial_state(record, account['state']):
                        raise Error('PARCIAL_NO_ESTA_BLOQUEADA', True)
                if desired == 'active':
                    expected_hash = self.source.password_hash(key)
                    if not hmac.compare_digest(one(actual, 'userPassword').encode('utf-8'), expected_hash.encode('utf-8')):
                        raise Error('HASH_NO_COINCIDE')
                if one(actual, 'zimbraAccountStatus') != desired:
                    if verify_only or 'final' in record['done']:
                        raise Error('ESTADO_FINAL_CAMBIO')
                    self.backend.set_attr(account['address'], 'zimbraAccountStatus', desired)
                if not verify_only:
                    if 'final' not in record['done']:
                        record['done'].append('final')
                    record.update(status='complete', final_state=desired)
                    self.state.save('account:' + key, record)
                self.event('progreso_objeto', status='verificada' if verify_only else 'complete')
            except (Error, core.RestoreError) as exc:
                errors += 1
                self.conflicts.append({'id': key, 'kind': 'account', 'code': safe_code(exc)})
                self.event('objeto_error', object_id=key, phase='final', reason_code=safe_code(exc))
                if isinstance(exc, Error) and exc.systemic:
                    self.systemic_failure = True
                if not verify_only:
                    record.update(status='failed', stage='final', code=safe_code(exc))
                    self.state.save('account:' + key, record)
        self.traversal_finished = not self.systemic_failure
        self.event('fase_fin', phase='finalizar_cuentas', status='pending' if errors else 'ok')
        return 2 if errors else 0


def safe_code(exc) -> str:
    """No convierte excepciones con mensajes arbitrarios en informes de producción."""
    if isinstance(exc, Error):
        return exc.code
    if isinstance(exc, core.ZimbraCommandError):
        return exc.code
    return 'ERROR_FUENTE_O_VALIDACION'


def public_target(target):
    """Metadatos de destino aptos para manifiesto privado, sin políticas en regex ni contenido."""
    return {key: target[key] for key in ('host', 'mailhost', 'version', 'kernel', 'architecture', 'ubuntu', 'cos_id', 'cos')}


def reports(directory: Path, manifest: dict, state: State, coverage=None, conflicts=None, audit=None, source=None):
    """Regenera artefactos desde estado privado; ninguna tabla contiene credenciales o contenido."""
    accounts, stages, lists, problems = [], [], [], []
    for key in manifest['selected_ids']:
        record = state.get('account:' + key)
        row = {'id': key, 'status': record['status'], 'origin_state': record.get('origin_state', ''),
               'final_state': record.get('final_state', ''), 'cos': manifest.get('target', {}).get('cos', ''),
               'uuid': record.get('uuid', ''), 'code': record.get('code', '')}
        accounts.append(row)
        for stage in manifest.get('stages', []):
            stages.append({'id': key, 'stage': stage, 'status': 'recorded_complete' if stage in record['done'] else 'pending'})
        if row['code']:
            problems.append({'id': key, 'kind': 'account', 'code': row['code']})
    for key, record in state.objects.items():
        if key.startswith('list:'):
            lists.append({'id': key[5:], 'status': record.get('status'), 'uuid': record.get('uuid', ''), 'code': record.get('code', ''),
                          'expected_members': record.get('expected_members', ''), 'actual_members': record.get('actual_members', ''),
                          'expected_aliases': record.get('expected_aliases', '')})
            if record.get('code'):
                problems.append({'id': key[5:], 'kind': 'list', 'code': record['code']})
    csv_report(directory / 'cuentas.csv', ['id', 'status', 'origin_state', 'final_state', 'cos', 'uuid', 'code'], accounts)
    credential_rows = [{'id': row['id'], 'status': row['status'], 'reason': 'HASH_ORIGEN_AUSENTE',
                        'action': 'REVISAR_AUTENTICACION_O_CREDENCIAL_POR_PROCESO_SEPARADO'}
                       for row in accounts if state.get('account:' + row['id']).get('credential_missing')]
    csv_report(directory / 'credenciales-pendientes.csv', ['id', 'status', 'reason', 'action'], credential_rows)
    identity_rows = [{'id': row['id'], **pending, 'action': 'REVISAR_AUTORIZACION_SIN_CONCEDER_DERECHOS'}
                     for row in accounts
                     for pending in state.get('account:' + row['id']).get('identity_pending', [])]
    csv_report(directory / 'identidades-pendientes.csv', ['id', 'identity', 'field', 'code', 'action'], identity_rows)
    csv_report(directory / 'etapas.csv', ['id', 'stage', 'status'], stages)
    csv_report(directory / 'listas.csv', ['id', 'status', 'uuid', 'expected_members', 'actual_members', 'expected_aliases', 'code'], lists)
    all_conflicts = problems + (conflicts if conflicts is not None else manifest.get('last_conflicts', []))
    unique = {(row['id'], row['kind'], row['code']): row for row in all_conflicts}
    csv_report(directory / 'conflictos.csv', ['id', 'kind', 'code'], unique.values())
    csv_report(directory / 'cobertura.csv', ['id', 'aliases', 'signatures', 'identities', 'filters', 'status'],
               coverage if coverage is not None else manifest.get('coverage', []))
    counts = {label: sum(row['status'] == label for row in accounts) for label in ('complete', 'skipped', 'failed', 'pending', 'ready', 'creating', 'created_unverified', 'credential_pending', 'identity_pending')}
    text = '# Resultado de restauración de cuentas\n\nCorrida: ' + manifest['run_id'] + '\n\n'
    text += 'Modo: ' + manifest.get('mode', '') + '\n\n'
    text += 'Resultado operativo: ' + manifest.get('resultado_operativo', 'sin_clasificar').replace('_', ' ') + '\n\n'
    text += '\n'.join('- {}: {}'.format(label, count) for label, count in counts.items())
    text += '\n\nLas cuentas omitidas no fueron restauradas ni modificadas. Revisar etapas y listas; un código 0 no demuestra autenticación ni entrega de correo.\n'
    text += '\ncredential_pending: falta hash de origen; credencial no recuperada. Active/locked/lockout quedan locked; closed/pending/maintenance conservan su restricción. No se habilita con contraseña temporal. Revisar credenciales-pendientes.csv; la cuenta queda con novedad; el cierre global se indica arriba.\n'
    text += '\nidentity_pending: identidad de envío pendiente de autorización; cuenta contenida con novedad. Revisar identidades-pendientes.csv.\n'
    text += '\nLos estados de etapas reflejan el journal histórico; los cambios detectados por verify aparecen en conflictos.csv y en el resultado de verificación.\n'
    if manifest.get('verification'):
        text += '\nÚltima verificación: {}.\n'.format(manifest['verification'])
    if manifest.get('limitations'):
        text += '\n## Límites declarados\n\n' + '\n'.join('- ' + item for item in manifest['limitations']) + '\n'
    atomic_text(directory / 'resumen.md', text)
    if audit is not None:
        atomic_text(directory / 'seguridad-cos.md', '# Revisión de COS\n\n' + '\n'.join('- ' + item for item in audit) + '\n\nRecomendaciones, sin modificaciones de COS ni prueba de fortaleza de hashes importados.\n')
    from consolidado import consolidated_report
    consolidated_report(directory, manifest, state, source.accounts if source is not None else {})
    write_json(directory / 'run-manifest.json', manifest)
