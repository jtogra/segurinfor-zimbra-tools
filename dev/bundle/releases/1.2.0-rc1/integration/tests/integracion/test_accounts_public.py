"""CLI cuentas2.0.10 vía launcher público, backend ficticio, sin red ni Zimbra."""
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest import mock

RELEASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RELEASE / "lib"))
from common import runtime
HOME = RELEASE / "libexec/restore-cuentas/2.0.10"
sys.path.insert(0, str(HOME))
sys.path.insert(0, str(HOME / "tests"))
import test_cli_y_transporte as base


@unittest.skipUnless(os.name == "posix", "Pipeline POSIX de cuentas con backend ficticio")
class PublicAccountsPipeline(base.CliTests):
    def setUp(self):
        # El fixture exige UID/permisos POSIX reales, no los del montaje Windows.
        original_temp = tempfile.TemporaryDirectory
        def private_temp(*args, **kwargs):
            """Guardar fixtures en /tmp Linux, conservando el resto de parámetros."""
            kwargs["dir"] = None
            return original_temp(*args, **kwargs)
        temp_patch = mock.patch.object(base.tempfile, "TemporaryDirectory", side_effect=private_temp)
        temp_patch.start()
        self.addCleanup(temp_patch.stop)
        super().setUp()
        native = base.cli.main
        entry = RELEASE / "bin/szt-restore-cuentas"
        def public(arguments):
            """Cargar ejecutable real, preservando argumentos al motor simulado."""
            def execute(binary, argv):
                """Sustituir exec para evitar crear procesos con Zimbra real."""
                if Path(argv[1]).resolve() != (HOME / "restaurar_cuentas.py").resolve():
                    raise AssertionError("Motor incorrecto")
                raise SystemExit(native(argv[2:]))
            with mock.patch.object(sys, "argv", [str(entry)] + list(arguments)), \
                 mock.patch.object(runtime.os, "execv", side_effect=execute):
                try:
                    runpy.run_path(str(entry), run_name="__main__")
                except SystemExit as exc:
                    return exc.code
        patch = mock.patch.object(base.cli, "main", side_effect=public)
        patch.start()
        self.addCleanup(patch.stop)


if __name__ == "__main__":
    unittest.main()
