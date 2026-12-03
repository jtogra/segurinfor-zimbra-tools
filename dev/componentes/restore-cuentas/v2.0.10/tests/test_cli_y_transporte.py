"""CLI completa, reportes y transporte simulado sin root, red ni Zimbra real."""
import contextlib
import io
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import restaurar_cuentas as cli
import lectura_v3 as core
from infraestructura import Error, read_json, write_json, Lock, digest
from zimbra_destino import Zimbra, PasswordRejected, password_rejection_reason, temporary_password_for_account
from fixtures_v2 import backup, seal, FakeZimbra, HASH512, target, COS
from datos_v3 import NO_SIGNATURE_ID


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        backup(self.source)
        self.server = FakeZimbra()
        self.common = ['--backup-dir', str(self.source), '--domain', 'example.invalid',
                       '--cos', 'migracion-fixture', '--work-root', str(self.root/'work'),
                       '--log-dir', str(self.root/'logs'), '--report-dir', str(self.root/'reports')]

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self, args):
        with mock.patch.object(cli.core, 'ensure_root'), mock.patch.object(cli, 'Zimbra', return_value=self.server), mock.patch.object(cli, 'Lock', return_value=contextlib.nullcontext()):
            with mock.patch('builtins.input', side_effect=AssertionError('No debe pedir entrada')):
                with contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()) as errors:
                    result = cli.main(args)
                self.last_error = errors.getvalue()
                return result

    def run_id(self):
        return next((self.root/'work/runs').iterdir()).name

    def test_restore_resume_verify_report_no_input_or_duplicates(self):
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snapshot-001',
                                      '--approver', 'fixture-operator', '--window-id', 'fixture-window']), 0)
        run_id = self.run_id()
        for command in ('resume', 'verify', 'report'):
            self.assertEqual(self.invoke([command, '--run-id', run_id, '--work-root', str(self.root/'work')]), 0, self.last_error)
        self.assertEqual(sum(op == 'create' for op, _ in self.server.calls), 2)
        reports = self.root/'reports'/run_id
        expected = {'resumen.md', 'cuentas.csv', 'etapas.csv', 'listas.csv', 'conflictos.csv',
                    'cobertura.csv', 'seguridad-cos.md', 'run-manifest.json'}
        self.assertTrue(expected <= {p.name for p in reports.iterdir()})
        manifest = read_json(self.root/'work/runs'/run_id/'run-manifest.json')
        self.assertEqual(manifest['verification'], 'directory_ok')
        self.assertEqual(manifest['resultado_operativo'], 'completa')

    def test_resume_after_attribute_failure_continues_owned_accounts(self):
        self.server.fail = 'ma'
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
                                      '--approver', 'fixture-op', '--window-id', 'fixture-win', '--stop-after-errors', '1']), 2)
        self.assertEqual(read_json(self.root/'work/runs'/self.run_id()/'run-manifest.json')['resultado_operativo'], 'incompleta')
        self.server.fail = None
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 0, self.last_error)
        self.assertEqual(sum(op == 'create' for op, _ in self.server.calls), 2)

    def test_resume_202_ssha512_failure_uses_original_journal_and_plan(self):
        for path in (self.source / 'zimbra/sensitive/password-hashes').glob('*.attrs'):
            path.write_text('userPassword: ' + HASH512 + '\n', encoding='utf-8')
        seal(self.source)
        previous_regex = re.compile(r'^\{(SSHA|SHA|SSHA256|SHA256)\}[A-Za-z0-9+/=._-]{8,2048}$')
        with mock.patch.object(core, 'HASH_RE', previous_regex):
            self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
                '--approver', 'fixture-op', '--window-id', 'fixture-win', '--restore-password-hashes',
                '--accept-plaintext-password-hash-risk', '--final-state', 'source']), 2)
        directory = self.root/'work/runs'/self.run_id()
        # Construye fixture de metadatos 2.0.2; no modifica ninguna corrida operativa.
        plan = read_json(directory/'plan.json')
        plan['tool_version'] = '2.0.2'
        write_json(directory/'plan.json', plan)
        manifest = read_json(directory/'run-manifest.json')
        manifest.update(version='2.0.2', plan_sha256=digest(plan))
        write_json(directory/'run-manifest.json', manifest)
        plan_bytes = (directory/'plan.json').read_bytes()
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 0, self.last_error)
        self.assertEqual(sum(op == 'create' for op, _ in self.server.calls), 2)
        self.assertEqual((directory/'plan.json').read_bytes(), plan_bytes)
        result = read_json(directory/'run-manifest.json')
        self.assertEqual(result['version'], '2.0.2')
        self.assertEqual(result['last_engine_version'], '2.0.10')
        self.assertEqual(self.invoke(['verify', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 0)
        for row in self.server.accounts.values():
            self.assertEqual(row['userPassword'], HASH512)
        for area in ('work', 'reports', 'logs'):
            for path in (self.root/area).rglob('*'):
                if path.is_file():
                    self.assertNotIn(HASH512, path.read_text(encoding='utf-8'))

    def test_resume_other_versions_and_invalid_schema_rejected(self):
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
            '--approver', 'fixture-op', '--window-id', 'fixture-win']), 0)
        path = self.root/'work/runs'/self.run_id()/'run-manifest.json'
        manifest = read_json(path)
        for version in ('1.0.13', '2.0.0', '2.0.1', '9.9.9'):
            write_json(path, {**manifest, 'version': version})
            self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 1)
        write_json(path, {**manifest, 'version': '2.0.2', 'schema': 'unknown'})
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 1)

    def test_compatible_202_job_tamper_still_rejected(self):
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
            '--approver', 'fixture-op', '--window-id', 'fixture-win']), 0)
        path = self.root/'work/runs'/self.run_id()/'run-manifest.json'
        manifest = read_json(path)
        manifest['version'] = '2.0.2'
        manifest['job']['domain'] = 'changed.invalid'
        write_json(path, manifest)
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 1)

    def test_resume_203_attribute_failure_without_recreating_accounts(self):
        self.server.fail = 'ma'
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
            '--approver', 'fixture-op', '--window-id', 'fixture-win']), 2)
        directory = self.root/'work/runs'/self.run_id()
        plan = read_json(directory/'plan.json')
        plan['tool_version'] = '2.0.3'
        write_json(directory/'plan.json', plan)
        manifest = read_json(directory/'run-manifest.json')
        manifest.update(version='2.0.3', plan_sha256=digest(plan))
        write_json(directory/'run-manifest.json', manifest)
        before = (directory/'plan.json').read_bytes()
        self.server.fail = None
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 0)
        self.assertEqual(sum(op == 'create' for op, _ in self.server.calls), 2)
        self.assertEqual((directory/'plan.json').read_bytes(), before)
        result = read_json(directory/'run-manifest.json')
        self.assertEqual(result['version'], '2.0.3')
        self.assertEqual(result['last_engine_version'], '2.0.10')

    def test_resume_204_none_signature_failure_preserves_uuid_and_plan(self):
        path = self.source/'zimbra/accounts/00000001/account.attrs'
        path.write_text(path.read_text(encoding='utf-8')+'zimbraPrefForwardReplySignatureId: '+NO_SIGNATURE_ID+'\n', encoding='utf-8')
        seal(self.source)
        def old_mapping(source_id, mapping, code):
            if source_id not in mapping:
                raise Error(code)
            return mapping[source_id]
        with mock.patch('componentes.mapped_signature_id', side_effect=old_mapping):
            self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
                '--approver', 'fixture-op', '--window-id', 'fixture-win']), 2)
        object_uuid = self.server.accounts['uno@example.invalid']['zimbraId']
        signature_count = len(self.server.accounts['uno@example.invalid']['signatures'])
        directory = self.root/'work/runs'/self.run_id()
        plan = read_json(directory/'plan.json'); plan['tool_version'] = '2.0.4'
        write_json(directory/'plan.json', plan)
        manifest = read_json(directory/'run-manifest.json')
        manifest.update(version='2.0.4', plan_sha256=digest(plan))
        write_json(directory/'run-manifest.json', manifest)
        original_plan = (directory/'plan.json').read_bytes()
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 0, self.last_error)
        self.assertEqual(self.server.accounts['uno@example.invalid']['zimbraId'], object_uuid)
        self.assertEqual(len(self.server.accounts['uno@example.invalid']['signatures']), signature_count)
        self.assertEqual((directory/'plan.json').read_bytes(), original_plan)
        self.assertEqual(self.invoke(['verify', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 0)

    def test_resume_205_missing_hash_continues_and_reports_pending(self):
        path = self.source/'zimbra/sensitive/password-hashes/00000001.attrs'
        path.write_text('# name uno@example.invalid\n', encoding='utf-8')
        path = self.source/'zimbra/accounts/00000002/account.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('zimbraAccountStatus: locked', 'zimbraAccountStatus: active'), encoding='utf-8')
        seal(self.source)
        original = cli.Source.password_hash
        def old_reader(source, object_id):
            try:
                return original(source, object_id)
            except Error as exc:
                if exc.code == 'HASH_ORIGEN_AUSENTE':
                    raise Error('HASH_NO_SOPORTADO') from None
                raise
        with mock.patch.object(cli.Source, 'password_hash', new=old_reader):
            self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
                '--approver', 'fixture-op', '--window-id', 'fixture-win', '--restore-password-hashes',
                '--accept-plaintext-password-hash-risk', '--final-state', 'source', '--stop-after-errors', '1']), 2)
        directory = self.root/'work/runs'/self.run_id()
        plan = read_json(directory/'plan.json');plan['tool_version'] = '2.0.5'
        write_json(directory/'plan.json', plan)
        manifest = read_json(directory/'run-manifest.json')
        manifest.update(version='2.0.5', plan_sha256=digest(plan))
        write_json(directory/'run-manifest.json', manifest)
        before = (directory/'plan.json').read_bytes()
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 2, self.last_error)
        self.assertEqual(sum(op == 'create' for op, _ in self.server.calls), 2)
        self.assertEqual(self.server.accounts['uno@example.invalid']['zimbraAccountStatus'], 'locked')
        self.assertEqual(self.server.accounts['dos@example.invalid']['zimbraAccountStatus'], 'active')
        self.assertEqual((directory/'plan.json').read_bytes(), before)
        report = (self.root/'reports'/self.run_id()/'credenciales-pendientes.csv').read_text(encoding='utf-8')
        self.assertIn('HASH_ORIGEN_AUSENTE', report)
        self.assertEqual(read_json(directory/'run-manifest.json')['resultado_operativo'], 'completa_con_novedades')
        consolidated = (self.root/'reports'/self.run_id()/'consolidado-cuentas.csv').read_text(encoding='utf-8')
        self.assertIn('uno@example.invalid', consolidated)
        self.assertIn('ausente_en_respaldo', consolidated)


    def test_resume_206_identity_failure_preserves_original_plan_and_uuid(self):
        path = self.source/'zimbra/accounts/00000001/identities.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('uno@example.invalid', 'tercero@example.invalid'), encoding='utf-8')
        seal(self.source)
        from componentes import Components
        original = Components.identities
        def old_identities(component, account, record, key, verify_only=False):
            if account['id'] == '00000001':
                raise Error('IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION')
            return original(component, account, record, key, verify_only)
        with mock.patch.object(Components, 'identities', new=old_identities):
            self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
                '--approver', 'fixture-op', '--window-id', 'fixture-win', '--stop-after-errors', '1']), 2)
        directory = self.root/'work/runs'/self.run_id()
        plan = read_json(directory/'plan.json');plan['tool_version'] = '2.0.6'
        write_json(directory/'plan.json', plan)
        manifest = read_json(directory/'run-manifest.json')
        manifest.update(version='2.0.6', plan_sha256=digest(plan))
        write_json(directory/'run-manifest.json', manifest)
        before = (directory/'plan.json').read_bytes()
        object_uuid = self.server.accounts['uno@example.invalid']['zimbraId']
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 2, self.last_error)
        self.assertEqual(self.server.accounts['uno@example.invalid']['zimbraId'], object_uuid)
        self.assertEqual(sum(op == 'create' for op, _ in self.server.calls), 2)
        self.assertEqual((directory/'plan.json').read_bytes(), before)
        report = (self.root/'reports'/self.run_id()/'identidades-pendientes.csv').read_text(encoding='utf-8')
        self.assertIn('IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION', report)
        self.assertEqual(read_json(directory/'run-manifest.json')['version'], '2.0.6')


    def test_resume_207_preserves_fast_skip_and_plan(self):
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
            '--approver', 'fixture-op', '--window-id', 'fixture-win']), 0)
        directory = self.root/'work/runs'/self.run_id()
        manifest = read_json(directory/'run-manifest.json')
        manifest['version'] = '2.0.7'
        write_json(directory/'run-manifest.json', manifest)
        before = (directory/'plan.json').read_bytes()
        with mock.patch.object(self.server, 'account', wraps=self.server.account) as reads:
            self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 0)
        self.assertEqual(reads.call_count, 0)
        self.assertEqual((directory/'plan.json').read_bytes(), before)

    def test_plan_and_dry_run_never_apply(self):
        self.assertEqual(self.invoke(['restore', *self.common, '--dry-run']), 0)
        self.assertFalse(any(op == 'create' for op, _ in self.server.calls))
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 1)

    def test_apply_requires_preconfigured_authorization(self):
        self.assertEqual(self.invoke(['restore', *self.common]), 1)
        self.assertEqual(self.server.accounts, {})
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'ID_REAL_DEL_CHECKPOINT',
                                      '--approver', 'APROBADOR_REAL', '--window-id', 'VENTANA_REAL']), 1)

    def test_resume_rejects_plan_tamper_and_configuration_change(self):
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
                                      '--approver', 'fixture-op', '--window-id', 'fixture-win']), 0)
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work'), '--domain', 'example.invalid']), 1)
        path = self.root/'work/runs'/self.run_id()/'plan.json'
        value = read_json(path)
        value['selection_sha256'] = 'changed'
        write_json(path, value)
        self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 1)

    def test_hash_opt_in_and_plaintext_acceptance(self):
        args = ['restore', *self.common, '--checkpoint-id', 'fixture-snap', '--approver', 'fixture-op',
                '--window-id', 'fixture-win', '--restore-password-hashes']
        self.assertEqual(self.invoke(args), 1)
        self.assertEqual(self.server.accounts, {})
        self.assertEqual(self.invoke([*args, '--accept-plaintext-password-hash-risk']), 0)

    def test_config_unknown_keys_rejected(self):
        path = self.root/'job.json'
        write_json(path, {'password': 'FICTICIO_NO_SECRETO_REAL'})
        self.assertEqual(self.invoke(['plan', '--config', str(path)]), 1)

    def test_inspect_is_offline_and_includes_coverage(self):
        with mock.patch.object(self.server, 'preflight', side_effect=AssertionError('No red en inspect')):
            self.assertEqual(self.invoke(['inspect', *self.common]), 0)
        self.assertTrue(list((self.root/'reports').glob('inspeccion-*.csv')))

    def test_inspect_accepts_lockout_as_valid_source_status(self):
        path = self.source / 'zimbra/accounts/00000001/account.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('zimbraAccountStatus: active', 'zimbraAccountStatus: lockout'), encoding='utf-8')
        seal(self.source)
        self.assertEqual(self.invoke(['inspect', *self.common]), 0)
        report = next((self.root/'reports').glob('inspeccion-*.csv')).read_text(encoding='utf-8')
        self.assertIn('00000001,lockout,', report)
        self.assertNotIn('ESTADO_ORIGEN_NO_RECONOCIDO', report)

    def test_audit_cos_never_modifies_server(self):
        self.assertEqual(self.invoke(['audit-cos', '--cos', 'migracion-fixture', '--work-root', str(self.root/'work'),
                                      '--log-dir', str(self.root/'logs'), '--report-dir', str(self.root/'reports')]), 0)
        self.assertTrue(list((self.root/'reports').glob('audit-cos-*.md')))
        self.assertEqual(self.server.accounts, {})

    def test_cli_limits_and_no_selector_fail_before_creation(self):
        self.assertEqual(self.invoke(['plan', *self.common, '--max-accounts', '1']), 1)
        without_selector = [value for value in self.common if value not in ('--domain', 'example.invalid')]
        self.assertEqual(self.invoke(['plan', *without_selector]), 1)
        self.assertEqual(self.server.accounts, {})

    def test_private_config_applies_same_contract(self):
        config = self.root/'job.json'
        write_json(config, {'backup_dir': str(self.source), 'domain': 'example.invalid', 'cos': 'migracion-fixture',
                            'work_root': str(self.root/'work'), 'log_dir': str(self.root/'logs'),
                            'report_dir': str(self.root/'reports'), 'checkpoint_id': 'fixture-snapshot',
                            'approver': 'fixture-operator', 'window_id': 'fixture-window'})
        self.assertEqual(self.invoke(['restore', '--config', str(config)]), 0)

    def test_resume_backend_binding_change_is_rejected(self):
        self.assertEqual(self.invoke(['restore', *self.common, '--checkpoint-id', 'fixture-snap',
                                      '--approver', 'fixture-op', '--window-id', 'fixture-win']), 0)
        changed = self.server.preflight()
        changed['host'] = 'different.example.invalid'
        with mock.patch.object(self.server, 'preflight', return_value=changed):
            self.assertEqual(self.invoke(['resume', '--run-id', self.run_id(), '--work-root', str(self.root/'work')]), 1)


