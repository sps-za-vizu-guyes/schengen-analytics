"""The published snapshot must verify without a private source cache."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PublishedSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "etl/eu").mkdir(parents=True)
        shutil.copy2(ROOT / "etl/eu/verify_comprehensive.py", self.root / "etl/eu")
        shutil.copytree(ROOT / "data/processed/eu", self.root / "data/processed/eu",
                        ignore=shutil.ignore_patterns("export_payload.json", "ec_consulates.json",
                                                     "ec_border.json", "national_context.json",
                                                     "*.zip", "validation.json", "published.validation.json"))
        (self.root / "output/pdf").mkdir(parents=True)
        shutil.copy2(ROOT / "output/pdf/eu_visa_trends_2009_2025_report.pdf", self.root / "output/pdf")

    def run_verifier(self):
        return subprocess.run([sys.executable, str(self.root / "etl/eu/verify_comprehensive.py"),
                               "--published"], capture_output=True, text=True)

    def test_snapshot_verifies_without_raw_sources_or_export_payload(self):
        result = self.run_verifier()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads((self.root / "data/processed/eu/comprehensive/published.validation.json").read_text())
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["scope"], "published_snapshot")
        self.assertEqual(report["counts"]["evidence_rows"], 38626)
        self.assertGreater(report["counts"]["source_files_unavailable"], 0)

    def test_snapshot_rejects_a_changed_csv(self):
        path = self.root / "data/processed/eu/comprehensive/comprehensive_country_statistics.csv"
        with path.open("ab") as stream:
            stream.write(b"\nchanged\n")
        result = self.run_verifier()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("csv_sha_and_shape", result.stderr)


if __name__ == "__main__":
    unittest.main()
