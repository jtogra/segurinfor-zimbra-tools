"""Pruebas reales de GNU tar con productor simulado; nunca invocan servidor Zimbra."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

RELEASE = Path(__file__).resolve().parents[1]
BACKUP_ID = 'BackupConfig-zimbra88-v3-fixture-20261028T000000Z-312'


class ArchivePolicyTests(unittest.TestCase):
    def setUp(self):
        """Cada prueba usa su propia raíz temporal privada, separada del sistema."""
        if os.name != 'posix':
            self.skipTest('Ejecutar suite en Ubuntu/WSL para Bash, GNU tar y permisos POSIX')
        self.bash = shutil.which('bash')
        if not self.bash:
            self.skipTest('Bash no disponible')
        self.temporary = tempfile.TemporaryDirectory(prefix='backup-cuentas320-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()

    def fixture(self, operation='create', success=True):
        """Genera datos ficticios con funciones reales y retorna archivo previsto."""
        result = subprocess.run([self.bash, str(RELEASE/'tests/fixture_archive.bash'), str(self.root), operation],
                                capture_output=True, text=True, timeout=60, shell=False)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        else:
            self.assertNotEqual(result.returncode, 0)
        return self.root/'out'/('.'+BACKUP_ID+'.tar.gz.part')

    def test_archive_metadata_private_root_without_chown_of_staging(self):
        path = self.fixture()
        source = self.root/'work/.staging'/BACKUP_ID
        with tarfile.open(path, 'r:gz') as archive:
            for member in archive.getmembers():
                self.assertEqual((member.uid, member.gid), (0, 0))
                self.assertEqual(member.mode & 0o7077, 0)
                self.assertEqual(member.mode & 0o700, 0o700 if member.isdir() else 0o600)
            hash_member = archive.getmember(BACKUP_ID+'/zimbra/sensitive/password-hashes/00000001.attrs')
            self.assertEqual(hash_member.mode, 0o600)
            self.assertEqual(archive.extractfile(hash_member).read(), (source/'zimbra/sensitive/password-hashes/00000001.attrs').read_bytes())
        self.assertEqual(source.stat().st_uid, os.geteuid())
        self.assertEqual((source/'zimbra/sensitive/password-hashes/00000001.attrs').stat().st_uid, os.geteuid())

    def test_manifest_policy_and_every_archived_checksum_match_source_bytes(self):
        path = self.fixture()
        source = self.root/'work/.staging'/BACKUP_ID
        with tarfile.open(path, 'r:gz') as archive:
            manifest = json.load(archive.extractfile(BACKUP_ID+'/MANIFEST.json'))
            self.assertEqual(manifest['script']['version'], '3.2.0')
            self.assertEqual(manifest['schema_version'], '1.1')
            policy = manifest['protection']['archive_file_attributes']
            self.assertEqual(policy, {'policy':'root-root-private-v1', 'owner_uid':0, 'owner_gid':0, 'group_other_access':False})
            for line in (source/'SHA256SUMS').read_text().splitlines():
                expected, name = line.split('  ', 1)
                relative = name[2:] if name.startswith('./') else name
                data = archive.extractfile(BACKUP_ID+'/'+relative).read()
                self.assertEqual(hashlib.sha256(data).hexdigest(), expected)
                self.assertEqual(data, (source/name).read_bytes())

    def test_root_extraction_matches_restore_private_file_contract(self):
        if os.geteuid() != 0:
            self.skipTest('Extracción real UID0 requiere ejecutar esta prueba como root en laboratorio local')
        path = self.fixture()
        target = self.root/'restore'
        target.mkdir(mode=0o700)
        subprocess.run(['tar', '--extract', '--gzip', '--file', str(path), '--directory', str(target),
                        '--same-owner', '--numeric-owner', '--same-permissions'], check=True, capture_output=True)
        sensitive = target/BACKUP_ID/'zimbra/sensitive/password-hashes'
        self.assertEqual((sensitive.stat().st_uid, sensitive.stat().st_gid, sensitive.stat().st_mode & 0o7777), (0, 0, 0o700))
        file = sensitive/'00000001.attrs'
        self.assertEqual((file.stat().st_uid, file.stat().st_gid, file.stat().st_mode & 0o7777), (0, 0, 0o600))
        reader_path = RELEASE.parents[1]/'restore-cuentas/v2.0.3'
        if reader_path.is_dir():
            sys.path.insert(0, str(reader_path))
            from datos_v3 import Source
            from infraestructura import private_file
            private_file(file)
            source = Source(str(target/BACKUP_ID))
            self.assertTrue(source.password_hash('00000001').startswith('{SSHA512}'))

    def test_publication_retains_outer_archive_producer_and_external_checksum(self):
        self.fixture('publish')
        archive = self.root/'out'/(BACKUP_ID+'.tar.gz')
        self.assertTrue(archive.is_file())
        self.assertEqual(archive.stat().st_uid, os.geteuid())
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        expected = archive.with_suffix(archive.suffix+'.sha256').read_text().split()[0]
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), expected)
        self.assertFalse((self.root/'work/.staging'/BACKUP_ID).exists())

    def test_tar_failure_never_publishes_complete_artifact(self):
        self.fixture('failure', success=False)
        self.assertEqual(list((self.root/'out').glob(BACKUP_ID+'*')), [])

    def test_mock_gpg_branch_retains_same_private_tar_metadata(self):
        self.fixture('encrypted')
        path = self.root/'out'/(BACKUP_ID+'.tar.gz.gpg')
        self.assertTrue(path.is_file())
        self.assertFalse((self.root/'out'/(BACKUP_ID+'.tar.gz')).exists())
        self.assertEqual(path.with_suffix('.gpg.sha256').read_text().split()[0], hashlib.sha256(path.read_bytes()).hexdigest())
        # Fixture GPG copia el TAR en su temporal; no contiene cifrado real.
        with tarfile.open(path, 'r:gz') as archive:
            member = archive.getmember(BACKUP_ID+'/zimbra/sensitive/password-hashes/00000001.attrs')
            self.assertEqual((member.uid, member.gid, member.mode), (0, 0, 0o600))

    def test_archive_outside_run_is_rejected(self):
        self.fixture('outside', success=False)
        self.assertFalse((self.root/'outside.tar.gz.part').exists())

    def test_existing_partial_is_not_overwritten(self):
        path = self.fixture('existing', success=False)
        self.assertEqual(path.read_text(), 'NO_SOBRESCRIBIR\n')

    def test_non_gnu_tar_is_rejected(self):
        self.fixture('non-gnu', success=False)


class PortableContractTests(unittest.TestCase):
    def test_bash_syntax_help_and_invalid_arguments(self):
        if os.name != 'posix':
            self.skipTest('Requiere Bash local')
        for path in [*RELEASE.glob('*.bash'), RELEASE/'tests/fixture_archive.bash']:
            check = subprocess.run(['bash', '-n', str(path)], capture_output=True, text=True, timeout=20)
            self.assertEqual(check.returncode, 0, check.stderr)
        for path in RELEASE.glob('*.bash'):
            check = subprocess.run(['bash', str(path), '--help'], capture_output=True, text=True, timeout=20)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertIn('UID/GID 0:0', check.stdout)
        for option, value in [('--jobs','0'), ('--jobs','17'), ('--command-timeout','9'), ('--expected-zimbra-series','9.0')]:
            check = subprocess.run(['bash', str(RELEASE/'BackupCuentasZimbra-v3.bash'), option, value, '--dry-run', '--allow-plaintext'],
                                   capture_output=True, text=True, timeout=20)
            self.assertNotEqual(check.returncode, 0)

    def test_branch_gates_remain_explicit(self):
        if os.name != 'posix':
            self.skipTest('Requiere Bash local')
        script = 'source "$1"; trap - EXIT ERR INT TERM; EXPECTED_ZIMBRA_SERIES="$2"; detect_and_validate_zimbra_series "$3"'
        for expected, version, accepted in [
            ('8.8', 'Release 8.8.15 FOSS edition', True),
            ('10.1', 'Release 10.1.2 FOSS edition', True),
            ('8.8', 'Release 10.1.2 FOSS edition', False),
            ('10.1', 'Release 10.1.2 NETWORK edition', False),
        ]:
            check = subprocess.run(['bash', '-c', script, 'test-gates', str(RELEASE/'BackupCuentasZimbra-v3.bash'), expected, version],
                                   capture_output=True, text=True, timeout=20)
            self.assertEqual(check.returncode == 0, accepted, check.stderr)

    def test_source_lf_and_scope(self):
        for path in RELEASE.glob('*.bash'):
            data = path.read_bytes()
            self.assertNotIn(b'\r', data)
            self.assertFalse(data.startswith(b'\xef\xbb\xbf'))
        engine = (RELEASE/'BackupCuentasZimbra-v3.bash').read_text(encoding='utf-8')
        self.assertIn('readonly SCRIPT_VERSION="3.2.0"', engine)
        self.assertIn('--owner=0 --group=0 --numeric-owner', engine)
        self.assertNotIn('chown root', '\n'.join(line for line in engine.splitlines() if not line.startswith('#')))


if __name__ == '__main__':
    unittest.main()