class TransportTests(unittest.TestCase):
    def test_password_reason_whitelist_and_line_scope(self):
        self.assertEqual(password_rejection_reason('ERROR: account.INVALID_PASSWORD (password contains username SECRET)'), 'PASSWORD_CONTIENE_USUARIO')
        self.assertEqual(password_rejection_reason('prov> ERROR: account.INVALID_PASSWORD (too common SECRET)'), 'PASSWORD_COMUN_RECHAZADA')
        self.assertEqual(password_rejection_reason('ERROR: account.INVALID_PASSWORD (not enough punctuation characters)'), 'PASSWORD_FALTA_PUNTUACION')
        self.assertEqual(password_rejection_reason('password contains username\nERROR: account.INVALID_PASSWORD (UNKNOWN_SECRET)'), 'PASSWORD_MOTIVO_NO_IDENTIFICADO')
        self.assertEqual(PasswordRejected('RAW_SECRET').reason_code, 'PASSWORD_MOTIVO_NO_IDENTIFICADO')

    def test_temporary_secret_excludes_username_and_has_budget(self):
        for localpart in ('a', 'Ab', 'nombre'):
            for _ in range(10):
                value = temporary_password_for_account(localpart+'@example.invalid', target()['policy'])
                self.assertNotIn(localpart.casefold(), value.casefold())
                self.assertTrue(core.password_satisfies_policy(value, target()['policy']))
        with mock.patch.object(core, 'generate_temporary_password', return_value='Aa1!CONTAINS_USER') as generate:
            with self.assertRaisesRegex(Error, 'GENERADOR_USUARIO_NO_SATISFACIBLE'):
                temporary_password_for_account('contains@example.invalid', target()['policy'])
        self.assertEqual(generate.call_count, 64)

    def test_create_retries_common_only_after_absence(self):
        uuid = '55555555-5555-5555-5555-555555555555'
        actual = [('zimbraId', uuid), ('zimbraAccountStatus', 'locked'), ('zimbraCOSId', COS)]
        backend = Zimbra()
        order = []
        def batch(*_):
            order.append('ca')
            if order.count('ca') == 1:
                raise PasswordRejected('PASSWORD_COMUN_RECHAZADA')
            return uuid
        def account(*_, **kwargs):
            order.append('ga')
            return None if kwargs.get('missing_ok') else actual
        with mock.patch.object(backend, 'batch', side_effect=batch), mock.patch.object(backend, 'account', side_effect=account):
            self.assertEqual(backend.create('uno@example.invalid', target()), uuid)
        self.assertEqual(order, ['ca', 'ga', 'ca', 'ga'])

    def test_retry_budget_limited(self):
        backend = Zimbra()
        with mock.patch.object(backend, 'batch', side_effect=PasswordRejected('PASSWORD_COMUN_RECHAZADA')) as batch, mock.patch.object(backend, 'account', return_value=None) as account:
            with self.assertRaises(PasswordRejected):
                backend.create('uno@example.invalid', target())
        self.assertEqual(batch.call_count, 3)
        self.assertEqual(account.call_count, 2)

    def test_retry_stops_when_account_present(self):
        backend = Zimbra()
        with mock.patch.object(backend, 'batch', side_effect=PasswordRejected('PASSWORD_CONTIENE_USUARIO')) as batch, mock.patch.object(backend, 'account', return_value=[('zimbraId', COS)]):
            with self.assertRaisesRegex(Error, 'CREACION_AMBIGUA'):
                backend.create('uno@example.invalid', target())
        self.assertEqual(batch.call_count, 1)

    def test_retry_stops_on_absence_query_error(self):
        backend = Zimbra()
        with mock.patch.object(backend, 'batch', side_effect=PasswordRejected('PASSWORD_COMUN_RECHAZADA')) as batch, mock.patch.object(backend, 'account', side_effect=Error('TIMEOUT_ZIMBRA', True)):
            with self.assertRaisesRegex(Error, 'TIMEOUT_ZIMBRA'):
                backend.create('uno@example.invalid', target())
        self.assertEqual(batch.call_count, 1)

    def test_deterministic_or_unknown_rejections_not_retried(self):
        for error in (PasswordRejected('PASSWORD_FALTA_PUNTUACION'), PasswordRejected('unknown'), Error('TIMEOUT_ZIMBRA', True)):
            backend = Zimbra()
            with mock.patch.object(backend, 'batch', side_effect=error) as batch, mock.patch.object(backend, 'account') as account:
                with self.assertRaises(Error):
                    backend.create('uno@example.invalid', target())
            self.assertEqual(batch.call_count, 1)
            account.assert_not_called()

    def test_run_redacts_password_reason(self):
        process = mock.Mock(returncode=2)
        process.communicate.return_value = ('', 'ERROR: account.INVALID_PASSWORD (too common PRIVATE_SECRET)')
        events = []
        with mock.patch('zimbra_destino.subprocess.Popen', return_value=process):
            with self.assertRaises(PasswordRejected) as caught:
                Zimbra(event=lambda event, **fields: events.append((event, fields))).command('gc', 'default')
        self.assertEqual(caught.exception.reason_code, 'PASSWORD_COMUN_RECHAZADA')
        self.assertNotIn('PRIVATE_SECRET', repr(events) + str(caught.exception))

    def test_ssha512_only_sent_via_pipe_then_verified(self):
        backend = Zimbra()
        with mock.patch.object(backend, '_run', return_value='') as run, mock.patch.object(backend, 'check_hash', return_value=True):
            backend.apply_hash('uno@example.invalid', HASH512)
        self.assertNotIn(HASH512, repr(run.call_args.args[0]))
        self.assertIn(HASH512, run.call_args.args[1])

    def test_invalid_ssha512_does_not_start_write(self):
        backend = Zimbra()
        with mock.patch.object(backend, 'batch') as batch, self.assertRaises(Error):
            backend.apply_hash('uno@example.invalid', '{SSHA512}' + 'A'*87)
        batch.assert_not_called()

    def test_gdl_filtered_destination_query_accepts_members_footer(self):
        backend = Zimbra()
        output = '# distributionList grupo@example.invalid memberCount=1\nzimbraId: fixture\n\nmembers\nuno@example.invalid\n'
        with mock.patch.object(backend, 'command', return_value=output):
            attrs = backend.attrs('gdl', 'grupo@example.invalid', 'zimbraId')
            self.assertIn(('zimbraId', 'fixture'), attrs)
            self.assertIn(('zimbraMailForwardingAddress', 'uno@example.invalid'), attrs)
            with self.assertRaises(Error):
                backend.account('uno@example.invalid')

    def test_command_allowlist_and_no_secret_in_batch_argv(self):
        backend = Zimbra()
        with self.assertRaises(Error):
            backend.command('da', 'ficticio@example.invalid', write=True)
        with mock.patch.object(backend, '_run', return_value='') as run:
            backend.batch('ma', 'ma ficticio@example.invalid userPassword FICTICIO_HASH\n')
        self.assertNotIn('FICTICIO_HASH', repr(run.call_args.args[0]))
        self.assertIn('FICTICIO_HASH', run.call_args.args[1])
        self.assertIn('-I', run.call_args.args[0])

    def test_process_zero_exit_internal_error_not_success(self):
        process = mock.Mock(returncode=0)
        process.communicate.return_value = ('ERROR: account.INVALID_PASSWORD (FICTICIO_SECRETO)', '')
        with mock.patch('zimbra_destino.subprocess.Popen', return_value=process):
            with self.assertRaises(Error) as caught:
                Zimbra().command('gc', 'default')
        self.assertEqual(caught.exception.code, 'account.INVALID_PASSWORD')
        self.assertNotIn('FICTICIO_SECRETO', str(caught.exception))

    def test_missing_not_confused_with_connection_error(self):
        backend = Zimbra()
        with mock.patch.object(backend, 'command', side_effect=Error('account.NO_SUCH_ACCOUNT')):
            self.assertIsNone(backend.account('ficticio@example.invalid', missing_ok=True))
        with mock.patch.object(backend, 'command', side_effect=Error('zclient.IO_ERROR', True)):
            with self.assertRaises(Error):
                backend.account('ficticio@example.invalid', missing_ok=True)

    def test_timeout_terminates_process_and_reports_controlled_code(self):
        process = mock.Mock(returncode=-9, pid=54321)
        process.communicate.side_effect = [subprocess.TimeoutExpired([], 10), ('', '')]
        with mock.patch('zimbra_destino.subprocess.Popen', return_value=process), mock.patch('zimbra_destino.os.killpg', create=True) as kill:
            with self.assertRaises(Error) as caught:
                Zimbra(10).command('gc', 'default')
        self.assertEqual(caught.exception.code, 'TIMEOUT_ZIMBRA')
        if os.name == 'posix':
            kill.assert_called_once()
        else:
            process.kill.assert_called_once()

    @unittest.skipUnless(os.name == 'posix', 'Lock y permisos reales requieren Linux')
    def test_lock_excludes_second_writer(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            with Lock(Path(directory)):
                with self.assertRaises(Error):
                    with Lock(Path(directory)):
                        pass


if __name__ == '__main__':
    unittest.main()
