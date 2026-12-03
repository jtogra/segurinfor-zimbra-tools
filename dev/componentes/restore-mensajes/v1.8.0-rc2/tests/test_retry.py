"""Regresión con journals reales y adaptadores simulados; nunca accede a Zimbra."""
import argparse
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import zimbra_mailbox_restore as e
import restore_operation as ops
import restore_retry as retry


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.journal = self.root / "journal.jsonl"
        self.plan = {"schema": e.PLAN_SCHEMA, "tool_version": "1.7.2-rc1", "plan_id": "RP-test",
                     "source": {"backup_id": "BK-test", "backup_root": str(self.root), "manifest_sha256": "a" * 64},
                     "collision_policy": "skip", "accounts": [], "actions": [],
                     "capacity": {"work_root": str(self.root)}}
        for i in range(3):
            self.plan["accounts"].append({"id": str(i), "account": "user%d@example.test" % i})
            self.plan["actions"].append({"account_id": str(i), "kind": "messages", "status": "pending",
                                         "artifact": "bundle%d.tgz" % i, "expected_sha256": "b" * 64})
        self.plan["plan_sha256"] = e.plan_hash(self.plan)
        self.plan_path = self.root / "plan.json"
        self.plan_path.write_text(json.dumps(self.plan), encoding="utf-8")
        self.pre = {"schema": e.REPORT_SCHEMA, "kind": "precheck", "status": "ready",
                    "plan_sha256": self.plan["plan_sha256"], "work_root": str(self.root)}
        self.pre["report_sha256"] = e.sha256_bytes(e.canonical_bytes(self.pre))
        self.pre_path = self.root / "precheck.json"
        self.pre_path.write_text(json.dumps(self.pre), encoding="utf-8")
        self.event(0, "running")
        self.event(1, "restored")
        self.original_plan = self.plan_path.read_bytes()
        self.original_pre = self.pre_path.read_bytes()
        self.original_journal = self.journal.read_bytes()
        self.args = argparse.Namespace(plan=str(self.plan_path), plan_sha256=self.plan["plan_sha256"],
            precheck_report=str(self.pre_path), journal=str(self.journal), account_id="0", account=None,
            apply=False, confirm_no_active_import=False, operator="operador-test", reason="ctrl-c",
            confirmation="FIX " + self.plan["plan_sha256"] + " 0")
        # Simular solo privilegios/locks y acceso al backup, conservando I/O y hashes reales.
        for patcher in (
            mock.patch.object(retry, "journal_path", return_value=self.journal),
            mock.patch.object(ops, "private_directory", side_effect=lambda engine, path: path),
            mock.patch.object(e, "exclusive_lock", side_effect=lambda path: contextlib.nullcontext()),
            mock.patch.object(e, "inspect_plan_backup", return_value={"manifest_sha256": "a" * 64}),
            mock.patch.object(e, "extract_messages_bundle", return_value=self.root / "messages.tgz"),
            mock.patch.object(retry, "assert_no_local_import"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        e.RETRY_OPTIONS = {}

    def event(self, index, status, **fields):
        action = self.plan["actions"][index]
        event = {"unit_id": e.action_unit_id(self.plan, action), "plan_sha256": self.plan["plan_sha256"],
                 "account_id": str(index), "kind": "messages", "status": status}
        event.update(fields)
        e.append_jsonl(self.journal, event)

    def apply(self):
        self.args.apply = True
        self.args.confirm_no_active_import = True
        return retry.fix_unit(e, self.args)

    def test_legacy_plan_and_precheck_unchanged(self):
        self.apply()
        self.assertEqual(e.load_and_validate_plan(self.plan_path), self.plan)
        self.assertEqual(e.load_precheck(self.pre_path, self.plan), self.pre)
        self.assertEqual(self.plan_path.read_bytes(), self.original_plan)
        self.assertEqual(self.pre_path.read_bytes(), self.original_pre)

    def test_previous_plan_versions_preserve_hashes_and_journal(self):
        versions = ("1.7.2-rc1", "1.7.4-rc1", "1.7.5-rc1", "1.7.6-rc1", "1.7.7-rc1", "1.8.0-rc1")
        for version in versions:
            with self.subTest(version=version):
                plan = dict(self.plan, tool_version=version)
                plan["plan_sha256"] = digest = e.plan_hash(plan)
                report = dict(self.pre, plan_sha256=digest)
                report.pop("report_sha256")
                report["report_sha256"] = e.sha256_bytes(e.canonical_bytes(report))
                plan_bytes = e.canonical_bytes(plan)
                precheck_bytes = e.canonical_bytes(report)
                self.plan_path.write_bytes(plan_bytes)
                self.pre_path.write_bytes(precheck_bytes)
                journal_path = self.root / (version + ".jsonl")
                action = plan["actions"][0]
                e.append_jsonl(journal_path, {"unit_id": e.action_unit_id(plan, action), "plan_sha256": digest,
                    "account_id": action["account_id"], "kind": "messages", "status": "running"})
                journal_bytes = journal_path.read_bytes()

                loaded = e.load_and_validate_plan(self.plan_path, digest)
                self.assertEqual(loaded, plan)
                self.assertEqual(e.load_precheck(self.pre_path, loaded), report)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(e.main(["status", "--plan", str(self.plan_path),
                        "--plan-sha256", digest, "--journal", str(journal_path)]), 0)
                self.assertEqual(json.loads(output.getvalue())["counts"]["running"], 1)
                self.assertEqual(self.plan_path.read_bytes(), plan_bytes)
                self.assertEqual(self.pre_path.read_bytes(), precheck_bytes)
                self.assertEqual(journal_path.read_bytes(), journal_bytes)

    def test_dry_run_never_changes_journal(self):
        self.assertEqual(retry.fix_unit(e, self.args)["status"], "dry-run")
        self.assertEqual(self.journal.read_bytes(), self.original_journal)

    def test_append_and_snapshot_and_idempotency(self):
        result = self.apply()
        self.assertEqual(Path(result["journal_snapshot"]).read_bytes(), self.original_journal)
        self.assertTrue(self.journal.read_bytes().startswith(self.original_journal))
        size = self.journal.stat().st_size
        self.assertEqual(self.apply()["status"], "already-pending")
        self.assertEqual(self.journal.stat().st_size, size)
        self.assertTrue(ops.journal_status(e, self.plan, self.journal)["resume_allowed"])

    def test_no_inactive_ack_blocks(self):
        self.args.apply = True
        with self.assertRaises(e.RestoreError):
            retry.fix_unit(e, self.args)
        self.assertEqual(self.journal.read_bytes(), self.original_journal)

    def test_wrong_confirmation_blocks(self):
        self.args.confirmation = "incorrecta"
        with self.assertRaises(e.RestoreError):
            self.apply()

    def test_completed_unit_blocks(self):
        self.args.account_id = "1"
        with self.assertRaises(e.RestoreError):
            retry.fix_unit(e, self.args)

    def test_unknown_unit_blocks(self):
        self.args.account_id = "77"
        with self.assertRaises(e.RestoreError):
            retry.fix_unit(e, self.args)

    def test_verification_failure_blocks(self):
        self.event(0, "failed", verification="message-search-and-folder-query")
        with self.assertRaises(e.RestoreError):
            self.apply()

    def test_artifact_error_does_not_change_journal(self):
        with mock.patch.object(e, "extract_messages_bundle", side_effect=e.RestoreError("SHA incorrecto")):
            with self.assertRaises(e.RestoreError):
                self.apply()
        self.assertEqual(self.journal.read_bytes(), self.original_journal)

    def test_backup_change_blocks(self):
        with mock.patch.object(e, "inspect_plan_backup", return_value={"manifest_sha256": "otro"}):
            with self.assertRaises(e.RestoreError):
                self.apply()

    def test_truncated_journal_blocks(self):
        self.journal.write_bytes(self.original_journal[:-1])
        with self.assertRaises(e.RestoreError):
            retry.fix_unit(e, self.args)

    def test_tampered_journal_blocks(self):
        self.journal.write_bytes(self.original_journal.replace(b'running', b'pending'))
        with self.assertRaises(e.RestoreError):
            retry.fix_unit(e, self.args)

    def test_unauthorized_pending_blocks(self):
        self.event(0, "pending")
        with self.assertRaises(e.RestoreError):
            ops.journal_status(e, self.plan, self.journal)

    def test_reconcile_preserves_running(self):
        report = e.reconcile_plan(self.plan, self.journal)
        self.assertEqual(report["summary"]["running"], 1)
        self.assertEqual(report["units"][0]["status"], "running")

    def test_default_resume_blocks_uncertain(self):
        self.assertFalse(retry.selection_can_run(e, self.plan, self.journal, {}))

    def test_defer_allows_pending(self):
        options = {"defer_uncertain": True}
        self.assertTrue(retry.selection_can_run(e, self.plan, self.journal, options))
        e.RETRY_OPTIONS = options
        states = e.read_journal(self.journal)
        self.assertTrue(retry.defer_action(e, self.plan, self.plan["actions"][0], states))
        self.assertFalse(retry.defer_action(e, self.plan, self.plan["actions"][2], states))

    def test_account_limits_execution(self):
        options = {"account": "user2@example.test"}
        retry.validate_selection(e, self.plan, options)
        self.assertTrue(retry.selection_can_run(e, self.plan, self.journal, options))
        e.RETRY_OPTIONS = options
        with mock.patch.object(e, "capacity_guard", create=True), mock.patch.object(e, "mailbox_temp_root", return_value=self.root), \
             mock.patch.object(e, "grant_private_zimbra_access"), \
             mock.patch.object(e, "zimbra_command", side_effect=lambda *args: list(args)), \
             mock.patch.object(e, "run_command", return_value=argparse.Namespace(returncode=0)) as command:
            result = e._execute_restore_actions(self.plan, self.journal, 1, self.root)
        self.assertEqual(command.call_count, 1)
        self.assertIn("user2@example.test", command.call_args.args[0])
        self.assertEqual(e.read_journal(self.journal)[e.action_unit_id(self.plan, self.plan["actions"][0])]["status"], "running")
        self.assertGreater(result["pending"], 0)

    def test_invalid_account_selection(self):
        with self.assertRaises(e.RestoreError):
            retry.validate_selection(e, self.plan, {"account": "absent@example.test"})

    def test_defer_executes_only_never_started(self):
        e.RETRY_OPTIONS = {"defer_uncertain": True}
        with mock.patch.object(e, "capacity_guard", create=True), \
             mock.patch.object(e, "mailbox_temp_root", return_value=self.root), \
             mock.patch.object(e, "grant_private_zimbra_access"), \
             mock.patch.object(e, "zimbra_command", side_effect=lambda *args: list(args)), \
             mock.patch.object(e, "run_command", return_value=argparse.Namespace(returncode=0)) as command:
            result = e._execute_restore_actions(self.plan, self.journal, 1, self.root)
        self.assertEqual(command.call_count, 1)
        self.assertIn("user2@example.test", command.call_args.args[0])
        self.assertEqual(len(result["deferred_units"]), 1)
        self.assertEqual(result["pending"], 1)

    def test_failed_import_can_be_authorized(self):
        self.event(0, "failed", error="timeout")
        self.assertEqual(self.apply()["status"], "pending")

    def test_active_import_blocks_without_event(self):
        with mock.patch.object(retry, "assert_no_local_import", side_effect=e.RestoreError("activo")):
            with self.assertRaises(e.RestoreError):
                self.apply()
        self.assertEqual(self.journal.read_bytes(), self.original_journal)

    def test_lock_failure_blocks_without_event(self):
        with mock.patch.object(e, "exclusive_lock", side_effect=e.RestoreError("ocupado")):
            with self.assertRaises(e.RestoreError):
                self.apply()
        self.assertEqual(self.journal.read_bytes(), self.original_journal)

    def test_interrupted_validation_does_not_authorize_retry(self):
        with mock.patch.object(e, "extract_messages_bundle", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.apply()
        self.assertEqual(self.journal.read_bytes(), self.original_journal)

    def test_invalid_plan_hash_blocks(self):
        self.args.plan_sha256 = "0" * 64
        with self.assertRaises(e.RestoreError):
            self.apply()

    def test_wrong_precheck_blocks(self):
        self.pre["plan_sha256"] = "0" * 64
        self.pre_path.write_text(json.dumps(self.pre), encoding="utf-8")
        with self.assertRaises(e.RestoreError):
            self.apply()

    def test_cli_passes_selection_without_rewriting_arguments(self):
        # Probar parser real de resume: flags nuevos no llegan al parser legacy.
        self.plan["target"] = {"hostname": "mail.example.test"}
        self.plan["messages"] = {"mode": "full"}
        self.plan["capacity"]["compatibility_path"] = "/fixture/matrix.json"
        captured = {}
        def install(engine, options):
            captured.update(options)
            return {}
        argv = ["resume", "--plan", str(self.plan_path), "--plan-sha256", self.plan["plan_sha256"],
                "--precheck-report", str(self.pre_path), "--journal", str(self.journal),
                "--account", "user2@example.test", "--defer-uncertain"]
        with mock.patch.object(e, "load_and_validate_plan", return_value=self.plan), \
             mock.patch.object(ops, "install_hooks", side_effect=install), \
             mock.patch.object(e, "legacy_main", return_value=0) as legacy:
            self.assertEqual(ops.main(e, argv), 0)
        self.assertEqual(captured["account"], "user2@example.test")
        self.assertTrue(captured["defer_uncertain"])
        self.assertEqual(legacy.call_args.args[0][0], "restore")
        self.assertNotIn("--account", legacy.call_args.args[0])
        self.assertEqual(self.plan_path.read_bytes(), self.original_plan)

    def test_unsupported_plan_rejected(self):
        self.plan["tool_version"] = "1.6.1"
        self.plan["plan_sha256"] = e.plan_hash(self.plan)
        self.plan_path.write_text(json.dumps(self.plan), encoding="utf-8")
        with self.assertRaises(e.RestoreError):
            e.load_and_validate_plan(self.plan_path)


if __name__ == "__main__":
    unittest.main()
