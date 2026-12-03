"""Conjuntos parciales ficticios: cuentas OK, exclusiones y corrupción bloqueante."""
import contextlib
import io
import json
import os
import unittest
from pathlib import Path
import test_restore_170 as base


@unittest.skipUnless(os.name == "posix", "Pipeline de recuperación requiere Linux")
class PartialRecoveryTests(unittest.TestCase):
    run_cli = base.PipelineTests.run_cli
    precheck = base.PipelineTests.precheck

    def setUp(self):
        base.PipelineTests.setUp(self)
        case = base.contracts.ContractTests()
        case.fixture = self.fixture
        case.promote("2.5.4")
        self.fixture.write_text("estado/cuentas/00000002.tsv", "failed\t1\tfixture\t-\t-\n")
        (self.fixture.root / "estado/cuentas/00000002.ok").unlink()
        self.fixture.write_text("RUN_STATE", "partial\n")
        manifest = self.e.read_json(self.fixture.root / "MANIFEST.json")
        manifest.update(successful=2, pending=1, capture_status="partial")
        self.fixture.write_json("MANIFEST.json", manifest)
        self.fixture.refresh_checksums()

    def inspect(self, **kwargs):
        """Inspección explícita de snapshot parcial ficticio."""
        return self.e.inspect_backup(self.fixture.root, self.fixture.backup_id, recover_ok_accounts=True, **kwargs)

    def plan(self):
        """Seleccionar dominio: ana OK, bob failed, carla fuera del selector."""
        self.assertEqual(self.run_cli("plan", "--operation", str(self.op), "--recover-ok-accounts",
            "--domain", "example.test", "--messages", "full", "--environment", "lab",
            "--max-changes", "1", "--accept-unsigned-backup-lab"), 0, self.error.getvalue())
        return self.e.read_json(self.op.parent / "informes/plan.json")

    def test_default_strict_blocks_partial(self):
        with self.assertRaises(self.e.RestoreError):
            self.e.inspect_backup(self.fixture.root, self.fixture.backup_id)

    def test_explicit_recovery_declares_account_states(self):
        result = self.inspect()
        self.assertEqual(result["verified_account_count"], 2)
        self.assertEqual(result["unverified_account_count"], 1)
        self.assertEqual(result["validation_coverage"], "ok-accounts-only")
        self.assertFalse(result["account_status"]["00000002"]["ok"])

    def test_inspect_report_is_not_whole_backup_success(self):
        self.assertEqual(self.run_cli("inspect", "--operation", str(self.op), "--recover-ok-accounts"), 0)
        report = self.e.read_json(next((self.op.parent / "informes").glob("inspect-*.json")))
        self.assertFalse(report["whole_set_verified"])
        self.assertEqual(report["status"], "valid-recoverable-accounts")
        self.assertEqual(len(report["account_eligibility"]), 3)

    def test_plan_only_contains_ok_and_declares_other_accounts(self):
        plan = self.plan()
        self.assertEqual([row["account"] for row in plan["accounts"]], ["ana@example.test"])
        reasons = {row["source_account"]: row["reason"] for row in plan["excluded_accounts"]}
        self.assertEqual(reasons, {"bob@example.test": "backup-failed", "carla@other.test": "not-selected"})
        self.assertEqual(set(plan["capacity"]["measures"]), {"00000001"})

    def test_failed_artifact_is_not_required_or_imported(self):
        path = self.fixture.root / "dominios/example.test/usuarios/Ym9i/cuenta.tgz"
        path.unlink()
        # El catálogo original conserva la entrada: no lo reescribimos para recuperar.
        plan = self.plan()
        self.precheck()
        self.assertEqual(self.run_cli("restore", "--operation", str(self.op), "--confirmation",
            "RESTAURAR " + plan["plan_sha256"]), 0, self.error.getvalue())
        self.assertEqual(len([c for c in self.calls if "postRestURL" in c]), 1)
        self.assertEqual(json.loads(self.output.getvalue())["excluded"], 2)
        self.assertEqual(self.run_cli("reconcile", "--operation", str(self.op)), 0)
        report = self.e.read_json(next((self.op.parent / "informes").glob("reconcile-*.json")))
        self.assertEqual(report["summary"]["excluded"], 2)
        self.assertEqual(len(report["excluded_accounts"]), 2)
        self.assertEqual(self.run_cli("resume", "--operation", str(self.op), "--confirmation",
            "RESTAURAR " + plan["plan_sha256"]), 0, self.error.getvalue())
        self.assertEqual(len([c for c in self.calls if "postRestURL" in c]), 1)

    def test_missing_marker_on_declared_ok_blocks(self):
        (self.fixture.root / "estado/cuentas/00000001.ok").unlink()
        with self.assertRaisesRegex(self.e.RestoreError, "sin marcador"):
            self.inspect()

    def test_corruption_on_declared_ok_blocks(self):
        path = self.fixture.root / "dominios/example.test/usuarios/YW5h/cuenta.tgz"
        with path.open("ab") as handle:
            handle.write(b"corrupt-fixture")
        with self.assertRaisesRegex(self.e.RestoreError, "Checksum"):
            self.inspect()

    def test_selected_only_failed_has_no_plan(self):
        self.assertEqual(self.run_cli("plan", "--operation", str(self.op), "--recover-ok-accounts",
            "--account", "bob@example.test", "--messages", "full", "--environment", "lab",
            "--accept-unsigned-backup-lab"), 2)
        self.assertFalse((self.op.parent / "informes/plan.json").exists())

    def test_running_backup_is_rejected(self):
        self.fixture.write_text("RUN_STATE", "running\n")
        with self.assertRaisesRegex(self.e.RestoreError, "detenido"):
            self.inspect()

    def test_manifest_counts_must_match_states(self):
        manifest = self.e.read_json(self.fixture.root / "MANIFEST.json")
        manifest.update(successful=1, pending=2)
        self.fixture.write_json("MANIFEST.json", manifest)
        self.fixture.refresh_checksums()
        with self.assertRaisesRegex(self.e.RestoreError, "contradicen"):
            self.inspect()

    def test_changed_state_after_plan_blocks_precheck(self):
        self.plan()
        self.fixture.write_text("estado/cuentas/00000002.tsv", "pending\t0\tfixture\t-\t-\n")
        self.assertEqual(self.run_cli("precheck", "--operation", str(self.op), "--checkpoint-id", "CKPT-test",
            "--approver", "tester", "--window-id", "WIN-test"), 2)
        self.assertIn("cambiaron", self.error.getvalue())

    def test_pending_is_declared_separately_from_failed(self):
        self.fixture.write_text("estado/cuentas/00000002.tsv", "pending\t0\tfixture\t-\t-\n")
        plan = self.plan()
        self.assertEqual(plan["excluded_accounts"][0]["reason"], "backup-pending")

    def test_recovery_cannot_be_combined_with_mapped_only(self):
        with self.assertRaisesRegex(self.e.RestoreError, "mapped-only"):
            self.inspect(selected_accounts=["ana@example.test"])


if __name__ == "__main__":
    unittest.main()
