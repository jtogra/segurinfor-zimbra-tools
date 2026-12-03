"""Pruebas de la CLI reanudable con Zimbra simulado y filesystem POSIX."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

FIXTURE = Path(__file__).with_name("fixture_resume.bash")
UUID_ONE = "00000000-0000-0000-0000-000000000001"
UUID_TWO = "00000000-0000-0000-0000-000000000002"


@unittest.skipUnless(os.name == "posix", "Requiere Bash y permisos POSIX")
class ResumeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="backup-resume-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        for name in ("work", "lock", "log"):
            (self.root / name).mkdir(mode=0o700)

    def invoke(self, mode, *args, success=True):
        result = subprocess.run(["bash", str(FIXTURE), str(self.root), mode, *args],
                                capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result

    def partial(self):
        [path] = (self.root / "work").iterdir()
        return path

    def captures(self):
        return (self.root / "account-captures").read_text().splitlines()

    def verify_archive(self, run_id):
        archive = self.root / "out" / (run_id + ".tar.gz")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual(archive.with_suffix(".gz.sha256").read_text(),
                         f"{digest}  {archive.name}\n")
        self.assertFalse((self.root / "work" / run_id).exists())
        return archive

    def test_resume_reuses_verified_account_and_dry_run_is_read_only(self):
        self.invoke("account-failure", success=False)
        partial = self.partial()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.invoke("normal", "--resume", partial.name, "--dry-run")
        self.assertIn("Cuentas reutilizables: 1", result.stdout)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.invoke("normal", "--resume", partial.name)
        self.assertCountEqual(self.captures(), [UUID_ONE, UUID_TWO])
        archive = self.verify_archive(partial.name)
        previous = archive.stat().st_mtime_ns
        self.invoke("normal", "--resume", partial.name)
        self.assertEqual(previous, archive.stat().st_mtime_ns)

    def test_corruption_repeats_account_but_drift_and_changed_scope_stop(self):
        self.invoke("account-failure", success=False)
        partial = self.partial()
        self.invoke("drift", "--resume", partial.name, success=False)
        self.invoke("normal", "--resume", partial.name, "--include-password-hashes",
                    "--accept-plaintext-password-hash-risk", success=False)
        (partial / "zimbra/accounts/00000002/account.attrs").write_text("dañado")
        (partial / "zimbra/global/global-config.attrs").write_text("dañado")
        self.invoke("normal", "--resume", partial.name)
        self.assertCountEqual(self.captures(), [UUID_ONE, UUID_ONE, UUID_TWO])
        self.verify_archive(partial.name)

    def test_kill_between_checksum_and_archive(self):
        self.invoke("kill-publish", success=False)
        partial = self.partial()
        self.assertTrue((self.root / "out" / (partial.name + ".tar.gz.sha256")).is_file())
        self.assertFalse((self.root / "out" / (partial.name + ".tar.gz")).exists())
        self.invoke("normal", "--resume", partial.name, "--dry-run")
        self.invoke("normal", "--resume", partial.name)
        self.assertCountEqual(self.captures(), [UUID_ONE, UUID_TWO])
        self.verify_archive(partial.name)

    def test_rejects_unsafe_id_and_busy_lock(self):
        self.invoke("normal", "--resume", "../no", success=False)
        self.invoke("account-failure", success=False)
        partial = self.partial()
        import fcntl
        with (self.root / "lock/backup-config-v3.lock").open("r") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self.invoke("normal", "--resume", partial.name, success=False)

    def test_failed_run_removes_password_hashes_and_resume_recollects(self):
        args = ("--include-password-hashes", "--accept-plaintext-password-hash-risk")
        self.invoke("account-failure", *args, success=False)
        partial = self.partial()
        self.assertFalse((partial / "sensitive-working").exists())
        self.invoke("normal", "--resume", partial.name, *args)
        archive = self.verify_archive(partial.name)
        import tarfile
        with tarfile.open(archive) as handle:
            for object_id in ("00000001", "00000002"):
                name = f"{partial.name}/zimbra/sensitive/password-hashes/{object_id}.attrs"
                self.assertEqual(handle.extractfile(name).read(), b"userPassword: FICTICIO\n")

    def test_timeout_then_insufficient_space_preserves_partial(self):
        self.invoke("timeout", success=False)
        partial = self.partial()
        before = (partial / "status/resume/attempts.tsv").read_bytes()
        result = self.invoke("no-space", "--resume", partial.name, success=False)
        self.assertIn("Espacio insuficiente", result.stderr)
        self.assertEqual(before, (partial / "status/resume/attempts.tsv").read_bytes())
        self.invoke("normal", "--resume", partial.name)
        self.verify_archive(partial.name)
