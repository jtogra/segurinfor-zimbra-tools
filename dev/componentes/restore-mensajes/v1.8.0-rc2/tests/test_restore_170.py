"""Pruebas 1.7 con datos ficticios y adaptadores simulados; no accede a Zimbra."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RELEASE_HOME = Path(__file__).resolve().parents[1]
HOME = (RELEASE_HOME if (RELEASE_HOME / "restore_capacity.py").is_file() else
        Path(__file__).resolve().parents[2] / "componentes/restore-mensajes/v1.7.2-rc1")
sys.path.insert(0, str(HOME))
import restore_capacity as cap
import restore_operation as ops

fixture_spec = importlib.util.spec_from_file_location("contracts170", Path(__file__).parent / "fixtures_contracts.py")
contracts = importlib.util.module_from_spec(fixture_spec)
fixture_spec.loader.exec_module(contracts)


def engine():
    """Crear módulo independiente para evitar contaminación entre hooks de pruebas."""
    spec = importlib.util.spec_from_file_location("candidate170", HOME / "zimbra_mailbox_restore.py")
    result = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = result
    spec.loader.exec_module(result)
    return result


def tgz(entries):
    """Construir TGZ ficticio en memoria."""
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name, data in entries:
            item = tarfile.TarInfo(name)
            item.size = len(data)
            archive.addfile(item, io.BytesIO(data))
    return output.getvalue()


class CapacityTests(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent if os.name == "nt" else None)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def probe(self, path):
        """Simular partición compartida con espacio/inodos amplios."""
        return dict(device="1", mount="/opt", block=4096, free_bytes=10**12, free_inodes=10**8)

    def evaluate(self, probe=None, margin=30):
        return cap.evaluate({"a": {"sizes": [5000, 1], "temporary_bytes": 100}},
            {"messages": ["/opt/store", "/opt/store2"], "index": ["/opt/index"], "database": ["/opt/db"]},
            "/opt/work", "/tmp", "/opt/reports", margin, probe or self.probe)

    def test_shared_partition_grouping_and_margin(self):
        report = self.evaluate()
        self.assertEqual(report["status"], "sufficient")
        self.assertEqual(len(report["filesystems"]), 1)
        fs = report["filesystems"][0]
        self.assertEqual(fs["roles"]["messages"], 12288)
        self.assertEqual(fs["required_bytes"], (fs["estimated_bytes"] * 130 + 99) // 100)

    def test_separate_filesystems(self):
        def probe(path):
            value = self.probe(path)
            value["device"] = "2" if str(path) == "/tmp" else "1"
            return value
        self.assertEqual(len(self.evaluate(probe)["filesystems"]), 2)

    def test_space_and_inode_shortage(self):
        for key in ("free_bytes", "free_inodes"):
            def probe(path):
                value = self.probe(path)
                value[key] = 0
                return value
            report = self.evaluate(probe)
            self.assertEqual(report["status"], "blocked")
            with self.assertRaisesRegex(self.e.RestoreError, "ESPACIO INSUFICIENTE"):
                cap.assert_sufficient(self.e, report)

    def test_unknown_inodes_block(self):
        def probe(path):
            value = self.probe(path)
            value["free_inodes"] = None
            return value
        self.assertEqual(self.evaluate(probe)["status"], "blocked")

    def test_margin_cannot_be_reduced(self):
        for margin in (0, 29, -1, 30.1, 1001):
            with self.assertRaises(ValueError):
                self.evaluate(margin=margin)

    def test_backslash_is_literal_in_rest_names(self):
        path = self.root / "messages.tgz"
        path.write_bytes(tgz([(r"Inbox/uno\dos/message.eml", b"abc")]))
        self.assertEqual(cap.measure_artifact(self.e, path, legacy=True)["expanded_bytes"], 3)

    def test_nested_uncompressed_size_not_compressed_guess(self):
        path = self.root / "account.tgz"
        path.write_bytes(tgz([("./messages/messages.tgz", tgz([("Inbox/1.eml", b"x" * 200000)]))]))
        result = cap.measure_artifact(self.e, path)
        self.assertEqual(result["expanded_bytes"], 200000)
        self.assertLess(result["temporary_bytes"], 200000)

    def test_legacy_and_empty(self):
        path = self.root / "messages.tgz"
        path.write_bytes(tgz([("Inbox/1.eml", b"abc")]))
        result = cap.measure_artifact(self.e, path, legacy=True, block_sizes=(4096, 8192))
        self.assertEqual((result["expanded_bytes"], result["files"], result["rounded_bytes"]),
                         (3, 1, {"4096": 4096, "8192": 8192}))
        path.write_bytes(tgz([("messages/EMPTY.json", b"{}")]))
        self.assertEqual(cap.measure_artifact(self.e, path)["files"], 0)

    def test_tar_traversal_and_corruption(self):
        path = self.root / "bad.tgz"
        for data in (b"invalid", tgz([("../escape", b"a")])):
            path.write_bytes(data)
            with self.assertRaises(self.e.RestoreError):
                cap.measure_artifact(self.e, path, legacy=True)

    def test_gpg_stream_peak_includes_decrypted_bundle(self):
        path = self.root / "account.tgz.gpg"
        path.write_bytes(b"ciphertext-fixture")
        outer = tgz([("messages/messages.tgz", tgz([("Inbox/1", b"abc")]))])
        @contextlib.contextmanager
        def stream(*args):
            yield io.BytesIO(outer)
        with mock.patch.object(cap, "artifact_stream", stream):
            result = cap.measure_artifact(self.e, path)
        self.assertEqual(result["expanded_bytes"], 3)
        self.assertGreater(result["temporary_bytes"], len(outer))

    def test_gpg_failure_is_not_sufficient(self):
        path = self.root / "account.gpg"
        path.write_bytes(b"not-encrypted")
        with mock.patch.object(cap.subprocess, "Popen", side_effect=OSError("missing")):
            with self.assertRaisesRegex(self.e.RestoreError, "indeterminada"):
                cap.measure_artifact(self.e, path)

    def test_summary_matches_legacy_capacity_for_mixed_blocks_and_pending_subsets(self):
        legacy = {"a": {"sizes": [1, 4097, 0], "temporary_bytes": 80},
                  "b": {"sizes": [9300], "temporary_bytes": 120},
                  "empty": {"sizes": [], "temporary_bytes": 0}}
        summaries = {"a": {"expanded_bytes": 4098, "files": 3, "temporary_bytes": 80,
                           "rounded_bytes": {"4096": 12288, "8192": 16384}},
                     "b": {"expanded_bytes": 9300, "files": 1, "temporary_bytes": 120,
                           "rounded_bytes": {"4096": 12288, "8192": 16384}},
                     "empty": cap.empty_measurement((4096, 8192))}

        def probe(path):
            block = 8192 if path == "/index" else 4096
            return dict(self.probe(path), device=str(block), block=block)

        args = ({"messages": ["/mail"], "index": ["/index"], "database": ["/db"]},
                "/work", "/tmp", "/reports", 30, probe)
        for keys in (("a", "b", "empty"), ("a", "empty"), ("empty",), ()):
            with self.subTest(pending=keys):
                expected = cap.evaluate({key: legacy[key] for key in keys}, *args)
                self.assertEqual(cap.evaluate({key: summaries[key] for key in keys}, *args), expected)
        with self.assertRaisesRegex(cap.CapacityMeasurementError, "tamaño de bloque nuevo"):
            cap.evaluate({"b": cap.normalize_measurement(legacy["b"], [4096])}, *args)

    def test_capacity_scan_beyond_old_mailbox_limits_keeps_one_summary(self):
        from itertools import repeat
        member = tarfile.TarInfo("Inbox/ficticio.eml")
        member.size = 4 * 1024 ** 4 + 1
        count = 2_000_001
        member_path = cap.PurePosixPath(member.name)
        with mock.patch.object(cap, "stream_members", return_value=repeat(member, count)), \
             mock.patch.object(cap, "PurePosixPath", new=lambda _: member_path):
            summary = cap.scan_messages(self.e, io.BytesIO(tgz([])), (4096,))
        self.assertEqual(summary["files"], count)
        self.assertEqual(summary["expanded_bytes"], member.size * count)
        self.assertLess(len(json.dumps(summary)), 200)

    @unittest.skipUnless(os.name == "posix", "Rutas de volúmenes Linux")
    def test_volume_discovery_parser(self):
        output = "Volume id: 1\n type: primaryMessage\n path: /srv/mail\n-\nVolume id: 2\n type: index\n path: /srv/index\n"
        with mock.patch.object(self.e, "run_command", return_value=subprocess.CompletedProcess([], 0, output, "")), \
             mock.patch.object(self.e, "zimbra_command", return_value=["fake-zmvolume"]), \
             mock.patch.object(Path, "is_dir", return_value=True):
            self.assertEqual(cap.discover_volumes(self.e)["messages"], ["/srv/mail"])

    def test_unknown_volume_output_blocks(self):
        with mock.patch.object(self.e, "run_command", return_value=subprocess.CompletedProcess([], 0, "unrecognized", "")), \
             mock.patch.object(self.e, "zimbra_command", return_value=["fake-zmvolume"]):
            with self.assertRaises(self.e.RestoreError):
                cap.discover_volumes(self.e)

    def test_real_linux_statvfs(self):
        if not hasattr(os, "statvfs"):
            self.skipTest("statvfs disponible en Linux; requiere ensayo POSIX")
        self.assertGreater(cap.filesystem(self.root)["free_bytes"], 0)


class OperationTests(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent if os.name == "nt" else None)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.plan = {"plan_id": "RP-test", "plan_sha256": "a" * 64,
                     "source": {"backup_id": "BK-test"}, "collision_policy": "skip",
                     "accounts": [{"id": "1", "account": "ana@example.test", "target_account": "dest@example.test"}],
                     "actions": [{"account_id": "1", "kind": "messages", "status": "pending"}]}
        self.journal = self.root / "journal.jsonl"

    def event(self, status, **changes):
        value = {"unit_id": self.e.action_unit_id(self.plan, self.plan["actions"][0]),
                 "plan_sha256": self.plan["plan_sha256"], "account_id": "1", "kind": "messages", "status": status}
        value.update(changes)
        self.e.append_jsonl(self.journal, value)

    def test_pending_and_completed_resume(self):
        self.assertEqual(ops.journal_status(self.e, self.plan, self.journal)["counts"]["pending"], 1)
        self.event("restored")
        report = ops.journal_status(self.e, self.plan, self.journal)
        self.assertTrue(report["resume_allowed"])
        self.assertTrue(report["complete"])

    def test_running_and_failed_block_resume(self):
        for state in ("running", "failed"):
            self.event(state)
            self.assertFalse(ops.journal_status(self.e, self.plan, self.journal)["resume_allowed"])

    def test_alien_or_unknown_journal_rejected(self):
        self.event("restored", plan_sha256="b" * 64)
        with self.assertRaises(self.e.RestoreError):
            ops.journal_status(self.e, self.plan, self.journal)

    def test_blocked_components_are_not_complete(self):
        self.plan["actions"].append({"account_id": "1", "kind": "contacts", "status": "blocked"})
        self.event("restored")
        status = ops.journal_status(self.e, self.plan, self.journal)
        self.assertEqual(status["counts"]["blocked"], 1)
        self.assertFalse(status["complete"])

    def test_truncated_and_corrupt_journal_rejected(self):
        self.event("running")
        data = self.journal.read_bytes()
        for bad in (data[:-1], data.replace(b"running", b"unknown")):
            self.journal.write_bytes(bad)
            with self.assertRaises(self.e.RestoreError):
                ops.journal_status(self.e, self.plan, self.journal)

    def test_version_and_help_separate_processes(self):
        for args in (["--version"], ["plan", "--help"], ["resume", "--help"]):
            result = subprocess.run([sys.executable, str(HOME / "zimbra_mailbox_restore.py"), *args],
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_evidence_not_overwritten(self):
        output = self.root / "inspect.json"
        output.write_text("preserve", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            code = self.e.main(["inspect", "--backup-dir", str(self.root), "--source-backup-id", "BK-test",
                                "--output", str(output)])
        self.assertEqual(code, 2)
        self.assertEqual(output.read_text(), "preserve")

    def test_persistent_descriptor_two_loads(self):
        if not hasattr(os, "geteuid"):
            self.skipTest("Permisos POSIX requieren Linux")
        self.root.chmod(0o700)
        backup = self.root / "BK-test"
        backup.mkdir()
        descriptor = self.root / "R001/operation.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ops.initialize(self.e, ["--operation", str(descriptor), "--backup-dir", str(backup),
                "--source-backup-id", "BK-test"]), 0)
        self.assertEqual(ops.load_operation(self.e, descriptor), ops.load_operation(self.e, descriptor))
        with self.assertRaises(self.e.RestoreError):
            ops.initialize(self.e, ["--operation", str(descriptor), "--backup-dir", str(backup), "--source-backup-id", "BK-test"])


class ContractRegression(contracts.ContractTests):
    """Contratos originales de selección/integridad/estados contra el nuevo motor."""
    def setUp(self):
        self.e = engine()
        binding = mock.patch.object(contracts, "r", self.e)
        binding.start()
        self.addCleanup(binding.stop)
        super().setUp()


class PlanPreflightTests(unittest.TestCase):
    """Prueba la CLI de planificación con Zimbra simulado y un respaldo ficticio real."""

    def setUp(self):
        self.e = engine()
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        root = Path(workspace.name)
        fixture = self.fixture = contracts.base.BackupFixture(root)
        self.plan_path = root / "plan.json"
        self.args = ("plan", "--backup-dir", str(fixture.root), "--source-backup-id", fixture.backup_id,
                     "--environment", "lab", "--work-root", str(root), "--output", str(self.plan_path),
                     "--compatibility", str(HOME / "config/restore/mailbox-compatibility-v1.json"))
        self.target = contracts.base.target_profile()
        for patch in (mock.patch.object(self.e, "detect_target_profile", return_value=self.target),
                      mock.patch.object(self.e, "match_compatibility", return_value=contracts.base.compatibility())):
            patch.start()
            self.addCleanup(patch.stop)

    def run_plan(self, *options):
        self.error = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(self.error):
            return self.e.legacy_main([*self.args, *options])

    def test_rejects_configuration_before_reading_artifacts(self):
        with mock.patch.object(self.e, "parse_checksums", side_effect=AssertionError("Leyó el catálogo")):
            for options, diagnostic in (
                (("--account", "ana@example.test", "--messages", "full"), "autenticidad"),
                (("--account", "ana@example.test", "--messages", "last-n-days", "--days", "7"), "alcance temporal"),
                (("--account", "ausente@example.test", "--messages", "full"), "no existe en el respaldo"),
                (("--domain", "example.test", "--messages", "full"), "límite de cambios"),
            ):
                with self.subTest(options=options):
                    flags = () if diagnostic == "autenticidad" else ("--accept-unsigned-backup-lab",)
                    self.assertEqual(self.run_plan(*options, *flags), 2)
                    self.assertIn(diagnostic, self.error.getvalue())
            self.e.match_compatibility.side_effect = self.e.RestoreError("No existe una fila de compatibilidad exacta y admisible")
            self.assertEqual(self.run_plan("--account", "ana@example.test", "--messages", "full",
                                           "--accept-unsigned-backup-lab"), 2)
            self.assertIn("fila de compatibilidad", self.error.getvalue())
        self.assertFalse(self.plan_path.exists())

    def test_verifies_artifacts_and_rejects_target_drift_before_publication(self):
        self.e.detect_target_profile.side_effect = [self.target, dict(self.target, hostname="otro.example.test")]
        options = ("--account", "ana@example.test", "--messages", "full", "--accept-unsigned-backup-lab")
        with mock.patch.object(self.e, "parse_checksums", wraps=self.e.parse_checksums) as checksums:
            self.assertEqual(self.run_plan(*options), 2)
            self.assertTrue(checksums.call_args.kwargs["verify_files"])
        self.assertIn("cambió durante la planificación", self.error.getvalue())
        self.assertFalse(self.plan_path.exists())
        self.e.detect_target_profile.side_effect = None
        self.assertEqual(self.run_plan(*options), 0, self.error.getvalue())
        self.assertEqual(self.e.load_and_validate_plan(self.plan_path)["plan_status"], "ready")
        previous_plan = self.e.read_json(self.plan_path)
        previous_plan["tool_version"] = "1.7.5-rc1"
        previous_plan["plan_sha256"] = self.e.plan_hash(previous_plan)
        self.e.atomic_json(self.plan_path, previous_plan)
        self.assertEqual(self.e.load_and_validate_plan(self.plan_path), previous_plan)

    def test_loads_intact_legacy_plan_larger_than_previous_limit(self):
        self.assertEqual(self.run_plan("--account", "ana@example.test", "--messages", "full",
                                       "--accept-unsigned-backup-lab"), 0, self.error.getvalue())
        plan = self.e.load_and_validate_plan(self.plan_path)
        plan["tool_version"] = "1.7.5-rc1"
        plan["capacity"] = {"measures": {"00000001": {"sizes": [123456789] * 1_000_000,
                                                    "temporary_bytes": 1}}}
        plan["plan_sha256"] = self.e.plan_hash(plan)
        self.assertGreater(len(self.e.canonical_bytes(plan)), 8 * 1024 * 1024)
        self.e.atomic_json(self.plan_path, plan)
        self.assertGreater(self.plan_path.stat().st_size, 16 * 1024 * 1024)
        self.assertEqual(self.e.load_and_validate_plan(self.plan_path, plan["plan_sha256"]), plan)

    @unittest.skipUnless(os.name == "posix", "Los motores históricos requieren permisos POSIX")
    def test_reads_files_emitted_by_previous_release_sources(self):
        versions = ("1.7.2-rc1", "1.7.4-rc1", "1.7.5-rc1", "1.7.6-rc1", "1.7.7-rc1", "1.8.0-rc1")
        if not all((HOME.parent / ("v" + version) / "zimbra_mailbox_restore.py").is_file() for version in versions):
            self.skipTest("Se requieren las fuentes de las versiones anteriores junto a la candidata")
        # Ejecutar cada motor con sus propios auxiliares. Los datos y el destino son ficticios.
        script = """
