#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Restauración básica V3 desatendida con etapas verificadas y propiedad por UUID."""
from __future__ import annotations
import argparse
import json
import logging
import os
from pathlib import Path
import re
import sys

import lectura_v3 as core
from datos_v3 import Source, name, SOURCE_STATES
from infraestructura import (Error, Lock, State, secure_dir, secure_path, space_check,
                             write_json, read_json, digest, atomic_text)
from motor import Runner, reports, audit_cos, public_target, safe_code
from zimbra_destino import Zimbra
from componentes import signatures_wanted

VERSION = '2.0.10'
COMPATIBLE_RUN_VERSIONS = frozenset({'2.0.2', '2.0.3', '2.0.4', '2.0.5', '2.0.6', '2.0.7', '2.0.8', '2.0.9', VERSION})
DEFAULTS = {
    'backup_dir': None, 'domain': None, 'accounts_file': None, 'account_ids': None,
    'cos': None, 'mailhost': None, 'expected_host': None,
    'components': 'accounts,aliases,signatures,identities,lists',
    'restore_password_hashes': False, 'accept_plaintext_password_hash_risk': False,
    'restore_account_quotas': False, 'allow_external_list_members': False,
    'existing_policy': 'skip', 'final_state': 'locked', 'max_accounts': 1000,
    'max_lists': 100, 'stop_after_errors': 3, 'command_timeout': 120,
    'checkpoint_id': None, 'approver': None, 'window_id': None,
    'work_root': '/opt/backup_tools/trabajo/restore/cuentas',
    'log_dir': '/opt/backup_tools/logs/restore',
    'report_dir': '/opt/backup_tools/informes/restore/cuentas',
}
BOOLEAN = {'restore_password_hashes', 'accept_plaintext_password_hash_risk',
           'restore_account_quotas', 'allow_external_list_members'}
INTEGER = {'max_accounts', 'max_lists', 'stop_after_errors', 'command_timeout'}
COMPONENTS = {'accounts', 'aliases', 'signatures', 'identities', 'lists', 'filters'}
LOG = logging.getLogger('restore-v2')
LIMITATIONS = ['LISTAS_DINAMICAS_ANIDADAS_Y_DELEGACIONES_REQUIEREN_REVISION',
               'FIRMAS_Y_FILTROS_EN_EXPORT_HUMANO_PUEDEN_SER_AMBIGUOS',
               'VERIFY_NO_PRUEBA_AUTENTICACION_NI_FLUJO_DE_CORREO',
               'NO_RECUPERA_MENSAJES_NI_FUENTES_DE_DATOS_EXTERNAS']


def parser():
    """Interfaz común a CLI/configuración privada, sin prompts ni --force de cuentas existentes."""
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument('--version', action='version', version=VERSION)
    sub = root.add_subparsers(dest='command', required=True)
    for operation in ('inspect', 'plan', 'restore', 'resume', 'verify', 'report', 'audit-cos'):
        cmd = sub.add_parser(operation)
        cmd.add_argument('--config', help='JSON privado sin credenciales ni hashes.')
        cmd.add_argument('--run-id', help='ID exacto de corrida para resume/verify/report.')
        cmd.add_argument('--backup-dir')
        cmd.add_argument('--domain')
        cmd.add_argument('--accounts-file')
        cmd.add_argument('--account-id', dest='account_ids', action='append', help='ID V3 de ocho dígitos; repetible.')
        cmd.add_argument('--cos')
        cmd.add_argument('--mailhost')
        cmd.add_argument('--expected-host')
        cmd.add_argument('--components')
        for key in sorted(BOOLEAN):
            cmd.add_argument('--' + key.replace('_', '-'), action='store_true', default=None)
        cmd.add_argument('--existing-policy', choices=('skip',))
        cmd.add_argument('--final-state', choices=('locked', 'source'))
        for key in sorted(INTEGER):
            cmd.add_argument('--' + key.replace('_', '-'), type=int)
        for key in ('checkpoint_id', 'approver', 'window_id', 'work_root', 'log_dir', 'report_dir'):
            cmd.add_argument('--' + key.replace('_', '-'))
        cmd.add_argument('--dry-run', action='store_true', help='restore sin cambios, equivalente a plan.')
    return root


