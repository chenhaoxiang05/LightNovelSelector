"""Verify that a menu installation can start independently of the source tree."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from linux.install import ICON, install


class DesktopInstallerTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("gio"), "requires the GIO desktop entry launcher")
    def test_menu_uses_the_python_that_installed_it(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "source"
            (source / "linux").mkdir(parents=True)
            for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "linux/__init__.py", "linux/history.py"):
                (source / name).touch()
            (source / ICON).parent.mkdir(parents=True)
            (source / ICON).touch()
            (source / "linux/app.py").write_text(
                "import os, sys\nfrom pathlib import Path\n"
                "def main():\n    Path(os.environ['RESULT']).with_suffix('.tmp').write_text(sys.executable)\n"
                "    Path(os.environ['RESULT']).with_suffix('.tmp').replace(os.environ['RESULT'])\n",
                encoding="utf-8",
            )
            entry = install(source, base / "menu data")
            shutil.rmtree(source)
            path = base / "bin"
            path.mkdir()
            (path / "python3").symlink_to("/bin/false")
            result = base / "launched"
            subprocess.run(
                [shutil.which("gio"), "launch", str(entry)],
                env={**os.environ, "PATH": str(path), "RESULT": str(result)},
                check=True,
                timeout=10,
            )
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not result.exists():
                time.sleep(0.025)
            self.assertTrue(result.exists(), "menu did not start with the installation interpreter")
            self.assertEqual(result.read_text(), sys.executable)
