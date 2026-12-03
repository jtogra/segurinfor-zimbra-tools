# Creador y responsable técnico: Javier Togra; jtogra@segurinfor.net
# Empresa: Segurinfor CA; país: Ecuador
# SPDX-License-Identifier: MPL-2.0
import hashlib
import importlib.util
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "zimbra_mailbox_restore.py"
SPEC = importlib.util.spec_from_file_location("zimbra_mailbox_restore", MODULE_PATH)
restore = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restore)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def add_bytes(archive, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o600
    archive.addfile(info, io.BytesIO(data))


class BackupFixture:
    def __init__(self, base, backup_id="BK-20260920-001", scope="full", bad_tar=False, empty_account_id=None):
        self.root = Path(base) / backup_id
        self.backup_id = backup_id
        self.root.mkdir(parents=True)
        self.accounts = [
            ("00000001", "ana@example.test", "example.test", "YW5h"),
            ("00000002", "bob@example.test", "example.test", "Ym9i"),
            ("00000003", "carla@other.test", "other.test", "Y2FybGE"),
        ]
        manifest = {
            "schema_version": "2",
            "source_and_scope": {"backup_id": backup_id},
            "completed_at_utc": "2026-09-20T18:00:00Z",
            "authenticity": "signed",
            "accounts": 3,
            "successful": 3,
            "capture_status": "complete",
        }
        self.write_json("MANIFEST.json", manifest)
        cutoff = "2025-09-20T18:00:00Z" if scope == "last365" else ""
        config = {
            "backup_id": backup_id,
            "created_at_utc": "2026-09-20T17:00:00Z",
            "tool_version": "2.2.0-rc1",
            "artifact_format": "account-bundle-v1",
            "components": "messages",
            "source_profile": "zimbra-10.1-foss",
            "source_version": "Release 10.1.20.GA.4876.UBUNTU24_64 FOSS edition",
            "scope": scope,
            "cut_off_utc": cutoff,
            "protection": "plain",
        }
        self.write_text("RUN_CONFIG.tsv", "".join("{}\t{}\n".format(k, v) for k, v in config.items()))
        lines = ["\t".join(restore.INVENTORY_HEADER)]
        for account_id, account, domain, path_id in self.accounts:
            lines.append("\t".join([account_id, account, domain, "100", "active", path_id]))
            self.make_account(account_id, domain, path_id, scope,
                              bad_tar=bad_tar and account_id == "00000001",
                              empty=account_id == empty_account_id)
        self.write_text("inventario/cuentas.tsv", "\n".join(lines) + "\n")
        self.refresh_checksums()

    def write_text(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8", newline="\n")
        return path

    def write_json(self, relative, value):
        return self.write_text(relative, json.dumps(value, sort_keys=True) + "\n")

    def make_account(self, account_id, domain, path_id, scope, bad_tar=False, empty=False):
        inner = io.BytesIO()
        with tarfile.open(fileobj=inner, mode="w:gz") as archive:
            add_bytes(archive, "message.eml", b"From: test@example.test\n\nfixture\n")
        message_bytes = inner.getvalue()
        search_bytes = b"<SearchResponse/>"
        message_record = {
            "component": "messages", "path": "messages/messages.tgz", "format": "tgz",
            "status": "captured", "size": len(message_bytes),
            "sha256": hashlib.sha256(message_bytes).hexdigest(),
        }
        empty_bytes = b'{"evidence":"soap-search-zero-and-http-204","kind":"messages","schema_version":"1","status":"empty-verified"}\n'
        if empty:
            message_record = {
                "component": "messages", "path": "messages/EMPTY.json", "format": "empty-marker",
                "status": "empty-verified", "size": len(empty_bytes),
                "sha256": hashlib.sha256(empty_bytes).hexdigest(),
            }
        metadata = {
            "schema_version": "1",
            "tool_version": "2.2.0-rc1",
            "artifact_format": "account-bundle-v1",
            "components": ["messages"],
            "scope": scope,
            "capture_status": "complete",
            "artifacts": [{
                "component": "inventory", "path": "folders.xml", "format": "soap-xml",
                "status": "captured", "size": len(b"<folders/>"),
                "sha256": hashlib.sha256(b"<folders/>").hexdigest(),
            }, {
                "component": "messages", "path": "messages/search.xml", "format": "soap-xml",
                "status": "captured", "size": len(search_bytes),
                "sha256": hashlib.sha256(search_bytes).hexdigest(),
            }, message_record],
        }
        artifact = self.root / "dominios" / domain / "usuarios" / path_id / "cuenta.tgz"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(artifact, "w:gz") as archive:
            root_info = tarfile.TarInfo(".")
            root_info.type = tarfile.DIRTYPE
            root_info.mode = 0o700
            archive.addfile(root_info)
            add_bytes(archive, "./COMPONENTS.json", json.dumps(metadata).encode("utf-8"))
            add_bytes(archive, "./folders.xml", b"<folders/>")
            add_bytes(archive, "./messages/search.xml", search_bytes)
            if bad_tar:
                add_bytes(archive, "../escape", b"bad")
            elif empty:
                add_bytes(archive, "./messages/EMPTY.json", empty_bytes)
            else:
                add_bytes(archive, "./messages/messages.tgz", message_bytes)
        self.write_text(str(artifact.relative_to(self.root)) + ".sha256", digest(artifact) + "  cuenta.tgz\n")
        self.write_text("estado/cuentas/{}.tsv".format(account_id), "ok\tcomplete\t100\t0\tfixture\n")
        self.write_text("estado/cuentas/{}.ok".format(account_id), "ok\n")

    def fail_account(self, account_id):
        self.write_text("estado/cuentas/{}.tsv".format(account_id), "failed\tincomplete\t0\t1\tfixture\n")
        (self.root / "estado" / "cuentas" / (account_id + ".ok")).unlink()
        manifest = json.loads((self.root / "MANIFEST.json").read_text(encoding="utf-8"))
        manifest["successful"] = 2
        manifest["capture_status"] = "partial"
        self.write_json("MANIFEST.json", manifest)
        self.refresh_checksums()

    def refresh_checksums(self):
        checksum = self.root / "SHA256SUMS"
        if checksum.exists():
            checksum.unlink()
        files = sorted(path for path in self.root.rglob("*") if path.is_file())
        checksum.write_text("".join("{}  {}\n".format(digest(path), path.relative_to(self.root).as_posix()) for path in files), encoding="utf-8")


def target_profile():
    profile = {
        "os_id": "ubuntu", "os_version_id": "24.04.4", "architecture": "x86_64",
        "zimbra_version": "Release 10.1.20.GA.4876.UBUNTU24_64 FOSS edition",
        "hostname": "mail.example.test", "topology": "single-node", "role": "mailbox",
    }
    profile["profile_sha256"] = restore.sha256_bytes(restore.canonical_bytes(profile))
    return profile


def compatibility():
    return {
        "id": "COMP-002", "status": "approved-partial", "environment": "lab",
        "allowed_components": ["messages"], "collision_policy": "skip",
    }


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = BackupFixture(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def inspect(self):
        return restore.inspect_backup(self.fixture.root, self.fixture.backup_id)

    def test_inspect_accepts_nested_manifest_id_and_valid_bundle(self):
        result = self.inspect()
        self.assertEqual(self.fixture.backup_id, result["backup_id"])
        self.assertEqual(3, len(result["accounts"]))
        self.assertTrue(all(item["ok"] for item in result["account_status"].values()))

    def test_inspect_cli_writes_a_non_sensitive_report(self):
        output = Path(self.temp.name) / "inspect.json"
        code = restore.main(["inspect", "--backup-dir", str(self.fixture.root),
                             "--source-backup-id", self.fixture.backup_id, "--output", str(output)])
        self.assertEqual(0, code)
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual("valid", report["status"])
        self.assertNotIn("ana@example.test", output.read_text(encoding="utf-8"))

    def test_exact_backup_id_is_mandatory(self):
        with self.assertRaisesRegex(restore.RestoreError, "RUN_ID"):
            restore.inspect_backup(self.fixture.root, "BK-OTHER-001")

    def test_checksum_corruption_blocks_inspection(self):
        with (self.fixture.root / "RUN_CONFIG.tsv").open("a", encoding="utf-8") as handle:
            handle.write("tamper\tyes\n")
        with self.assertRaisesRegex(restore.RestoreError, "Checksum"):
            self.inspect()

    def test_unsafe_tar_path_is_rejected(self):
        self.temp.cleanup()
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = BackupFixture(self.temp.name, bad_tar=True)
        with self.assertRaisesRegex(restore.RestoreError, "Ruta relativa insegura"):
            self.inspect()

    def test_select_account_domain_and_ordered_file(self):
        backup = self.inspect()
        selected, selector = restore.select_accounts(backup, account="ana@example.test")
        self.assertEqual(["00000001"], [row["id"] for row in selected])
        self.assertEqual("account", selector["kind"])
        selected, _ = restore.select_accounts(backup, domain="example.test")
        self.assertEqual(["00000001", "00000002"], [row["id"] for row in selected])
        ordered = Path(self.temp.name) / "selection.tsv"
        ordered.write_text("order\taccount\n1\tbob@example.test\n2\tana@example.test\n", encoding="utf-8")
        selected, selector = restore.select_accounts(backup, accounts_file=ordered)
        self.assertEqual(["00000002", "00000001"], [row["id"] for row in selected])
        self.assertEqual(digest(ordered), selector["sha256"])

    def test_ordered_file_rejects_gaps_and_multiple_domains(self):
        backup = self.inspect()
        ordered = Path(self.temp.name) / "selection.tsv"
        ordered.write_text("order\taccount\n2\tana@example.test\n", encoding="utf-8")
        with self.assertRaisesRegex(restore.RestoreError, "Orden TSV"):
            restore.select_accounts(backup, accounts_file=ordered)
        ordered.write_text("order\taccount\n1\tana@example.test\n2\tcarla@other.test\n", encoding="utf-8")
        with self.assertRaisesRegex(restore.RestoreError, "único dominio"):
            restore.select_accounts(backup, accounts_file=ordered)

    def test_failed_selected_account_is_never_ignored(self):
        self.fixture.fail_account("00000002")
        backup = self.inspect()
        with self.assertRaisesRegex(restore.RestoreError, "no tiene estado recuperable"):
            restore.select_accounts(backup, domain="example.test")

    def test_arbitrary_last_n_days_is_blocked(self):
        backup = self.inspect()
        selected, selector = restore.select_accounts(backup, account="ana@example.test")
        with self.assertRaisesRegex(restore.RestoreError, "no puede derivar"):
            restore.build_plan(backup, target_profile(), compatibility(), selected, selector,
                               "last-n-days", 90, "none", "lab", 1, True)

    def test_authenticity_claim_does_not_replace_lab_exception(self):
        backup = self.inspect()
        selected, selector = restore.select_accounts(backup, account="ana@example.test")
        with self.assertRaisesRegex(restore.RestoreError, "criptográficamente"):
            restore.build_plan(backup, target_profile(), compatibility(), selected, selector,
                               "full", None, "none", "lab", 1)

    def test_last365_source_is_admitted_only_for_365_days(self):
        self.temp.cleanup()
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = BackupFixture(self.temp.name, scope="last365")
        backup = self.inspect()
        selected, selector = restore.select_accounts(backup, account="ana@example.test")
        plan = restore.build_plan(backup, target_profile(), compatibility(), selected, selector,
                                  "last-n-days", 365, "contacts", "lab", 1, True)
        self.assertEqual(365, plan["messages"]["temporal"]["days"])
        self.assertEqual("pending", plan["actions"][0]["status"])
        self.assertEqual("blocked", plan["actions"][1]["status"])

    def test_plan_hash_detects_tampering(self):
        backup = self.inspect()
        selected, selector = restore.select_accounts(backup, account="ana@example.test")
        plan = restore.build_plan(backup, target_profile(), compatibility(), selected, selector,
                                  "full", None, "none", "lab", 1, True)
        plan_path = Path(self.temp.name) / "plan.json"
        restore.atomic_json(plan_path, plan)
        loaded = restore.load_and_validate_plan(plan_path, plan["plan_sha256"])
        self.assertEqual(plan["plan_id"], loaded["plan_id"])
        plan["max_changes"] = 99
        restore.atomic_json(plan_path, plan)
        with self.assertRaisesRegex(restore.RestoreError, "hash"):
            restore.load_and_validate_plan(plan_path)

    def test_production_and_excess_scope_are_blocked(self):
        backup = self.inspect()
        selected, selector = restore.select_accounts(backup, account="ana@example.test")
        with self.assertRaisesRegex(restore.RestoreError, "laboratorio"):
            restore.build_plan(backup, target_profile(), compatibility(), selected, selector,
                               "full", None, "none", "production", 1, True)
        selected, selector = restore.select_accounts(backup, domain="example.test")
        with self.assertRaisesRegex(restore.RestoreError, "límite"):
            restore.build_plan(backup, target_profile(), compatibility(), selected, selector,
                               "full", None, "none", "lab", 1, True)

    def test_machine_compatibility_matches_only_exact_supported_profile(self):
        backup = self.inspect()
        matrix = restore.load_compatibility(ROOT / "config" / "restore" / "mailbox-compatibility-v1.json")
        record = restore.match_compatibility(backup, target_profile(), matrix)
        self.assertEqual("COMP-002", record["id"])
        changed = target_profile()
        changed["os_version_id"] = "22.04.5"
        with self.assertRaisesRegex(restore.RestoreError, "No existe"):
            restore.match_compatibility(backup, changed, matrix)

    def test_restore_command_is_argument_list_and_uses_skip(self):
        with mock.patch.object(restore, "zimbra_command", side_effect=lambda binary, *args: [binary] + list(args)):
            command = restore.restore_messages_command("ana@example.test", Path("/private/messages.tgz"))
        self.assertIsInstance(command, list)
        self.assertIn("//?fmt=tgz&resolve=skip", command)
        self.assertNotIn("shell=True", command)

    def test_extract_messages_verifies_inner_artifact(self):
        backup = self.inspect()
        artifact = backup["account_status"]["00000001"]["artifact"]
        with tempfile.TemporaryDirectory() as work:
            path = restore.extract_messages_bundle(Path(backup["root"]), artifact, Path(work))
            self.assertTrue(path.is_file())

    def test_empty_source_mailbox_is_a_verified_noop(self):
        self.temp.cleanup()
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = BackupFixture(self.temp.name, empty_account_id="00000001")
        backup = self.inspect()
        artifact = backup["account_status"]["00000001"]["artifact"]
        with tempfile.TemporaryDirectory() as work:
            self.assertIsNone(restore.extract_messages_bundle(Path(backup["root"]), artifact, Path(work)))

    def test_reconcile_preserves_blocked_and_verified_states(self):
        backup = self.inspect()
        selected, selector = restore.select_accounts(backup, account="ana@example.test")
        plan = restore.build_plan(backup, target_profile(), compatibility(), selected, selector,
                                  "full", None, "contacts", "lab", 1, True)
        journal = Path(self.temp.name) / "journal.jsonl"
        action = plan["actions"][0]
        restore.append_jsonl(journal, {"unit_id": restore.action_unit_id(plan, action), "status": "verified"})
        report = restore.reconcile_plan(plan, journal)
        self.assertEqual(1, report["summary"]["verified"])
        self.assertEqual(1, report["summary"]["blocked"])

    def test_journal_hash_chain_detects_tampering(self):
        journal = Path(self.temp.name) / "journal.jsonl"
        restore.append_jsonl(journal, {"unit_id": "unit-1", "status": "running"})
        restore.append_jsonl(journal, {"unit_id": "unit-1", "status": "verified"})
        content = journal.read_text(encoding="utf-8").replace('"verified"', '"failed"')
        journal.write_text(content, encoding="utf-8")
        with self.assertRaisesRegex(restore.RestoreError, "Cadena de integridad"):
            restore.read_journal(journal)


if __name__ == "__main__":
    unittest.main()