def options(args) -> dict:
    """Combina campos conocidos y tipos estrictos; CLI explícita sustituye configuración."""
    job = dict(DEFAULTS)
    if args.config:
        if Path(args.config).stat().st_size > 1024 * 1024:
            raise Error('CONFIG_DEMASIADO_GRANDE', True)
        data = read_json(Path(args.config))
        if not isinstance(data, dict) or data.keys() - DEFAULTS.keys():
            raise Error('CONFIG_CLAVES_NO_ADMITIDAS', True)
        job.update(data)
    for key in DEFAULTS:
        value = getattr(args, key, None)
        if value is not None:
            job[key] = value
    for key in BOOLEAN:
        if type(job[key]) is not bool:
            raise Error('CONFIG_BOOLEANO_INVALIDO', True)
    for key in INTEGER:
        if type(job[key]) is not int or job[key] <= 0:
            raise Error('CONFIG_LIMITE_INVALIDO', True)
    if not 10 <= job['command_timeout'] <= 600 or job['max_accounts'] > 10000 or job['max_lists'] > 10000:
        raise Error('LIMITES_FUERA_RANGO', True)
    if job['existing_policy'] != 'skip' or job['final_state'] not in {'locked', 'source'}:
        raise Error('POLITICA_NO_ADMITIDA', True)
    if job['final_state'] == 'source' and not job['restore_password_hashes']:
        raise Error('ACTIVACION_REQUIERE_HASH_VERIFICADO', True)
    if not isinstance(job['components'], str):
        raise Error('COMPONENTES_INVALIDOS', True)
    components = set(job['components'].split(','))
    if components - COMPONENTS or 'accounts' not in components:
        raise Error('COMPONENTES_INVALIDOS', True)
    if 'identities' in components:
        components.update(('signatures', 'aliases'))
    job['components'] = sorted(components)
    for key in ('work_root', 'log_dir', 'report_dir'):
        if args.command in ('resume', 'verify', 'report') and key != 'work_root' and getattr(args, key, None) is None and not args.config:
            continue  # Estas rutas se recuperan del manifiesto original validado.
        if not isinstance(job[key], str):
            raise Error('CONFIG_RUTA_INVALIDA', True)
        secure_path(Path(job[key]))
    for key in ('backup_dir', 'accounts_file'):
        if job[key] is not None:
            if not isinstance(job[key], str):
                raise Error('CONFIG_RUTA_INVALIDA', True)
            secure_path(Path(job[key]))
    for key in ('cos', 'mailhost', 'expected_host', 'domain', 'checkpoint_id', 'approver', 'window_id'):
        if job[key] is not None:
            if not isinstance(job[key], str):
                raise Error('CONFIG_TEXTO_INVALIDO', True)
            name(job[key])
    if job['account_ids'] is not None and (not isinstance(job['account_ids'], list) or any(not isinstance(v, str) for v in job['account_ids'])):
        raise Error('CONFIG_IDS_INVALIDOS', True)
    return job


def require_apply(job, source):
    """Validaciones de autorización previa, sin afirmar verificar el snapshot externamente."""
    if not all(job.get(key) for key in ('checkpoint_id', 'approver', 'window_id')):
        raise Error('RESTORE_REQUIERE_CHECKPOINT_APROBADOR_VENTANA', True)
    if job['checkpoint_id'] in {'ID_REAL_DEL_CHECKPOINT', 'IDENTIFICADOR_REAL_VERIFICADO'} or job['approver'] == 'APROBADOR_REAL' or job['window_id'] == 'VENTANA_REAL':
        raise Error('SUSTITUIR_MARCADORES_DE_EJEMPLO', True)
    if job['restore_password_hashes']:
        if not source.backup.has_password_hashes:
            raise Error('RESPALDO_SIN_HASHES', True)
        if source.backup.plaintext_password_hashes and not job['accept_plaintext_password_hash_risk']:
            raise Error('HASHES_EN_CLARO_REQUIEREN_OPT_IN', True)


