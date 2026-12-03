"""Pruebas del pipeline V2 con backup ficticio y servidor en memoria."""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lectura_v3 as core
from datos_v3 import Source, attrs_from_text, one, many, distribution_list_attrs, NO_SIGNATURE_ID
from componentes import signatures_wanted, signature_uuid
from infraestructura import Error, State, read_json, write_json, space_check, csv_report
from motor import Runner, final_state, reports, public_target
import restaurar_cuentas as cli
from fixtures_v2 import backup, seal, FakeZimbra, target, SOURCE_SIGNATURE, HASH, HASH512


class V2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.temp.name)
        self.backup_dir = self.root / 'backup'
        backup(self.backup_dir)
        self.source = Source(str(self.backup_dir))
        self.backend = FakeZimbra()
        self.state = State(self.root / 'state', create=True)
        self.job = {**cli.DEFAULTS, 'selected_ids': ['00000001', '00000002'], 'domain': 'example.invalid',
                    'components': ['accounts', 'aliases', 'signatures', 'identities', 'filters', 'lists'],
                    'cos': 'migracion-fixture'}
        self.runner = Runner(self.source, self.backend, self.job, target(), self.state)

    def tearDown(self):
        self.temp.cleanup()

    def execute(self, verify=False):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.runner.execute(verify)


    def foreign_identity(self):
        """Fixture de remitente distinto, sin datos reales; segunda identidad válida."""
        path = self.backup_dir/'zimbra/accounts/00000001/identities.attrs'
        path.write_text('# name Otra\nzimbraPrefIdentityName: Otra\nzimbraPrefFromAddress: tercero@example.invalid\n'
                        '# name DEFAULT\nzimbraPrefIdentityName: DEFAULT\nzimbraPrefFromAddress: uno@example.invalid\n', encoding='utf-8')
        self.reseal()

    def test_foreign_identity_deferred_valid_identity_and_other_account_continue(self):
        self.foreign_identity()
        self.assertEqual(self.execute(), 2)
        first = self.state.get('account:00000001')
        self.assertEqual(first['status'], 'identity_pending')
        self.assertNotIn('identities', first['done'])
        self.assertNotIn('final', first['done'])
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'locked')
        self.assertNotIn('Otra', self.backend.accounts['uno@example.invalid']['identities'])
        self.assertEqual(self.backend.accounts['uno@example.invalid']['identities']['DEFAULT']['zimbraPrefFromAddress'], 'uno@example.invalid')
        self.assertEqual(self.state.get('account:00000002')['status'], 'complete')
        self.assertEqual(first['identity_pending'][0]['identity'], 1)
        self.assertNotIn('@', json.dumps(first['identity_pending']))

    def test_foreign_identity_resume_keeps_uuid_and_no_duplicate_create(self):
        self.foreign_identity()
        self.assertEqual(self.execute(), 2)
        first = self.state.get('account:00000001')
        self.runner.fast_resume = True
        self.backend.calls.clear()
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['uuid'], first['uuid'])
        self.assertFalse(any(row[0] == 'create' for row in self.backend.calls))

    def test_fast_complete_has_no_account_queries_or_journal_writes(self):
        self.assertEqual(self.execute(), 0)
        self.runner.fast_resume = True
        with mock.patch.object(self.backend, 'account', wraps=self.backend.account) as reads, mock.patch.object(self.state, 'save', wraps=self.state.save) as saves:
            self.assertEqual(self.execute(), 0)
        self.assertEqual(reads.call_count, 0)
        self.assertFalse(any(call.args[0].startswith('account:') for call in saves.call_args_list))

    def test_fast_ready_scan_does_not_query_components(self):
        self.assertEqual(self.execute(), 0)
        record = self.state.get('account:00000001')
        record['done'].remove('final')
        record['status'] = 'ready'
        self.state.save('account:00000001', record)
        self.runner.fast_resume = True
        with mock.patch.object(self.backend, 'account', wraps=self.backend.account) as reads:
            self.assertEqual(self.runner.run_account('00000001')['status'], 'ready')
        self.assertEqual(reads.call_count, 0)

    def test_fast_resume_trusts_complete_but_verify_detects_external_drift(self):
        self.assertEqual(self.execute(), 0)
        self.backend.accounts['uno@example.invalid']['displayName'] = 'Cambio externo'
        self.runner.fast_resume = True
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.execute(True), 2)

    def test_fast_ready_checks_uuid_before_finalization(self):
        self.assertEqual(self.execute(), 0)
        record = self.state.get('account:00000001')
        record['done'].remove('final')
        record['status'] = 'ready'
        self.state.save('account:00000001', record)
        self.backend.accounts['uno@example.invalid']['zimbraId'] = '99999999-9999-4999-8999-999999999999'
        self.runner.fast_resume = True
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['code'], 'UUID_PROPIEDAD_CAMBIO')

    def test_fast_partial_does_not_repeat_completed_components(self):
        self.assertEqual(self.execute(), 0)
        record = self.state.get('account:00000001')
        record['done'] = [stage for stage in record['done'] if stage not in ('filters', 'final')]
        record['status'] = 'failed'
        self.state.save('account:00000001', record)
        self.runner.fast_resume = True
        with mock.patch.object(self.runner.components, 'signatures', side_effect=AssertionError('No repetir firma')):
            self.assertEqual(self.execute(), 0)


    def test_plan_reports_identity_pending_without_addresses(self):
        self.foreign_identity()
        rows = self.runner.make_plan()['actions']
        row = next(row for row in rows if row['id'] == '00000001' and row['kind'] == 'identities')
        self.assertEqual(row['action'], 'deferred')
        self.assertNotIn('@', json.dumps(row))

    def test_identity_and_credential_pending_both_reported(self):
        self.foreign_identity()
        self.missing_hash()
        self.assertEqual(self.execute(), 2)
        record = self.state.get('account:00000001')
        self.assertEqual(record['status'], 'credential_pending')
        self.assertTrue(record['identity_pending'])
        manifest = {'run_id':'a'*24, 'selected_ids':self.selected(), 'stages':self.runner.stages+['final']}
        reports(self.root/'reports', manifest, self.state)
        text = (self.root/'reports/identidades-pendientes.csv').read_text(encoding='utf-8')
        self.assertIn('00000001,1,zimbraPrefFromAddress,IDENTIDAD_DIRECCION_REQUIERE_AUTORIZACION', text)
        self.assertNotIn('@', text)
        self.assertNotIn(HASH, text)

    def test_fast_ready_hash_drift_cannot_activate(self):
        self.job.update(restore_password_hashes=True, final_state='source')
        self.reseal()
        self.assertEqual(self.execute(), 0)
        record = self.state.get('account:00000001')
        record['done'].remove('final')
        record['status'] = 'ready'
        self.state.save('account:00000001', record)
        actual = self.backend.accounts['uno@example.invalid']
        actual['zimbraAccountStatus'] = 'locked'
        actual['userPassword'] = 'CAMBIO_FICTICIO'
        self.runner.fast_resume = True
        self.assertEqual(self.execute(), 2)
        self.assertEqual(actual['zimbraAccountStatus'], 'locked')
        self.assertEqual(self.state.get('account:00000001')['code'], 'HASH_NO_COINCIDE')

    def test_fast_ready_external_activation_is_not_adopted(self):
        self.assertEqual(self.execute(), 0)
        record = self.state.get('account:00000001')
        record['done'].remove('final')
        record['status'] = 'ready'
        self.state.save('account:00000001', record)
        self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'] = 'active'
        self.runner.fast_resume = True
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['code'], 'PARCIAL_NO_ESTA_BLOQUEADA')


    def test_invalid_identity_address_is_error_not_deferred(self):
        self.foreign_identity()
        path = self.backup_dir/'zimbra/accounts/00000001/identities.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('tercero@example.invalid', 'no-es-direccion'), encoding='utf-8')
        self.reseal()
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['status'], 'failed')
        self.assertFalse(self.state.get('account:00000001').get('identity_pending'))

    def test_identity_principal_casefold_is_allowed(self):
        path = self.backup_dir/'zimbra/accounts/00000001/identities.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('uno@example.invalid', 'UNO@example.invalid'), encoding='utf-8')
        self.reseal()
        self.assertEqual(self.execute(), 0)
        self.assertFalse(self.state.get('account:00000001').get('identity_pending'))

    def test_fast_ready_activation_requires_matching_hash_and_locked_state(self):
        self.job.update(restore_password_hashes=True, final_state='source')
        self.reseal()
        self.assertEqual(self.execute(), 0)
        record = self.state.get('account:00000001')
        record['done'].remove('final')
        record['status'] = 'ready'
        self.state.save('account:00000001', record)
        self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'] = 'locked'
        self.runner.fast_resume = True
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'active')
        self.assertEqual(self.state.get('account:00000001')['status'], 'complete')


    def test_post_account_phases_visible_with_private_context(self):
        from progreso import Progress
        rows = []
        self.runner.event = Progress(lambda event, **fields: rows.append((event, fields)))
        self.runner.components.event = self.runner.event
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.runner.execute(), 0)
        text = output.getvalue()
        last = text.index('Cuenta 2/2')
        self.assertIn('listas_contenedores', text[last:])
        self.assertIn('listas_miembros', text[last:])
        self.assertIn('finalizar_cuentas 2/2', text[last:])
        self.assertIn('complete', text[last:])
        self.assertNotIn('@', text)
        self.assertNotIn(HASH, text)
        final = [fields for event, fields in rows if event == 'progreso_objeto' and fields.get('pipeline_phase') == 'finalizar_cuentas']
        self.assertTrue(final)
        self.assertTrue(all('object_id' in fields for fields in final))

    def test_v3_integrity_and_explicit_selection(self):
        self.assertEqual(self.source.select(domain='example.invalid'), ['00000001', '00000002'])
        self.assertEqual(self.source.select(account_ids=['00000002']), ['00000002'])
        with self.assertRaises(Error):
            self.source.select()
        with self.assertRaises(Error):
            self.source.select(account_ids=['00000003'])

    def test_create_uuid_is_persisted_before_followup_read_failure(self):
        original = self.backend.create
        def interrupted_create(account, destination, created=None):
            original(account, destination, created)
            raise Error('TIMEOUT_ZIMBRA', True)
        with mock.patch.object(self.backend, 'create', side_effect=interrupted_create):
            with self.assertRaises(Error):
                self.execute()
        record = self.state.get('account:00000001')
        self.assertEqual(record['uuid'], self.backend.accounts['uno@example.invalid']['zimbraId'])
        replay = State(self.root / 'state')
        self.runner.state = replay
        self.runner.components.state = replay
        self.assertEqual(self.execute(), 0)
        self.assertEqual(sum(row[0] == 'create' for row in self.backend.calls), 2)

    def test_missing_or_structurally_invalid_journal_cannot_resume(self):
        with self.assertRaisesRegex(Error, 'JOURNAL_AUSENTE'):
            State(self.root / 'empty-state')
        self.state.path.write_text('{"key":"account:00000001","record":{}}\n', encoding='utf-8')
        with self.assertRaisesRegex(Error, 'JOURNAL_CORRUPTO'):
            State(self.root / 'state')

    def test_multiline_signature_and_sieve_preserved(self):
        item = self.source.account('00000001')
        self.assertIn('\n\n# Filtro ficticio\n', item['filters']['zimbraMailSieveScript'])
        self.assertIn('\n\nTelef: 000', one(item['signatures'][0][1], 'zimbraPrefMailSignature'))
        self.assertEqual(self.execute(), 0)
        actual = self.backend.accounts['uno@example.invalid']
        signature = next(iter(actual['signatures'].values()))
        self.assertEqual(signature['zimbraPrefMailSignature'], 'Persona ficticia\nEquipo\n\nTelef: 000')
        self.assertEqual(actual['zimbraMailSieveScript'], item['filters']['zimbraMailSieveScript'])

    def test_signature_ids_translated_and_identity_links_rebuilt(self):
        self.assertEqual(self.execute(), 0)
        actual = self.backend.accounts['uno@example.invalid']
        new_id = next(iter(actual['signatures'].values()))['zimbraSignatureId']
        self.assertNotEqual(new_id, SOURCE_SIGNATURE)
        self.assertEqual(actual['zimbraPrefDefaultSignatureId'], new_id)
        self.assertEqual(actual['identities']['DEFAULT']['zimbraPrefDefaultSignatureId'], new_id)

    def test_existing_account_untouched_even_locked(self):
        self.backend.add_existing('uno@example.invalid', 'locked')
        before = dict(self.backend.accounts['uno@example.invalid'])
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.backend.accounts['uno@example.invalid'], before)
        self.assertEqual(self.state.get('account:00000001')['status'], 'skipped')

    def test_origin_locked_stays_locked_with_hashes(self):
        self.job['restore_password_hashes'] = True
        self.job['final_state'] = 'source'
        self.runner = Runner(self.source, self.backend, self.job, target(), self.state)
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.backend.accounts['dos@example.invalid']['zimbraAccountStatus'], 'locked')
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'active')

    def test_partial_resume_does_not_recreate_or_duplicate(self):
        self.backend.fail = 'csig'
        self.assertEqual(self.execute(), 2)
        owned = self.state.get('account:00000001')['uuid']
        self.backend.fail = None
        self.assertEqual(self.execute(), 0)
        self.assertEqual(sum(op == 'create' for op, _ in self.backend.calls), 2)
        self.assertEqual(self.state.get('account:00000001')['uuid'], owned)
        self.assertEqual(len(self.backend.accounts['uno@example.invalid']['signatures']), 1)
        self.assertEqual(self.execute(), 0)
        self.assertEqual(sum(op == 'create' for op, _ in self.backend.calls), 2)

    def test_resume_rejects_uuid_change(self):
        self.assertEqual(self.execute(), 0)
        self.backend.accounts['uno@example.invalid']['zimbraId'] = '33333333-3333-3333-3333-333333333333'
        with self.assertRaises(Error):
            self.execute()

    def test_ambiguous_creation_never_adopted(self):
        record = self.state.get('account:00000001')
        record['intent'] = True
        self.state.save('account:00000001', record)
        self.backend.add_existing('uno@example.invalid', 'locked')
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['code'], 'CREACION_AMBIGUA_REQUIERE_CONCILIACION')
        self.assertEqual(self.backend.accounts['uno@example.invalid']['userPassword'], 'FOREIGN_CREDENTIAL')

    def test_hash_failure_keeps_locked_and_can_resume(self):
        self.job['restore_password_hashes'] = True
        self.runner = Runner(self.source, self.backend, self.job, target(), self.state)
        self.backend.fail = 'hash'
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'locked')
        self.backend.fail = None
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.backend.accounts['uno@example.invalid']['userPassword'], HASH)

    def test_completed_stage_drift_not_overwritten(self):
        self.assertEqual(self.execute(), 0)
        self.backend.accounts['uno@example.invalid']['displayName'] = 'Cambio externo ficticio'
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.backend.accounts['uno@example.invalid']['displayName'], 'Cambio externo ficticio')

    def test_verify_does_not_mutate_or_change_journal(self):
        self.assertEqual(self.execute(), 0)
        journal = self.state.path.read_bytes()
        mutations = sum(op in ('create', 'ma', 'aaa', 'csig', 'mid', 'cid', 'cdl', 'adlm') for op, _ in self.backend.calls)
        self.assertEqual(self.execute(True), 0)
        self.assertEqual(self.state.path.read_bytes(), journal)
        self.assertEqual(sum(op in ('create', 'ma', 'aaa', 'csig', 'mid', 'cid', 'cdl', 'adlm') for op, _ in self.backend.calls), mutations)

    def test_plan_uses_aggregate_inventory_and_does_not_create(self):
        plan = self.runner.make_plan()
        self.assertEqual(sum(row['action'] == 'create' for row in plan['actions']), 3)
        self.assertEqual(sum(op == 'inventory' for op, _ in self.backend.calls), 1)
        self.assertFalse(any(op == 'create' for op, _ in self.backend.calls))

    def test_list_existing_is_never_modified(self):
        self.backend.lists['grupo@example.invalid'] = {'zimbraId': '44444444-4444-4444-4444-444444444444', 'members': set(), 'aliases': set()}
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.backend.lists['grupo@example.invalid']['members'], set())

    def test_list_plan_rejects_outside_members_and_known_nested_lists(self):
        item = self.source.lists(self.selected(), True)[0]
        item['members'].add('externo@other.invalid')
        self.assertEqual(self.runner.list_block_reason(item), 'MIEMBRO_FUERA_SELECCION')
        self.job['allow_external_list_members'] = True
        self.assertEqual(self.runner.list_block_reason(item), '')
        item['members'].add('grupo@example.invalid')
        self.assertEqual(self.runner.list_block_reason(item), 'LISTA_ANIDADA_REQUIERE_REVISION')
        self.assertEqual(self.backend.lists, {})

    def test_verify_reports_final_state_and_list_drift_without_writes(self):
        self.assertEqual(self.execute(), 0)
        self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'] = 'active'
        journal = self.state.path.read_bytes()
        self.assertEqual(self.execute(verify=True), 2)
        self.assertIn('ESTADO_FINAL_CAMBIO', {row['code'] for row in self.runner.conflicts})
        self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'] = 'locked'
        self.backend.lists['grupo@example.invalid']['members'].clear()
        self.assertEqual(self.execute(verify=True), 2)
        self.assertIn('MEMBRESIA_NO_VERIFICADA', {row['code'] for row in self.runner.conflicts})
        self.assertEqual(self.state.path.read_bytes(), journal)

    def test_report_regenerates_manifest_coverage(self):
        self.runner.make_plan()
        manifest = {'run_id': 'b'*24, 'selected_ids': self.selected(),
                    'coverage': self.runner.coverage, 'target': public_target(target())}
        reports(self.root / 'reports', manifest, self.state)
        data = (self.root / 'reports/cobertura.csv').read_text(encoding='utf-8')
        self.assertIn('00000001', data)
        self.assertIn('00000002', data)

    def test_unsupported_manifest_schema_rejected_before_planning(self):
        path = self.backup_dir / 'MANIFEST.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['schema_version'] = 'future-version'
        path.write_text(json.dumps(data), encoding='utf-8')
        seal(self.backup_dir)
        with self.assertRaises(core.RestoreError):
            Source(str(self.backup_dir))

    def test_alias_conflict_does_not_steal_address(self):
        self.backend.add_existing('alias-uno@example.invalid')
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['code'], 'ALIAS_EN_CONFLICTO')
        self.assertEqual(self.backend.accounts['alias-uno@example.invalid']['userPassword'], 'FOREIGN_CREDENTIAL')

    def test_reports_and_journal_exclude_hash_and_content(self):
        self.job['restore_password_hashes'] = True
        self.runner = Runner(self.source, self.backend, self.job, target(), self.state)
        self.assertEqual(self.execute(), 0)
        manifest = {'run_id': 'a'*24, 'selected_ids': self.selected(), 'target': public_target(target()), 'stages': self.runner.stages}
        reports(self.root / 'reports', manifest, self.state, self.runner.coverage)
        text = self.state.path.read_text(encoding='utf-8') + ''.join(p.read_text(encoding='utf-8') for p in (self.root/'reports').iterdir())
        for forbidden in (HASH, 'Telef:', '<p>', 'fileinto', 'uno@example.invalid', 'FOREIGN_CREDENTIAL'):
            self.assertNotIn(forbidden, text)

    def selected(self):
        return ['00000001', '00000002']

    def test_invalid_backup_checksum_fails(self):
        (self.backup_dir / 'zimbra/accounts/00000001/account.attrs').write_text('changed', encoding='utf-8')
        with self.assertRaises(core.RestoreError):
            Source(str(self.backup_dir))

    def test_missing_checksum_coverage_rejected(self):
        path = self.backup_dir / 'SHA256SUMS'
        path.write_text('\n'.join(line for line in path.read_text().splitlines() if 'inventory/accounts-index.tsv' not in line)+'\n')
        with self.assertRaises(Error):
            Source(str(self.backup_dir))

    def test_basic_allowlist_excludes_admin_and_password_policy(self):
        self.assertEqual(self.execute(), 0)
        actual = self.backend.accounts['uno@example.invalid']
        self.assertNotIn('zimbraIsAdminAccount', actual)
        self.assertNotIn('zimbraPasswordMinLength', actual)

    def test_source_state_function(self):
        for configured in ('locked', 'source'):
            for credentials in (False, True):
                self.assertEqual(final_state('lockout', configured, credentials), 'locked')
        for state in ('locked', 'closed', 'pending', 'maintenance'):
            self.assertEqual(final_state(state, 'source', True), state)
        self.assertEqual(final_state('active', 'locked', True), 'locked')
        self.assertEqual(final_state('active', 'source', False), 'locked')

    def test_ssha512_observed_length_and_source_reader(self):
        self.assertEqual(len(HASH512), 105)
        self.assertTrue(core.valid_password_hash(HASH512))
        path = self.backup_dir / 'zimbra/sensitive/password-hashes/00000001.attrs'
        path.write_text('userPassword: ' + HASH512 + '\n', encoding='utf-8')
        self.reseal()
        self.assertEqual(self.source.password_hash('00000001'), HASH512)

    def test_ssha512_invalid_body_or_missing_salt_rejected(self):
        import base64
        for value in ('{SSHA512}' + 'A'*87, '{SSHA512}' + 'A'*95 + '.',
                      '{SSHA512}' + base64.b64encode(b'x'*64).decode('ascii'),
                      HASH512 + '\nexit', '{CRYPT}not-supported-here'):
            with self.subTest(length=len(value)):
                self.assertFalse(core.valid_password_hash(value))

    def test_ssha512_restore_and_verify_keep_value_and_locked_state(self):
        path = self.backup_dir / 'zimbra/sensitive/password-hashes/00000002.attrs'
        path.write_text('userPassword: ' + HASH512 + '\n', encoding='utf-8')
        self.job.update(restore_password_hashes=True, final_state='source')
        self.reseal()
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.backend.accounts['dos@example.invalid']['userPassword'], HASH512)
        self.assertEqual(self.backend.accounts['dos@example.invalid']['zimbraAccountStatus'], 'locked')
        self.assertEqual(self.execute(verify=True), 0)
        self.assertNotIn(HASH512, self.state.path.read_text(encoding='utf-8'))

    def test_lockout_origin_is_preserved_and_destination_locked_even_with_hash(self):
        path = self.backup_dir / 'zimbra/accounts/00000001/account.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('zimbraAccountStatus: active', 'zimbraAccountStatus: lockout'), encoding='utf-8')
        self.job.update(restore_password_hashes=True, final_state='source')
        self.reseal()
        self.assertEqual(self.source.account('00000001')['state'], 'lockout')
        self.assertEqual(self.execute(), 0)
        record = self.state.get('account:00000001')
        self.assertEqual(record['origin_state'], 'lockout')
        self.assertEqual(record['final_state'], 'locked')
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'locked')
        self.assertEqual(self.backend.accounts['uno@example.invalid']['userPassword'], HASH)
        self.assertEqual(self.execute(verify=True), 0)

    def test_unknown_origin_state_still_rejected(self):
        path = self.backup_dir / 'zimbra/accounts/00000001/account.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('zimbraAccountStatus: active', 'zimbraAccountStatus: unknown-state'), encoding='utf-8')
        self.reseal()
        with self.assertRaisesRegex(Error, 'ESTADO_ORIGEN_NO_RECONOCIDO'):
            self.source.account('00000001')

    def test_bad_config_or_activation_without_hash_rejected(self):
        args = cli.parser().parse_args(['plan', '--final-state', 'source'])
        with self.assertRaises(Error):
            cli.options(args)
        args = cli.parser().parse_args(['plan', '--max-accounts', '-1'])
        with self.assertRaises(Error):
            cli.options(args)

    def test_space_failure_and_journal_corruption_fail_closed(self):
        with mock.patch('infraestructura.shutil.disk_usage', return_value=type('D', (), {'free': 1})()):
            with self.assertRaises(Error):
                space_check(self.root)
        self.state.path.write_text('{broken', encoding='utf-8')
        with self.assertRaises(Error):
            State(self.state.directory)

    def test_csv_formula_injection_escaped(self):
        path = self.root / 'reports/formulas.csv'
        csv_report(path, ['value'], [{'value': '=COMMAND()'}])
        self.assertIn("'=COMMAND()", path.read_text())

    def test_no_shell_or_old_release_dependency_and_python38_grammar(self):
        for path in ROOT.glob('*.py'):
            source = path.read_text(encoding='utf-8')
            ast.parse(source, feature_version=(3, 8))
            self.assertNotIn('shell=True', source)
            self.assertNotIn('v1.0.13/', source)

    def reseal(self):
        seal(self.backup_dir)
        self.source = Source(str(self.backup_dir))
        self.runner = Runner(self.source, self.backend, self.job, target(), self.state)

    def missing_hash(self, empty=False, activate_second=False):
        """Prepara ausencia válida de userPassword solo en datos ficticios íntegros."""
        path = self.backup_dir/'zimbra/sensitive/password-hashes/00000001.attrs'
        path.write_text('# name uno@example.invalid\n'+('userPassword: \n' if empty else ''), encoding='utf-8')
        if activate_second:
            path = self.backup_dir/'zimbra/accounts/00000002/account.attrs'
            path.write_text(path.read_text(encoding='utf-8').replace('zimbraAccountStatus: locked', 'zimbraAccountStatus: active'), encoding='utf-8')
        self.job.update(restore_password_hashes=True, final_state='source', stop_after_errors=1)
        self.reseal()

    def test_missing_or_empty_hash_has_specific_code(self):
        for empty in (False, True):
            self.missing_hash(empty)
            with self.assertRaisesRegex(Error, 'HASH_ORIGEN_AUSENTE'):
                self.source.password_hash('00000001')

    def test_malformed_encoded_or_duplicate_hash_is_not_deferred(self):
        path = self.backup_dir/'zimbra/sensitive/password-hashes/00000001.attrs'
        for body in ('userPassword: {CRYPT}not-supported\n', 'userPassword:: e1NTSEF9QUFBQUFBQUFBQUE=\n',
                     'userPassword: '+HASH+'\nuserPassword: '+HASH+'\n'):
            path.write_text('# name uno@example.invalid\n'+body, encoding='utf-8')
            self.reseal()
            with self.assertRaises(Error) as caught:
                self.source.password_hash('00000001')
            self.assertNotEqual(caught.exception.code, 'HASH_ORIGEN_AUSENTE')

    def test_missing_hash_continues_limit_one_and_holds_account_locked(self):
        self.missing_hash(activate_second=True)
        self.assertEqual(self.execute(), 2)
        record = self.state.get('account:00000001')
        self.assertEqual(record['status'], 'credential_pending')
        self.assertEqual(record['code'], 'HASH_ORIGEN_AUSENTE')
        self.assertNotIn('hash', record['done'])
        self.assertNotIn('final', record['done'])
        self.assertIn('signatures', record['done'])
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'locked')
        self.assertEqual(self.backend.accounts['dos@example.invalid']['zimbraAccountStatus'], 'active')
        self.assertEqual(self.state.get('account:00000002')['status'], 'complete')
        self.assertEqual(self.state.get('list:00000001')['status'], 'complete')

    def test_plan_marks_missing_hash_deferred_and_existing_skip(self):
        self.missing_hash()
        plan = self.runner.make_plan()
        rows = [row for row in plan['actions'] if row['id'] == '00000001' and row['kind'] == 'hash']
        self.assertEqual(rows[0]['action'], 'deferred')
        self.assertEqual(rows[0]['reason'], 'HASH_ORIGEN_AUSENTE')
        self.backend.add_existing('uno@example.invalid')
        plan = self.runner.make_plan()
        rows = [row for row in plan['actions'] if row['id'] == '00000001' and row['kind'] == 'hash']
        self.assertEqual(rows[0]['action'], 'skip')

    def test_completed_hash_without_source_is_incoherent(self):
        self.missing_hash()
        self.backend.add_existing('uno@example.invalid', 'locked')
        record = self.state.get('account:00000001')
        record.update(uuid=self.backend.accounts['uno@example.invalid']['zimbraId'], done=['hash'])
        self.state.save('account:00000001', record)
        with self.assertRaisesRegex(Error, 'HASH_ETAPA_COMPLETA_SIN_ORIGEN'):
            self.execute()

    def test_missing_hash_report_explicit_no_credentials_or_content(self):
        self.missing_hash()
        self.assertEqual(self.execute(), 2)
        manifest = {'run_id':'a'*24, 'selected_ids':self.selected(), 'stages':self.runner.stages+['final']}
        reports(self.root/'reports', manifest, self.state)
        text = (self.root/'reports/credenciales-pendientes.csv').read_text(encoding='utf-8')
        self.assertIn('00000001,credential_pending,HASH_ORIGEN_AUSENTE', text)
        self.assertNotIn(HASH, text)
        self.assertNotIn('uno@example.invalid', text)
        self.assertIn('hash,pending', (self.root/'reports/etapas.csv').read_text(encoding='utf-8'))

    def test_missing_hash_resume_and_verify_stay_incomplete_without_duplicates(self):
        self.missing_hash()
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.execute(), 2)
        self.assertEqual(sum(row[0] == 'create' for row in self.backend.calls), 2)
        journal = self.state.path.read_bytes()
        self.assertEqual(self.execute(verify=True), 2)
        self.assertEqual(self.state.path.read_bytes(), journal)
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'locked')

    def test_missing_sensitive_file_is_still_fatal(self):
        path = self.backup_dir/'zimbra/sensitive/password-hashes/00000001.attrs'
        path.unlink()
        seal(self.backup_dir)
        with self.assertRaises(core.RestoreError):
            Source(str(self.backup_dir))

    def test_externally_activated_credential_pending_account_is_not_overwritten(self):
        self.missing_hash()
        self.assertEqual(self.execute(), 2)
        self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'] = 'active'
        calls = len(self.backend.calls)
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['status'], 'failed')
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'active')
        self.assertEqual(len(self.backend.calls), calls)

    def test_missing_hash_preserves_closed_origin_and_resume(self):
        self.missing_hash()
        path = self.backup_dir/'zimbra/accounts/00000001/account.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('zimbraAccountStatus: active', 'zimbraAccountStatus: closed'), encoding='utf-8')
        self.job['components'] = ['accounts', 'aliases', 'signatures', 'identities']
        self.reseal()
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'closed')
        self.assertEqual(self.state.get('account:00000001')['status'], 'credential_pending')
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.execute(verify=True), 2)

    def test_missing_hash_preserves_other_delivery_restrictions(self):
        self.missing_hash()
        self.job['components'] = ['accounts', 'aliases', 'signatures', 'identities']
        path = self.backup_dir/'zimbra/accounts/00000001/account.attrs'
        original = path.read_text(encoding='utf-8')
        for state in ('pending', 'maintenance'):
            path.write_text(original.replace('zimbraAccountStatus: active', 'zimbraAccountStatus: '+state), encoding='utf-8')
            self.backend = FakeZimbra()
            self.state = State(self.root/('state-'+state), create=True)
            self.reseal()
            self.assertEqual(self.execute(), 2)
            self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], state)
            self.assertEqual(self.execute(), 2)

    def signature_prefs(self, default, reply, without_objects=False):
        """Modifica solo fixture ficticio y regenera checksums para probar preferencias."""
        folder = self.backup_dir/'zimbra/accounts/00000001'
        path = folder/'account.attrs'
        text = path.read_text(encoding='utf-8').replace('zimbraPrefDefaultSignatureId: '+SOURCE_SIGNATURE, 'zimbraPrefDefaultSignatureId: '+default)
        path.write_text(text+'zimbraPrefForwardReplySignatureId: '+reply+'\n', encoding='utf-8')
        if without_objects:
            (folder/'signatures.attrs').write_text('', encoding='utf-8')
            path = folder/'identities.attrs'
            path.write_text(path.read_text(encoding='utf-8').replace(SOURCE_SIGNATURE, NO_SIGNATURE_ID), encoding='utf-8')
        self.reseal()

    def test_real_default_signature_and_no_reply_signature(self):
        self.signature_prefs(SOURCE_SIGNATURE, NO_SIGNATURE_ID)
        self.assertEqual(self.execute(), 0)
        actual = self.backend.accounts['uno@example.invalid']
        self.assertEqual(actual['zimbraPrefForwardReplySignatureId'], NO_SIGNATURE_ID)
        self.assertNotEqual(actual['zimbraPrefDefaultSignatureId'], NO_SIGNATURE_ID)
        self.assertNotIn(NO_SIGNATURE_ID, self.state.get('account:00000001')['maps']['signatures'])
        self.assertEqual(self.execute(verify=True), 0)

    def test_no_default_signature_and_real_reply_signature(self):
        self.signature_prefs(NO_SIGNATURE_ID, SOURCE_SIGNATURE)
        self.assertEqual(self.execute(), 0)
        actual = self.backend.accounts['uno@example.invalid']
        self.assertEqual(actual['zimbraPrefDefaultSignatureId'], NO_SIGNATURE_ID)
        self.assertNotEqual(actual['zimbraPrefForwardReplySignatureId'], NO_SIGNATURE_ID)

    def test_both_none_without_signature_objects(self):
        self.signature_prefs(NO_SIGNATURE_ID, NO_SIGNATURE_ID, without_objects=True)
        self.assertEqual(self.execute(), 0)
        actual = self.backend.accounts['uno@example.invalid']
        self.assertEqual(actual['signatures'], {})
        self.assertEqual(actual['zimbraPrefDefaultSignatureId'], NO_SIGNATURE_ID)
        self.assertEqual(actual['zimbraPrefForwardReplySignatureId'], NO_SIGNATURE_ID)
        self.assertEqual(self.execute(verify=True), 0)

    def test_identity_none_is_preserved_without_new_map(self):
        path = self.backup_dir/'zimbra/accounts/00000001/identities.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace(SOURCE_SIGNATURE, NO_SIGNATURE_ID), encoding='utf-8')
        self.reseal()
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.backend.accounts['uno@example.invalid']['identities']['DEFAULT']['zimbraPrefDefaultSignatureId'], NO_SIGNATURE_ID)

    def test_unknown_signature_reference_still_fails(self):
        self.signature_prefs(SOURCE_SIGNATURE, '99999999-9999-4999-8999-999999999999')
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['code'], 'REFERENCIA_FIRMA_SIN_MAPEO')

    def test_reserved_none_cannot_be_signature_object_id(self):
        path = self.backup_dir/'zimbra/accounts/00000001/signatures.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace(SOURCE_SIGNATURE, NO_SIGNATURE_ID), encoding='utf-8')
        self.reseal()
        with self.assertRaisesRegex(Error, 'FIRMA_ORIGEN_ID_RESERVADO'):
            signatures_wanted(self.source.account('00000001'))

    def test_reserved_none_cannot_be_destination_signature_id(self):
        with self.assertRaisesRegex(Error, 'FIRMA_DESTINO_ID_NO_VERIFICABLE'):
            signature_uuid([('zimbraSignatureId', NO_SIGNATURE_ID)])

    def test_resume_reuses_signature_map_after_none_failure(self):
        self.signature_prefs(SOURCE_SIGNATURE, NO_SIGNATURE_ID)
        def old_mapping(source_id, mapping, code):
            if source_id not in mapping:
                raise Error(code)
            return mapping[source_id]
        with mock.patch('componentes.mapped_signature_id', side_effect=old_mapping):
            self.assertEqual(self.execute(), 2)
        previous = self.state.get('account:00000001')['maps']['signatures'][SOURCE_SIGNATURE]
        before = len(self.backend.accounts['uno@example.invalid']['signatures'])
        self.assertEqual(self.execute(), 0)
        self.assertEqual(len(self.backend.accounts['uno@example.invalid']['signatures']), before)
        self.assertEqual(self.state.get('account:00000001')['maps']['signatures'][SOURCE_SIGNATURE], previous)

    def test_privileged_attributes_present_in_source_are_not_imported(self):
        path = self.backup_dir / 'zimbra/accounts/00000001/account.attrs'
        path.write_text(path.read_text(encoding='utf-8') + '\nzimbraIsAdminAccount: TRUE\nzimbraPasswordMinLength: 1\nzimbraMailTransport: smtp:foreign.example.invalid\n', encoding='utf-8')
        self.reseal()
        self.assertEqual(self.execute(), 0)
        actual = self.backend.accounts['uno@example.invalid']
        for field in ('zimbraIsAdminAccount', 'zimbraPasswordMinLength', 'zimbraMailTransport'):
            self.assertNotIn(field, actual)

    def test_malformed_signature_does_not_block_basic_only_profile(self):
        path = self.backup_dir / 'zimbra/accounts/00000001/signatures.attrs'
        path.write_text('unexpected private content\n', encoding='utf-8')
        self.job['components'] = ['accounts']
        self.reseal()
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.state.get('account:00000001')['status'], 'complete')

    def test_malformed_required_signature_leaves_basic_created_and_pending(self):
        path = self.backup_dir / 'zimbra/accounts/00000001/signatures.attrs'
        path.write_text('unexpected private content\n', encoding='utf-8')
        self.reseal()
        self.assertEqual(self.execute(), 2)
        record = self.state.get('account:00000001')
        self.assertIn('basic', record['done'])
        self.assertEqual(record['stage'], 'signatures')
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraAccountStatus'], 'locked')
        self.assertNotIn('unexpected private content', self.state.path.read_text(encoding='utf-8'))

    def test_no_quota_import_without_opt_in(self):
        self.assertEqual(self.execute(), 0)
        self.assertNotIn('zimbraMailQuota', self.backend.accounts['uno@example.invalid'])
        self.job['restore_account_quotas'] = True
        # Nueva corrida independiente contra otro destino simulado.
        self.backend = FakeZimbra()
        self.state = State(self.root / 'quota-state', create=True)
        self.runner = Runner(self.source, self.backend, self.job, target(), self.state)
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.backend.accounts['uno@example.invalid']['zimbraMailQuota'], '10485760')

    def test_cross_domain_alias_fails_without_touching_foreign_namespace(self):
        path = self.backup_dir / 'zimbra/accounts/00000001/account.attrs'
        path.write_text(path.read_text(encoding='utf-8') + '\nzimbraMailAlias: externo@other.invalid\n', encoding='utf-8')
        self.reseal()
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.state.get('account:00000001')['code'], 'ALIAS_FUERA_DOMINIO_SELECCIONADO')
        self.assertNotIn('externo@other.invalid', self.backend.accounts['uno@example.invalid']['aliases'])

    def test_list_acl_is_pending_not_silently_dropped(self):
        path = self.backup_dir / 'zimbra/distribution-lists/00000001.attrs'
        path.write_text(path.read_text(encoding='utf-8').replace('\nmembers\n', '\nzimbraACE: fixture-delegation\n\nmembers\n'), encoding='utf-8')
        self.reseal()
        self.assertEqual(self.execute(), 2)
        self.assertEqual(self.backend.lists, {})
        self.assertEqual(self.state.get('list:00000001')['code'], 'LISTA_CON_DERECHOS_REQUIERE_REVISION')

    def test_gdl_source_footer_plan_restore_verify_do_not_edit_backup(self):
        checksum_before = (self.backup_dir / 'SHA256SUMS').read_bytes()
        path = self.backup_dir / 'zimbra/distribution-lists/00000001.attrs'
        before = path.read_bytes()
        plan = self.runner.make_plan()
        self.assertTrue(any(row['kind'] == 'list' and row['action'] == 'create' for row in plan['actions']))
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.execute(verify=True), 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual((self.backup_dir / 'SHA256SUMS').read_bytes(), checksum_before)
        self.assertEqual(self.backend.lists['grupo@example.invalid']['members'], {'uno@example.invalid', 'dos@example.invalid'})

    def test_gdl_footer_empty_legacy_and_crlf(self):
        for text in ('zimbraId: fixture\n', 'zimbraId: fixture\n\nmembers\n', 'zimbraId: fixture\r\n\r\nmembers\r\n'):
            with self.subTest(text=text):
                self.assertEqual(one(distribution_list_attrs(text, set()), 'zimbraId'), 'fixture')
        self.assertEqual(many(distribution_list_attrs('zimbraId: fixture\r\n\r\nmembers\r\nuno@example.invalid\r\n'), 'zimbraMailForwardingAddress'), {'uno@example.invalid'})

    def test_gdl_footer_duplicate_members_are_not_duplicated(self):
        attrs = distribution_list_attrs('zimbraId: fixture\n\nmembers\nuno@example.invalid\nuno@example.invalid\n')
        self.assertEqual([value for field, value in attrs if field == 'zimbraMailForwardingAddress'], ['uno@example.invalid'])

    def test_gdl_footer_rejects_unknown_tail_and_multiple_markers(self):
        prefix = 'zimbraId: fixture\n\nmembers\n'
        for tail in ('zimbraMailStatus: enabled\n', 'exit\n', '# comentario\n', 'members\n', 'invalid-address\n'):
            with self.subTest(tail=tail), self.assertRaises((Error, core.RestoreError)):
                distribution_list_attrs(prefix + tail)
        with self.assertRaises(Error):
            distribution_list_attrs('zimbraId: fixture\nmembers\n')

    def test_gdl_footer_mismatches_stop_without_exposing_values(self):
        text = 'zimbraMailForwardingAddress: uno@example.invalid\n\nmembers\ndos@example.invalid\n'
        with self.assertRaisesRegex(Error, 'LISTA_MEMBERS_ATRIBUTOS_DIFIEREN') as caught:
            distribution_list_attrs(text)
        self.assertNotIn('example.invalid', str(caught.exception))
        path = self.backup_dir / 'zimbra/distribution-lists/00000001.members'
        path.write_text('uno@example.invalid\n', encoding='utf-8')
        self.reseal()
        with self.assertRaisesRegex(Error, 'LISTA_MEMBERS_ARCHIVO_DIFIERE'):
            self.source.lists(self.selected(), True)

    def test_generic_account_reader_does_not_ignore_members_footer(self):
        with self.assertRaises((Error, core.RestoreError)):
            attrs_from_text('zimbraAccountStatus: active\n\nmembers\nuno@example.invalid\n')

    def test_gdl_external_member_requires_same_explicit_opt_in(self):
        path = self.backup_dir / 'zimbra/distribution-lists/00000001.attrs'
        text = path.read_text(encoding='utf-8').replace('\nmembers\n', '\nzimbraMailForwardingAddress: externo@other.invalid\n\nmembers\n')
        path.write_text(text + 'externo@other.invalid\n', encoding='utf-8')
        members_path = path.with_suffix('.members')
        members_path.write_text(members_path.read_text(encoding='utf-8') + 'externo@other.invalid\n', encoding='utf-8')
        self.reseal()
        plan = self.runner.make_plan()
        self.assertTrue(any(row.get('reason') == 'MIEMBRO_FUERA_SELECCION' for row in plan['actions']))
        self.assertEqual(self.backend.lists, {})
        self.job['allow_external_list_members'] = True
        self.assertEqual(self.execute(), 0)
        self.assertIn('externo@other.invalid', self.backend.lists['grupo@example.invalid']['members'])

    def test_verify_drift_appears_in_conflicts_without_journal_change(self):
        self.assertEqual(self.execute(), 0)
        original = self.state.path.read_bytes()
        self.backend.accounts['uno@example.invalid']['displayName'] = 'Otro valor ficticio'
        self.assertEqual(self.execute(True), 2)
        self.assertEqual(self.state.path.read_bytes(), original)
        self.assertTrue(any(row['code'] == 'ATRIBUTO_BASICO_CAMBIO' for row in self.runner.conflicts))


if __name__ == '__main__':
    unittest.main()
