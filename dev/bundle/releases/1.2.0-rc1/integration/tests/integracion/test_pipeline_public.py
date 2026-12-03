"""Pipeline ficticio mediante bin/szt-restore-buzones; exec sustituido solo en tests."""
import os
from pathlib import Path
import runpy
import sys
from unittest import mock
import unittest

RELEASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RELEASE / "lib"))
from common import runtime
HOME = RELEASE / "libexec/restore-buzones/1.8.0-rc2"
sys.path.insert(0, str(HOME / "tests"))
import test_restore_170 as base
import test_partial_recovery as partial


def public_call(case, arguments):
    """Cargar launcher real y ejecutar su argv validado contra el motor simulado."""
    entry = RELEASE / "bin/szt-restore-buzones"
    def execute(binary, argv):
        """Impedir exec real y conservar íntegros los argumentos del launcher."""
        if Path(argv[1]).resolve() != (HOME / "zimbra_mailbox_restore.py").resolve():
            raise AssertionError("Launcher seleccionó un motor ajeno")
        raise SystemExit(case.native_main(argv[2:]))
    with mock.patch.object(sys, "argv", [str(entry)] + list(arguments)), \
         mock.patch.object(runtime.os, "execv", side_effect=execute):
        try:
            runpy.run_path(str(entry), run_name="__main__")
        except SystemExit as exc:
            return exc.code
    raise AssertionError("Launcher no terminó")


class ThroughPublicEntry:
    """Adaptar los casos existentes a la entrada pública sin quitar gates del motor."""
    def run_cli(self, *args):
        if not getattr(self, "public_wired", False):
            self.native_main = self.e.main
            self.e.main = lambda argv: public_call(self, argv)
            self.public_wired = True
        return base.PipelineTests.run_cli(self, *args)


@unittest.skipUnless(os.name == "posix", "Pipeline POSIX con backend ficticio")
class PublicMessagesPipeline(ThroughPublicEntry, base.PipelineTests):
    pass


@unittest.skipUnless(os.name == "posix", "Pipeline POSIX con backend ficticio")
class PublicPartialPipeline(ThroughPublicEntry, partial.PartialRecoveryTests):
    pass


if __name__ == "__main__":
    unittest.main()