def target_same(previous, current):
    """Identidad crítica estable; cambios de kernel se registran pero no sustituyen build/host/COS."""
    return all(previous.get(key) == current.get(key) for key in ('host', 'mailhost', 'version', 'cos_id', 'cos'))


def load_run(job, run_id):
    """Rutas derivadas únicamente de ID hexadecimal validado, no de datos del usuario como path."""
    if not run_id or not re.fullmatch(r'[a-f0-9]{24}', run_id):
        raise Error('RUN_ID_INVALIDO', True)
    directory = Path(job['work_root']) / 'runs' / run_id
    manifest = read_json(directory / 'run-manifest.json')
    origin_version = manifest.get('version')
    if manifest.get('schema') != 'restore-cuentas-v2-run-1' or not isinstance(origin_version, str) or origin_version not in COMPATIBLE_RUN_VERSIONS or manifest.get('run_id') != run_id:
        raise Error('MANIFIESTO_CORRIDA_NO_COMPATIBLE', True)
    if digest(manifest['job']) != manifest.get('job_sha256'):
        raise Error('CONFIG_CORRIDA_CAMBIO', True)
    manifest['last_engine_version'] = VERSION
    return directory, manifest


def emit_for(log):
    """Adaptador de eventos con campos permitidos; no recibe contenido o mensajes de excepción."""
    def emit(event, **fields):
        log.event(event, **fields)
    from progreso import Progress
    return Progress(emit)


