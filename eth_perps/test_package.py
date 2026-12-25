"""Exercise the real daily collector from a private extracted monitor."""

import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from eth_perps import package


class PackageTests(unittest.TestCase):
    def test_node_entrypoint_through_symlinked_temp_directory(self):
        # macOS exposes its private temp root through an alias. Recreate
        # this on all hosts without relying on their own temp layout.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "monitor.pyz"
            package.build(archive)
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(root / "unpacked")
            alias = root / "alias"
            alias.symlink_to(root / "unpacked", target_is_directory=True)
            command = """
import sys
sys.path.insert(0, sys.argv[1])
from eth_perps import bars, context, suite
rows = [[i * 86400, 100, 102, 99, 101, 10] for i in range(100)]
frames = context.frames([bars.Bar(*r) for r in rows], [], bars.DAY, False)
assert frames[-1].shape is not None
result = suite._perps("HYPE", rows)
print(len(result["perps.portfolio.channel"]["target"]))
"""
            run = subprocess.run(
                [sys.executable, "-I", "-B", "-c", command, str(alias)],
                capture_output=True,
                check=False,
                text=True,
                timeout=60,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout.strip(), "100")
