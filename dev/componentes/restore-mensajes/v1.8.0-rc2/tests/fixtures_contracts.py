# Creador y responsable técnico: Javier Togra; jtogra@segurinfor.net
# Empresa: Segurinfor CA; país: Ecuador
# SPDX-License-Identifier: MPL-2.0
"""Contrato 2.5.x y restaurador 1.5: solo fixtures ficticios; sin Zimbra real."""
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value

base = module('restore_fixture_base', Path(__file__).parent / 'fixtures_mailbox.py')
r = module('restore_v15', ROOT / 'zimbra_mailbox_restore.py')

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temporary.cleanup)
        self.fixture = base.BackupFixture(self.temporary.name)
        self.promote('2.5.3-rc1')

    def promote(self, version, scope='full'):
        f = self.fixture
        cfg = r.parse_key_values(f.root / 'RUN_CONFIG.tsv')
        cfg.update(tool_version=version, scope=scope, days='', cut_off_epoch_ms='', cut_off_utc='')
        if scope != 'full':
            cfg.update(days='365' if scope == 'last365' else '30',
                       cut_off_epoch_ms='1758391200000', cut_off_utc='2025-09-20T18:00:00Z')
        f.write_text('RUN_CONFIG.tsv', ''.join(k+'\t'+v+'\n' for k,v in cfg.items()))
        for artifact in f.root.glob('dominios/*/usuarios/*/cuenta.tgz'):
            with tarfile.open(artifact, 'r:gz') as archive:
                data = {m.name: archive.extractfile(m).read() for m in archive.getmembers() if m.isfile()}
            metadata = json.loads(data['./COMPONENTS.json'])
            metadata.update(tool_version=version, scope=scope, days=int(cfg['days']) if cfg['days'] else '',
                            cutoff_epoch_ms=cfg['cut_off_epoch_ms'])
            data['./COMPONENTS.json'] = json.dumps(metadata).encode()
            with tarfile.open(artifact, 'w:gz') as archive:
                for name, content in data.items():
                    base.add_bytes(archive, name, content)
            f.write_text(str(artifact.relative_to(f.root))+'.sha256', base.digest(artifact)+'  cuenta.tgz\n')
        f.write_json('MANIFEST.json', dict(schema_version='3', tool_version=version,
                     source_and_scope=cfg, accounts=3, successful=3, pending=0, capture_status='complete'))
        f.write_text('RUN_STATE', 'complete\n')
        f.refresh_checksums()

    def inspect(self):
        return r.inspect_backup(self.fixture.root, self.fixture.backup_id)

    def test_all_recorded_versions_and_temporal_scopes(self):
        for version in r.V25_SOURCES:
            for scope in ('full', 'last365', 'days'):
                with self.subTest(version=version, scope=scope):
                    self.promote(version, scope)
                    before = base.digest(self.fixture.root/'MANIFEST.json')
                    backup = self.inspect()
                    self.assertEqual(backup['config']['tool_version'], version)
                    self.assertEqual(before, base.digest(self.fixture.root/'MANIFEST.json'))

    def test_product_contract_matches_backup_writer(self):
        import sys
        producer_dir = ROOT.parents[1] / 'backup-mensajes/v2.5.4'
        if not producer_dir.is_dir():
            self.skipTest('Contrato del productor se verifica en dev/tests; no se distribuye productor')
        with mock.patch.object(sys, 'path', [str(producer_dir)] + sys.path):
            producer = module('producer_v254', producer_dir / 'backup_mensajes_v2_components.py')
        self.assertEqual(r.V25_SOURCES, producer.COMPATIBLE_RECORD_VERSIONS)

    def test_v25_integrity_bypass_is_rejected(self):
        for bundles, hashes in ((False, True), (True, False), (False, False)):
            with self.assertRaisesRegex(r.RestoreError, 'validación estricta'):
                r.inspect_backup(self.fixture.root, self.fixture.backup_id,
                                 verify_bundles=bundles, verify_artifact_integrity=hashes)

    def test_partial_run_is_rejected(self):
        self.fixture.write_text('RUN_STATE', 'partial\n')
        self.fixture.refresh_checksums()
        with self.assertRaisesRegex(r.RestoreError, 'RUN_STATE'):
            self.inspect()

    def test_missing_run_state_is_rejected(self):
        (self.fixture.root/'RUN_STATE').unlink()
        self.fixture.refresh_checksums()
        with self.assertRaises(r.RestoreError):
            self.inspect()

    def test_inconsistent_manifest_and_counts_are_rejected(self):
        for key, value in [('tool_version','2.5.0-rc1'), ('pending',1), ('successful',2),
                           ('accounts',True), ('schema_version','2'), ('capture_status','partial'),
                           ('source_and_scope',{})]:
            with self.subTest(key=key):
                self.promote('2.5.3-rc1')
                manifest = r.read_json(self.fixture.root/'MANIFEST.json')
                manifest[key] = value
                self.fixture.write_json('MANIFEST.json',manifest)
                self.fixture.refresh_checksums()
                with self.assertRaises(r.RestoreError):
                    self.inspect()

    def test_unknown_version_is_rejected(self):
        self.promote('2.5.99-rc1')
        with self.assertRaises(r.RestoreError):
            self.inspect()

    def test_missing_account_marker_blocks_complete_set(self):
        (self.fixture.root/'estado/cuentas/00000001.ok').unlink()
        self.fixture.refresh_checksums()
        with self.assertRaises(r.RestoreError):
            self.inspect()

    def test_checksum_corruption_is_rejected(self):
        artifact = next(self.fixture.root.glob('dominios/*/usuarios/*/cuenta.tgz'))
        with artifact.open('ab') as handle:
            handle.write(b'corruption')
        with self.assertRaisesRegex(r.RestoreError,'Checksum'):
            self.inspect()

    def test_temporal_contradiction_is_rejected(self):
        self.promote('2.5.3-rc1','days')
        cfg = r.parse_key_values(self.fixture.root/'RUN_CONFIG.tsv')
        cfg['cut_off_epoch_ms']='1758391201000'
        self.fixture.write_text('RUN_CONFIG.tsv',''.join(k+'\t'+v+'\n' for k,v in cfg.items()))
        manifest=r.read_json(self.fixture.root/'MANIFEST.json')
        manifest['source_and_scope']=cfg
        self.fixture.write_json('MANIFEST.json',manifest)
        self.fixture.refresh_checksums()
        with self.assertRaisesRegex(r.RestoreError,'no coincide'):
            self.inspect()

    def test_bundle_mismatch_is_rejected(self):
        cfg = r.parse_key_values(self.fixture.root/'RUN_CONFIG.tsv')
        cfg['tool_version']='2.5.0-rc1'
        self.fixture.write_text('RUN_CONFIG.tsv',''.join(k+'\t'+v+'\n' for k,v in cfg.items()))
        manifest=r.read_json(self.fixture.root/'MANIFEST.json')
        manifest.update(tool_version='2.5.0-rc1',source_and_scope=cfg)
        self.fixture.write_json('MANIFEST.json',manifest)
        self.fixture.refresh_checksums()
        with self.assertRaisesRegex(r.RestoreError,'bundle no coincide'):
            self.inspect()

    def test_multidomain_file_preserves_order_and_rejects_invalid_selection(self):
        backup=self.inspect()
        path=Path(self.temporary.name)/'cuentas.txt'
        path.write_text('# muestra\ncarla@other.test\n\nana@example.test\n')
        rows, selector=r.select_accounts(backup, accounts_file=path)
        self.assertEqual([row['id'] for row in rows],['00000003','00000001'])
        self.assertEqual(selector['sha256'],base.digest(path))
        for text in ('', 'ana@example.test\nana@example.test', 'missing@example.test', '../x', 'a@example.test;id'):
            path.write_text(text)
            with self.assertRaises(r.RestoreError):
                r.select_accounts(backup,accounts_file=path)

    def test_plan_limits_and_unimplemented_components(self):
        backup=self.inspect()
        rows,selector=r.select_accounts(backup,domain='example.test')
        with self.assertRaises(r.RestoreError):
            r.build_plan(backup,base.target_profile(),base.compatibility(),rows,selector,
                         'full',None,'none','lab',1,True)
        plan=r.build_plan(backup,base.target_profile(),base.compatibility(),rows,selector,
                          'full',None,'contacts,calendars,tasks,tags','lab',2,True)
        self.assertTrue(all(a['status']=='blocked' for a in plan['actions'] if a['kind']!='messages'))
        self.assertEqual(plan['collision_policy'],'skip')
        self.assertEqual(plan['source']['tool_version'],'2.5.3-rc1')

    def test_profile_mismatch_is_rejected(self):
        matrix=r.load_compatibility(ROOT/'config/restore/mailbox-compatibility-v1.json')
        with self.assertRaises(r.RestoreError):
            r.match_compatibility(self.inspect(),base.target_profile(),matrix,allow_experimental=True)

    def test_inner_message_backslashes_are_preserved_without_extraction(self):
        artifact=next(self.fixture.root.glob('dominios/*/usuarios/*/cuenta.tgz'))
        inner=io.BytesIO()
        with tarfile.open(fileobj=inner,mode='w:gz') as archive:
            base.add_bytes(archive, r'Inbox/uno\\dos/message.eml', b'Subject: ficticio\n\nmensaje')
        with tarfile.open(artifact,'r:gz') as archive:
            data={m.name:archive.extractfile(m).read() for m in archive.getmembers() if m.isfile()}
        data['./messages/messages.tgz']=inner.getvalue()
        metadata=json.loads(data['./COMPONENTS.json'])
        record=next(a for a in metadata['artifacts'] if a['path']=='messages/messages.tgz')
        record.update(size=len(inner.getvalue()),sha256=r.sha256_bytes(inner.getvalue()))
        data['./COMPONENTS.json']=json.dumps(metadata).encode()
        with tarfile.open(artifact,'w:gz') as archive:
            for name,content in data.items():
                base.add_bytes(archive,name,content)
        self.fixture.write_text(str(artifact.relative_to(self.fixture.root))+'.sha256',base.digest(artifact)+'\n')
        self.fixture.refresh_checksums()
        backup=self.inspect()
        work=Path(self.temporary.name)/'work'
        work.mkdir()
        output=r.extract_messages_bundle(self.fixture.root,artifact.relative_to(self.fixture.root).as_posix(),work,backup['config'])
        self.assertEqual(output.read_bytes(),inner.getvalue())

    def test_reexecution_never_reimports_restored_or_verified_units(self):
        backup=self.inspect()
        rows,selector=r.select_accounts(backup,account='ana@example.test')
        plan=r.build_plan(backup,base.target_profile(),base.compatibility(),rows,selector,
                          'full',None,'none','lab',1,True)
        action=next(a for a in plan['actions'] if a['status']=='pending')
        for status in ('restored','verified','running','failed'):
            journal=Path(self.temporary.name)/(status+'.jsonl')
            r.append_jsonl(journal,dict(unit_id=r.action_unit_id(plan,action),
                           plan_sha256=plan['plan_sha256'],account_id=action['account_id'],
                           kind='messages',status=status))
            with mock.patch.object(r,'run_command') as command:
                if status in ('running','failed'):
                    with self.assertRaises(r.RestoreError):
                        r._execute_restore_actions(plan,journal,1,Path(self.temporary.name))
                else:
                    result=r._execute_restore_actions(plan,journal,1,Path(self.temporary.name))
                    self.assertEqual(result[status],1)
                command.assert_not_called()

    def test_timeout_is_controlled(self):
        import subprocess
        with mock.patch.object(r.subprocess,'run',side_effect=subprocess.TimeoutExpired('fake',1)):
            with self.assertRaises(r.RestoreError):
                r.run_command(['fake'],timeout=1)

    def test_journal_chain_rejects_modification(self):
        path=Path(self.temporary.name)/'journal.jsonl'
        r.append_jsonl(path,{'status':'verified','account_id':'00000001'})
        path.write_text(path.read_text().replace('verified','failed'))
        with self.assertRaises(r.RestoreError):
            r.parse_journal_events(path)

class RegressionTests(unittest.TestCase):
    """Reejecuta verificaciones heredadas contra el motor nuevo, con aislamiento."""
    def setUp(self):
        self.binding = mock.patch.object(base, 'restore', r)
        self.binding.start()
        self.addCleanup(self.binding.stop)
        self.legacy = base.RestoreTests()
        temporary_binding = mock.patch.object(tempfile, 'tempdir', str(Path(__file__).resolve().parent))
        temporary_binding.start()
        self.addCleanup(temporary_binding.stop)
        self.legacy.setUp()
        self.addCleanup(self.legacy.tearDown)


def legacy_test(name):
    """Adapta un test heredado al motor candidato sin editar fuentes anteriores."""
    def run(self):
        getattr(self.legacy, name)()
    return run


for name in unittest.defaultTestLoader.getTestCaseNames(base.RestoreTests):
    if name not in ('test_ordered_file_rejects_gaps_and_multiple_domains',
                    'test_machine_compatibility_matches_only_exact_supported_profile'):
        setattr(RegressionTests, name, legacy_test(name))

if __name__=='__main__':
    unittest.main()