def execute(args, job):
    """Comando único: descubrimiento, plan o aplicación/resume con reportes en finally."""
    core.ensure_root()
    if args.command in ('resume', 'verify', 'report'):
        # No permitir cambiar selección/política en una reanudación por CLI o config.
        if args.config or any(getattr(args, key, None) is not None for key in DEFAULTS if key != 'work_root'):
            raise Error('CORRIDA_NO_ADMITE_RECONFIGURACION', True)
        directory, manifest = load_run(job, args.run_id)
        job = manifest['job']
        state = State(directory)
        report_dir = Path(job['report_dir']) / args.run_id
        if args.command == 'report':
            source = Source(job['backup_dir'])
            reports(report_dir, manifest, state, source=source)
            from consolidado import rows_for, markdown_table
            print(markdown_table(rows_for(manifest, state, source.accounts)), flush=True)
            print('Reportes: ' + str(report_dir))
            return manifest.get('exit_code', 2)
        if manifest.get('mode') != 'restore':
            raise Error('SOLO_REANUDAR_CORRIDA_RESTORE', True)
    else:
        directory = manifest = state = None
    secure_dir(Path(job['work_root']))
    secure_dir(Path(job['report_dir']))
    space_check(Path(job['work_root']))
    log = core.EventLog(Path(job['log_dir']))
    if manifest is not None:
        log.run_id = manifest['run_id']
    event = emit_for(log)
    backend = Zimbra(job['command_timeout'], event, lambda: space_check(Path(job['work_root'])))
    runner = None
    source = None
    exit_code = 1
    print('Log: ' + str(log.path), flush=True)
    try:
        event('ejecucion_inicio', phase=args.command)
        if args.command == 'audit-cos':
            if not job['cos']:
                raise Error('COS_DESTINO_OBLIGATORIA', True)
            with Lock():
                target = backend.preflight(job['cos'], job['mailhost'], validate_policy=False)
            path = Path(job['report_dir']) / ('audit-cos-' + log.run_id + '.md')
            atomic_text(path, '# Auditoría de COS\n\n' + '\n'.join('- ' + row for row in audit_cos(target)) + '\n')
            print('Auditoría: ' + str(path))
            exit_code = 0
            return 0
        if not job['backup_dir']:
            raise Error('BACKUP_DIR_OBLIGATORIO', True)
        event('fase_inicio', phase='validar_respaldo')
        source = Source(job['backup_dir'])
        event.emails = source.accounts
        event('fase_fin', phase='validar_respaldo', count=len(source.accounts))
        if manifest is None:
            if args.command == 'inspect' and not any((job['domain'], job['accounts_file'], job['account_ids'])):
                selected = sorted(source.accounts)
            else:
                selected = source.select(job['domain'], job['accounts_file'], job['account_ids'])
            if len(selected) > job['max_accounts']:
                raise Error('LIMITE_CUENTAS_SUPERADO', True)
            job['selected_ids'] = selected
            if args.command == 'inspect':
                rows = []
                for key in selected:
                    try:
                        item = source.account(key)
                        rows.append({'id': key, 'status': 'component_pending' if item['component_errors'] else item['state'], 'aliases': len(item['aliases']),
                                     'signatures': len(signatures_wanted(item)), 'identities': len(item['identities']), 'filters': len(item['filters'])})
                    except (Error, core.RestoreError) as exc:
                        rows.append({'id': key, 'status': safe_code(exc)})
                from infraestructura import csv_report
                path = Path(job['report_dir']) / ('inspeccion-' + log.run_id + '.csv')
                csv_report(path, ['id', 'status', 'aliases', 'signatures', 'identities', 'filters'], rows)
                print('Inspección: {} cuentas; reporte {}'.format(len(rows), path))
                exit_code = 2 if any(row['status'] not in SOURCE_STATES for row in rows) else 0
                return exit_code
        else:
            if source.backup.manifest_hash != manifest['backup_manifest_sha256'] or core.sha256_file(source.root / 'SHA256SUMS') != manifest['backup_checksums_sha256']:
                raise Error('RESPALDO_CAMBIO_DESDE_CORRIDA', True)
            if sorted(job['selected_ids']) != sorted(manifest['selected_ids']) or any(key not in source.accounts for key in job['selected_ids']):
                raise Error('SELECCION_CORRIDA_CAMBIO', True)
        if not job['cos']:
            raise Error('COS_DESTINO_OBLIGATORIA', True)
        apply = args.command in ('restore', 'resume') and not args.dry_run
        if manifest is not None and apply:
            manifest['resultado_operativo'] = 'incompleta'
        if args.command == 'resume' and args.dry_run:
            raise Error('USAR_VERIFY_PARA_REVISAR_CORRIDA', True)
        if apply:
            require_apply(job, source)
        with Lock():
            event('fase_inicio', phase='preflight')
            target = backend.preflight(job['cos'], job['mailhost'])
            if job['expected_host'] and job['expected_host'] != target['host']:
                raise Error('HOST_DESTINO_NO_ES_EL_APROBADO', True)
            event('fase_fin', phase='preflight')
            if manifest is not None and not target_same(manifest['target'], public_target(target)):
                raise Error('DESTINO_CAMBIO_DESDE_CORRIDA', True)
            if manifest is None:
                run_id = log.run_id
                secure_dir(Path(job['work_root']) / 'runs')
                directory = Path(job['work_root']) / 'runs' / run_id
                directory.mkdir(mode=0o700)  # Exclusivo, nunca reutiliza otra corrida.
                state = State(directory, create=True)
                report_dir = Path(job['report_dir']) / run_id
                runner = Runner(source, backend, job, target, state, event)
                event('fase_inicio', phase='planificar')
                plan = runner.make_plan()
                event('fase_fin', phase='planificar')
                plan_sha = digest(plan)
                write_json(directory / 'plan.json', plan)
                manifest = {'schema': 'restore-cuentas-v2-run-1', 'version': VERSION, 'run_id': run_id,
                            'created_utc': core.utc_now(), 'mode': 'restore' if apply else 'plan',
                            'job': job, 'job_sha256': digest(job), 'selected_ids': job['selected_ids'],
                            'backup_manifest_sha256': source.backup.manifest_hash,
                            'backup_checksums_sha256': core.sha256_file(source.root / 'SHA256SUMS'),
                            'target': public_target(target), 'plan_sha256': plan_sha, 'stages': runner.stages + ['final'],
                            'logs': [str(log.path)], 'limitations': LIMITATIONS, 'coverage': runner.coverage}
                write_json(directory / 'run-manifest.json', manifest)
                print('Corrida: ' + run_id, flush=True)
                print('Plan SHA-256: ' + plan_sha, flush=True)
                print('Acciones: ' + json.dumps({kind: sum(row['action'] == kind for row in plan['actions']) for kind in ('create', 'apply', 'skip', 'none', 'blocked', 'deferred')}), flush=True)
            else:
                runner = Runner(source, backend, job, target, state, event, fast_resume=args.command == 'resume')
                if digest(read_json(directory / 'plan.json')) != manifest['plan_sha256']:
                    raise Error('PLAN_CORRIDA_CAMBIO', True)
                manifest['logs'].append(str(log.path))
            if apply:
                manifest['resultado_operativo'] = 'incompleta'
                manifest.pop('verification', None)
            if not apply and args.command != 'verify':
                exit_code = 2 if any(row['action'] in {'blocked', 'deferred'} for row in plan['actions']) else 0
            else:
                exit_code = runner.execute(verify_only=args.command == 'verify')
                if args.command == 'verify':
                    manifest['verification'] = 'directory_ok' if exit_code == 0 else 'pending_or_drift'
            if apply:
                from consolidado import outcome
                manifest['resultado_operativo'] = outcome(runner.traversal_finished, state, runner.conflicts)
            event('fase_inicio', phase='generar_reportes')
            manifest['exit_code'] = exit_code
            manifest['updated_utc'] = core.utc_now()
            manifest['security_findings'] = audit_cos(target)
            manifest['last_conflicts'] = runner.conflicts
            write_json(directory / 'run-manifest.json', manifest)
            reports(report_dir, manifest, state, runner.coverage or None, runner.conflicts, manifest['security_findings'], source=source)
            event('fase_fin', phase='generar_reportes')
            event('ejecucion_fin', phase=args.command, returncode=exit_code)
            label = manifest.get('resultado_operativo', 'sin_clasificar') if apply else args.command
            print('Ejecución terminada | resultado={} | código={}'.format(label.replace('_', ' '), exit_code), flush=True)
            from consolidado import rows_for, markdown_table
            print(markdown_table(rows_for(manifest, state, source.accounts)), flush=True)
            print('Reportes: ' + str(report_dir), flush=True)
            return exit_code
    except KeyboardInterrupt:
        exit_code = 130
        event('ejecucion_interrumpida', phase=args.command)
        raise
    except (Error, core.RestoreError) as exc:
        event('ejecucion_error', phase=args.command, reason_code=safe_code(exc))
        raise
    finally:
        try:
            if manifest is not None:
                manifest['exit_code'] = exit_code
                write_json(directory / 'run-manifest.json', manifest)
                reports(Path(job['report_dir']) / manifest['run_id'], manifest, state,
                        runner.coverage if runner and runner.coverage else None,
                        audit=manifest.get('security_findings'), source=source)
        finally:
            log.close()


def main(argv=None):
    """CLI sin interacción; todo error público es un código sin valores sensibles."""
    if sys.version_info < (3, 8):
        print('ERROR: se requiere Python 3.8 o posterior.', file=sys.stderr)
        return 1
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    args = parser().parse_args(argv)
    try:
        return execute(args, options(args))
    except KeyboardInterrupt:
        print('Interrumpido; preservar journal y usar verify/resume.', file=sys.stderr)
        return 130
    except (Error, core.RestoreError) as exc:
        print('ERROR: ' + safe_code(exc), file=sys.stderr)
        return 1
    except (OSError, ValueError, UnicodeError):
        print('ERROR: E_S_O_DATOS_INVALIDOS; no publicar contenido del respaldo.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
