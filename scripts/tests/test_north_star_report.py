"""Runs the North Star report regression cases in a separate process (they replace release modules)."""
from pathlib import Path
import subprocess
import sys
import unittest


class NorthStarReportTest(unittest.TestCase):
    def test_reported_bugs_stay_fixed(self):
        script = Path(__file__).with_name('north_star_report_cases.py')
        done = subprocess.run([sys.executable, '-I', '-B', str(script)], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('all cases passed', done.stdout)


if __name__ == '__main__':
    unittest.main()