import json, sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import restore_operation as ops
import zimbra_mailbox_restore as engine

root, backup, backup_id = sys.argv[1:4]
target, profile = map(json.loads, sys.argv[4:])
root = Path(root)
matrix = str(Path('config/restore/mailbox-compatibility-v1.json').resolve())
descriptor = root / 'run' / 'operation.json'
ops.initialize(engine, ['--operation', str(descriptor), '--backup-dir', backup,
                       '--source-backup-id', backup_id, '--compatibility', matrix])
plan_path = root / 'plan.json'
with patch.object(engine, 'detect_target_profile', return_value=target), \\
     patch.object(engine, 'match_compatibility', return_value=profile), \\
     patch.object(engine, 'zimbra_account_precheck'), \\
     patch.object(engine, 'mailbox_temp_root', return_value=root), \\
     patch.object(engine.shutil, 'disk_usage', return_value=SimpleNamespace(free=10**12)):
    code = engine.legacy_main(['plan', '--backup-dir', backup, '--source-backup-id', backup_id,
        '--account', 'ana@example.test', '--messages', 'full', '--environment', 'lab',
        '--work-root', str(root), '--output', str(plan_path), '--compatibility', matrix,
        '--accept-unsigned-backup-lab'])
    if code:
        sys.exit(code)
    plan = engine.load_and_validate_plan(plan_path)
    report = engine.precheck_plan(plan, 'CKPT-test', 'tester', 'WIN-test', matrix, str(root))
