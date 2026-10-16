"""Gate 16 Oct 2026: bad upstream rows never stop the screen; verify.py never says OK over missing files."""
import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "engine"))
import screen  # noqa: E402

GOOD = {"src": "starlink-supgp", "NORAD_CAT_ID": 1, "EPOCH": "2026-10-16T00:00:00.000000", "INCLINATION": 53, "RA_OF_ASC_NODE": 1,
        "ARG_OF_PERICENTER": 1, "MEAN_ANOMALY": 1, "MEAN_MOTION": 15.06, "ECCENTRICITY": 0.0001}


class GateOct16(unittest.TestCase):
    def test_bad_rows_are_rejected_and_counted(self):
        bad = [dict(GOOD, EPOCH=None), dict(GOOD, MEAN_MOTION=0), dict(GOOD, ECCENTRICITY=1.5), dict(GOOD, INCLINATION="nan"), "x"]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "gp-2026-10-16.ndjson.gz")
            with gzip.open(p, "wt", encoding="utf-8") as f:
                for r in [GOOD] + bad:
                    f.write(json.dumps(r) + "\n")
                f.write("{not json\n")
            rows = screen.load_rows([p])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows.rejected, 6)

    def test_no_starlink_set_is_a_clear_stop(self):
        from datetime import datetime, timezone
        with self.assertRaises(SystemExit) as cm:
            screen.select([], datetime(2026, 10, 16, tzinfo=timezone.utc))
        self.assertIn("no usable Starlink", str(cm.exception))

    def test_verify_fails_on_a_missing_listed_file(self):
        tool = os.path.join(HERE, "..", "tools")
        with tempfile.TemporaryDirectory() as d:
            for n in ("gp-2026-10-15.ndjson.gz", "events-2026-10-15.json.gz"):
                with open(os.path.join(d, n), "w") as f:
                    f.write(n)
            subprocess.run([sys.executable, os.path.join(tool, "manifest.py"), "2026-10-15", d, os.path.join(d, "none.json")], check=True, capture_output=True)
            os.remove(os.path.join(d, "events-2026-10-15.json.gz"))
            env = dict(os.environ, DODGE_GENESIS_DAY="2026-10-15")
            r = subprocess.run([sys.executable, os.path.join(tool, "verify.py"), d], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            self.assertIn("MISSING events-2026-10-15.json.gz", r.stdout)
            r = subprocess.run([sys.executable, os.path.join(tool, "verify.py"), d, "--allow-missing"], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # without the genesis override, a day after 2026-10-07 with no previous link is reported
            plain = {k: v for k, v in os.environ.items() if k != "DODGE_GENESIS_DAY"}
            r = subprocess.run([sys.executable, os.path.join(tool, "verify.py"), d, "--allow-missing"], capture_output=True, text=True, env=plain)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("UNCHAINED 2026-10-15", r.stdout)
            os.rename(os.path.join(d, "manifest-2026-10-15.json"), os.path.join(d, "manifest-2026-10-14.json"))
            r = subprocess.run([sys.executable, os.path.join(tool, "verify.py"), d, "--allow-missing"], capture_output=True, text=True, env=env)
            self.assertIn("says it is the manifest of 2026-10-15", r.stdout)


if __name__ == "__main__":
    unittest.main()
