"""Run the production uninstall step against controlled game lists, native deletion, payments and notices (issue #13)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/tests'))
from dotnet_harness import build_harness, run_harness


class UninstallAdapterTests(unittest.TestCase):
    def test_uninstall_covers_private_driver_storage(self):
        includes = [ROOT / 'unity/FoodTrucks/Scripts/Uninstall.cs',
                    ROOT / 'tools/tests/uninstall/Stubs.cs', ROOT / 'tools/tests/uninstall/Scenarios.cs']
        result = run_harness(build_harness({}, includes, core=True, newtonsoft=True), timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PASS: uninstall', result.stdout)


if __name__ == '__main__':
    unittest.main()
