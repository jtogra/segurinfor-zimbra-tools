"""Importación/compilación real de restores; no ejecuta fases contra Zimbra."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

RELEASE = Path(__file__).resolve().parents[2]
DEFINITION = json.loads((RELEASE / "COMPOSITION.json").read_text(encoding="utf-8"))


@unittest.skipUnless(sys.version_info[:2] >= (3, 10), "Los restores no se importan en origen3.8")
class TargetPythonTests(unittest.TestCase):
    def test_compile_restore_modules_on_current_interpreter(self):
        for name, item in DEFINITION["components"].items():
            if not name.startswith("restore-"):
                continue
            folder = RELEASE / "libexec" / name / item["version"]
            for path in folder.glob("*.py"):
                compile(path.read_bytes(), str(path), "exec")

    def test_native_read_only_help_imports(self):
        code = "import runpy,sys; folder,path=sys.argv[1:]; sys.path.insert(0,folder); sys.argv=[path,'--help']; runpy.run_path(path,run_name='__main__')"
        for name, item in DEFINITION["components"].items():
            if not name.startswith("restore-"):
                continue
            folder = RELEASE / "libexec" / name / item["version"]
            result = subprocess.run([sys.executable, "-B", "-c", code, str(folder), str(folder / item["engine"])],
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, name + result.stderr)


if __name__ == "__main__":
    print("Intérprete real: " + sys.version.split()[0])
    unittest.main()