engine.atomic_json(root / 'precheck.json', report)
action = plan['actions'][0]
engine.append_jsonl(root / 'journal.jsonl', {'unit_id': engine.action_unit_id(plan, action),
    'plan_sha256': plan['plan_sha256'], 'account_id': action['account_id'], 'kind': 'messages', 'status': 'running'})
"""
        for version in versions:
            with self.subTest(version=version):
                root = self.plan_path.parent / version
                root.mkdir(mode=0o700)
                result = subprocess.run([sys.executable, "-B", "-c", script, str(root), str(self.fixture.root),
                    self.fixture.backup_id, json.dumps(self.target), json.dumps(contracts.base.compatibility())],
                    cwd=HOME.parent / ("v" + version), capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                plan_path, precheck, journal, descriptor = (root / name for name in (
                    "plan.json", "precheck.json", "journal.jsonl", "run/operation.json"))
                paths = (plan_path, precheck, journal, descriptor)
                original = [path.read_bytes() for path in paths]
                plan = self.e.load_and_validate_plan(plan_path)
                self.assertEqual(plan["tool_version"], version)
                self.e.load_precheck(precheck, plan)
                self.e.inspect_plan_backup(plan)
                self.assertEqual(ops.load_operation(self.e, descriptor)["tool_version"], version)
                self.assertEqual(ops.journal_status(self.e, plan, journal)["counts"]["running"], 1)
                self.assertEqual([path.read_bytes() for path in paths], original)

    def test_reuses_plan_metadata_and_rejects_replaced_artifact_and_sidecar(self):
        self.assertEqual(self.run_plan("--account", "ana@example.test", "--messages", "full",
                                       "--accept-unsigned-backup-lab"), 0, self.error.getvalue())
        plan = self.e.load_and_validate_plan(self.plan_path)
        with mock.patch.object(self.e, "sha256_file", wraps=self.e.sha256_file) as checksums:
            self.e.inspect_plan_backup(plan)
        self.assertTrue(checksums.call_args_list)
        self.assertFalse(any(call.args[0].suffix in {".tgz", ".gpg"} for call in checksums.call_args_list))

        root = Path(plan["source"]["backup_root"])
        action = plan["actions"][0]
        artifact = root / action["artifact"]
        payload = b"paquete reemplazado"
        artifact.write_bytes(payload)
        artifact.with_name(artifact.name + ".sha256").write_text(
            self.e.sha256_bytes(payload) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(self.e.RestoreError, "Checksum lateral incorrecto"):
            self.e.extract_messages_bundle(root, action["artifact"], self.plan_path.parent,
                                           plan["source"], expected_sha256=action["expected_sha256"])
        with self.assertRaisesRegex(self.e.RestoreError, "sidecar no coincide"):
            self.e.inspect_plan_backup(plan)

    def test_rejects_inexact_or_missing_confirmation_before_execution_controls(self):
        self.assertEqual(self.run_plan("--account", "ana@example.test", "--messages", "full",
                                       "--accept-unsigned-backup-lab"), 0, self.error.getvalue())
        plan = self.e.load_and_validate_plan(self.plan_path)
        report = {"schema": self.e.REPORT_SCHEMA, "kind": "precheck", "status": "ready",
                  "plan_sha256": plan["plan_sha256"]}
        report["report_sha256"] = self.e.sha256_bytes(self.e.canonical_bytes(report))
        precheck = self.plan_path.with_name("precheck.json")
        self.e.atomic_json(precheck, report)
        args = ["restore", "--plan", str(self.plan_path), "--plan-sha256", plan["plan_sha256"],
                "--precheck-report", str(precheck), "--journal", str(precheck.with_name("journal.jsonl"))]
        expected = "RESTAURAR " + plan["plan_sha256"]
        with mock.patch.object(self.e, "execute_restore", return_value={"failed": 0, "pending": 0}) as restore, \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as error:
            self.assertEqual(self.e.legacy_main([*args, "--confirmation", expected + " "]), 2)
            self.assertIn("Confirmación inválida", error.getvalue())
            with mock.patch("builtins.input", side_effect=EOFError):
                self.assertEqual(self.e.legacy_main(args), 2)
            self.assertIn("No se recibió la confirmación", error.getvalue())
            restore.assert_not_called()
            with mock.patch("builtins.input", return_value=expected):
                self.assertEqual(self.e.legacy_main(args), 0)
            self.assertEqual(restore.call_args.args[3], expected)

    def test_public_plan_writes_compact_measurements_and_rejects_changed_block(self):
        volumes = {"messages": ["/mail"], "index": ["/index"], "database": ["/db"]}
        fs = {"device": "1", "mount": "/", "free_bytes": 10**12, "free_inodes": 10**8, "block": 4096}
        with mock.patch.object(ops, "private_directory", side_effect=lambda _, p: Path(p).resolve()), \
             mock.patch.object(self.e, "exclusive_lock", side_effect=lambda _: contextlib.nullcontext()), \
             mock.patch.object(self.e, "mailbox_temp_root", return_value=Path("/tmp")), \
             mock.patch.object(cap, "filesystem", return_value=fs), \
             mock.patch.object(cap, "discover_volumes", return_value=volumes), \
             mock.patch.object(self.e, "precheck_plan", return_value={}) as original_precheck, \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.e.main([*self.args, "--account", "ana@example.test", "--messages", "full",
                                          "--accept-unsigned-backup-lab"]), 0)
            plan = self.e.load_and_validate_plan(self.plan_path)
            self.assertEqual(plan["plan_status"], "ready")
            item = plan["capacity"]["measures"]["00000001"]
            self.assertEqual(set(item), {"expanded_bytes", "files", "temporary_bytes", "rounded_bytes"})
            precheck = self.plan_path.with_name("precheck.json")
            args = ["precheck", "--plan", str(self.plan_path), "--plan-sha256", plan["plan_sha256"],
                    "--work-root", plan["capacity"]["work_root"], "--checkpoint-id", "CKPT-test",
                    "--approver", "tester", "--window-id", "WIN-test", "--output", str(precheck),
                    "--compatibility", self.args[-1]]
            self.assertEqual(self.e.main(args), 0)
            original_precheck.assert_called_once()
            args[args.index(str(precheck))] = str(precheck.with_name("precheck-new.json"))
            with mock.patch.object(cap, "filesystem", return_value=dict(fs, block=8192)):
                self.assertEqual(self.e.main(args), 2)
            original_precheck.assert_called_once()


@unittest.skipUnless(os.name == "posix", "Pipeline/bloqueos requieren Linux")
class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.e = engine()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.fixture = contracts.base.BackupFixture(self.root)
        self.volumes = {key: [str(self.root / key)] for key in ("messages", "index", "database")}
        for paths in self.volumes.values():
            Path(paths[0]).mkdir(mode=0o700)
        (self.root / "locks").mkdir(mode=0o700)
        (self.root / "tmp").mkdir(mode=0o700)
        self.op = self.root / "R001/operation.json"
        self.calls = []
        def command(argv, **kwargs):
            self.calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        patches = [mock.patch.object(self.e, "detect_target_profile", return_value=contracts.base.target_profile()),
                   mock.patch.object(self.e, "match_compatibility", return_value=contracts.base.compatibility()),
                   mock.patch.object(self.e, "run_command", side_effect=command),
                   mock.patch.object(self.e, "zimbra_command", side_effect=lambda binary, *args: [binary, *args]),
                   mock.patch.object(self.e, "grant_private_zimbra_access"),
                   mock.patch.object(self.e, "mailbox_temp_root", return_value=self.root / "tmp"),
                   mock.patch.object(cap, "discover_volumes", return_value=self.volumes),
                   mock.patch.object(ops, "TARGET_LOCK_ROOT", self.root / "locks")]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.assertEqual(self.run_cli("init", "--operation", str(self.op), "--backup-dir", str(self.fixture.root),
            "--source-backup-id", self.fixture.backup_id), 0)

    def run_cli(self, *args):
        """Ejecutar fases aisladas de CLI con stdout/stderr capturados."""
        self.output, self.error = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.output), contextlib.redirect_stderr(self.error):
            return self.e.main(list(args))

    def plan(self, mode="full", *scope_args):
        """Emitir plan para una cuenta ficticia existente."""
        code = self.run_cli("plan", "--operation", str(self.op), "--account", "ana@example.test",
            "--messages", mode, "--environment", "lab", "--accept-unsigned-backup-lab", *scope_args)
        self.assertEqual(code, 0, self.error.getvalue())
        return self.e.read_json(self.op.parent / "informes/plan.json")

    def precheck(self):
        """Emitir GO ficticio; no crea un checkpoint real."""
        code = self.run_cli("precheck", "--operation", str(self.op), "--checkpoint-id", "CKPT-test",
            "--approver", "tester", "--window-id", "WIN-test")
        self.assertEqual(code, 0, self.error.getvalue())

    def test_full_pipeline_and_resume_never_reimports(self):
        self.assertEqual(self.run_cli("inspect", "--operation", str(self.op)), 0, self.error.getvalue())
        plan = self.plan()
        self.precheck()
        for verb in ("restore", "resume"):
            self.assertEqual(self.run_cli(verb, "--operation", str(self.op), "--confirmation",
                "RESTAURAR " + plan["plan_sha256"]), 0, self.error.getvalue())
            self.assertIn(plan["plan_sha256"], self.error.getvalue())
        imports = [c for c in self.calls if "postRestURL" in c]
        self.assertEqual(len(imports), 1)
        for verb in ("verify", "reconcile", "status"):
            self.assertEqual(self.run_cli(verb, "--operation", str(self.op)), 0, self.error.getvalue())
        self.assertEqual(json.loads(self.output.getvalue())["counts"]["verified"], 1)
        result = subprocess.run([sys.executable, "-B", str(HOME / "zimbra_mailbox_restore.py"),
            "status", "--operation", str(self.op)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["counts"]["verified"], 1)

    def test_captured_days_and_explicit_resume_never_reimports(self):
        fixture = contracts.base.BackupFixture(self.root / "dated", scope="last365")
        self.op = self.root / "R002/operation.json"
        self.assertEqual(self.run_cli("init", "--operation", str(self.op), "--backup-dir", str(fixture.root),
            "--source-backup-id", fixture.backup_id), 0)
        plan = self.plan("last-n-days", "--days", "365")
        self.assertEqual(plan["messages"]["temporal"]["days"], 365)
        self.precheck()
        reports = self.op.parent / "informes"
        journal = self.op.parent / "trabajo/mensajes.jsonl"
        precheck_report, = reports.glob("precheck-*.json")
        for _ in range(2):
            result = self.run_cli("resume", "--plan", str(reports / "plan.json"),
                "--plan-sha256", plan["plan_sha256"], "--precheck-report", str(precheck_report),
                "--journal", str(journal), "--confirmation", "RESTAURAR " + plan["plan_sha256"])
            self.assertEqual(result, 0, self.error.getvalue())
        self.assertEqual(sum("postRestURL" in call for call in self.calls), 1)

    def test_plan_is_not_overwritten_and_tampering_blocks(self):
        self.plan()
        plan_path = self.op.parent / "informes/plan.json"
        before = plan_path.read_bytes()
        self.assertEqual(self.run_cli("plan", "--operation", str(self.op), "--account", "bob@example.test",
            "--messages", "full", "--environment", "lab", "--accept-unsigned-backup-lab"), 2)
        self.assertEqual(before, plan_path.read_bytes())
        plan_path.write_bytes(before.replace(b'"max_changes": 1', b'"max_changes": 2'))
        self.assertEqual(self.run_cli("status", "--operation", str(self.op)), 2)

    def test_operation_rejects_conflicting_equals_argument(self):
        self.assertEqual(self.run_cli("inspect", "--operation", str(self.op), "--backup-dir=/wrong"), 2)
        self.assertIn("contradice", self.error.getvalue())

    def test_insufficient_capacity_writes_blocked_plan_and_stops(self):
        with mock.patch.object(cap, "filesystem", return_value={"device": "1", "mount": "/opt", "block": 4096,
             "free_bytes": 0, "free_inodes": 100000}):
            self.assertEqual(self.run_cli("plan", "--operation", str(self.op), "--account", "ana@example.test",
                "--messages", "full", "--environment", "lab", "--accept-unsigned-backup-lab"), 2)
            self.assertIn("ESPACIO INSUFICIENTE", self.error.getvalue())
        plan = self.e.read_json(self.op.parent / "informes/plan.json")
        self.assertEqual(plan["plan_status"], "blocked")
        self.precheck()  # El espacio se recuperó: reevalúa el mismo plan inmutable.

    def test_running_blocks_resume_without_import(self):
        plan = self.plan()
        self.precheck()
        action = plan["actions"][0]
        journal = self.op.parent / "trabajo/mensajes.jsonl"
        self.e.append_jsonl(journal, {"unit_id": self.e.action_unit_id(plan, action), "plan_sha256": plan["plan_sha256"],
            "account_id": action["account_id"], "kind": "messages", "status": "running"})
        self.assertEqual(self.run_cli("resume", "--operation", str(self.op), "--confirmation",
            "RESTAURAR " + plan["plan_sha256"]), 2)
        self.assertFalse(any("postRestURL" in c for c in self.calls))

    def test_capacity_drop_before_import_blocks(self):
        plan = self.plan()
        self.precheck()
        with mock.patch.object(cap, "filesystem", return_value={"device": "1", "mount": "/opt", "block": 4096,
             "free_bytes": 0, "free_inodes": 100000}):
            self.assertEqual(self.run_cli("restore", "--operation", str(self.op), "--confirmation",
                "RESTAURAR " + plan["plan_sha256"]), 2)
        self.assertFalse(any("postRestURL" in c for c in self.calls))

    def test_real_nonblocking_lock(self):
        with self.e.exclusive_lock(self.root / "mutex"):
            with self.assertRaises(self.e.RestoreError):
                with self.e.exclusive_lock(self.root / "mutex"):
                    self.fail("Segundo bloqueo no debe entrar")

    def test_capacity_drop_between_accounts_and_resume(self):
        self.assertEqual(self.run_cli("plan", "--operation", str(self.op), "--domain", "example.test",
            "--messages", "full", "--environment", "lab", "--max-changes", "2",
            "--accept-unsigned-backup-lab"), 0, self.error.getvalue())
        plan = self.e.read_json(self.op.parent / "informes/plan.json")
        self.precheck()
        original_probe = cap.filesystem
        def probe(path):
            value = original_probe(path)
            if any("postRestURL" in c for c in self.calls):
                value["free_bytes"] = 0
            return value
        with mock.patch.object(cap, "filesystem", side_effect=probe):
            self.assertEqual(self.run_cli("restore", "--operation", str(self.op), "--confirmation",
                "RESTAURAR " + plan["plan_sha256"]), 2)
        self.assertEqual(len([c for c in self.calls if "postRestURL" in c]), 1)
        self.assertEqual(self.run_cli("resume", "--operation", str(self.op), "--confirmation",
            "RESTAURAR " + plan["plan_sha256"]), 0, self.error.getvalue())
        self.assertEqual(len([c for c in self.calls if "postRestURL" in c]), 2)


if __name__ == "__main__":
    unittest.main()
