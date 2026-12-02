import csv
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest


class OverlapTests(unittest.TestCase):
    def compare(self, path):
        from app.services.corpus_overlap import compare_original_dataset
        return compare_original_dataset(["fixture0000", "fixture0001"], path)

    def test_links_distinguish_present_and_verified_absent(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "dataset.csv"
            path.write_text('ID,Link\n1,https://www.youtube.com/watch?v=fixture0000&t=25\n2,https://youtu.be/fixture0000\n', encoding="utf-8")
            report = self.compare(path)
            self.assertEqual(report["videos"]["fixture0000"], "present_in_original")
            self.assertEqual(report["videos"]["fixture0001"], "absent_from_original")
            self.assertEqual(report["source"]["unique_video_ids"], 1)
            self.assertEqual(len(report["source"]["sha256"]), 64)

    def test_incomplete_unknown_or_unreadable_source_does_not_assert_absence(self):
        for content in ["Link\nhttps://youtu.be/fixture0000\nmissing\n", "ID,Frase\n1,text\n", "video_id\n", "Link\nhttps://evil.example/watch?v=fixture0000\n"]:
            with self.subTest(content=content), tempfile.TemporaryDirectory() as root:
                path = Path(root) / "dataset.csv"
                path.write_text(content, encoding="utf-8")
                report = self.compare(path)
                self.assertEqual(report["videos"]["fixture0001"], "not_verifiable")
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(self.compare(Path(root) / "absent.csv")["videos"]["fixture0000"], "not_verifiable")

    def test_video_id_column_and_partial_source_preserve_positive_matches(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "dataset.csv"
            path.write_text("video_id\nfixture0000\ninvalid\n", encoding="utf-8")
            report = self.compare(path)
            self.assertEqual(report["videos"]["fixture0000"], "present_in_original")
            self.assertEqual(report["videos"]["fixture0001"], "not_verifiable")

    def test_conflicting_identifiers_and_duplicate_columns_never_prove_absence(self):
        from app.services.corpus_overlap import compare_original_dataset
        for content in [
            "video_id,Link\nfixture0000,https://www.youtube.com/watch?v=fixture0001\n",
            "Link,Link\nhttps://youtu.be/fixture0000,https://youtu.be/fixture0001\n",
        ]:
            with self.subTest(content=content), tempfile.TemporaryDirectory() as root:
                path = Path(root) / "dataset.csv"
                path.write_text(content, encoding="utf-8")
                report = compare_original_dataset(["fixture0000", "fixture0001", "fixture0002"], path)
                self.assertFalse(report["source"]["complete"])
                self.assertEqual(report["videos"]["fixture0002"], "not_verifiable")
                self.assertEqual(report["videos"]["fixture0000"], "present_in_original")
                self.assertEqual(report["videos"]["fixture0001"], "present_in_original")

    def test_cli_validates_corpus_writes_private_report_and_rejects_overwrite(self):
        import json
        from tests.test_local_demo_corpus import write_fixture
        with tempfile.TemporaryDirectory() as root:
            write_fixture(root)
            dataset = Path(root) / "dataset.csv"
            dataset.write_text("video_id\nfixture0000\n", encoding="utf-8")
            output = Path(root) / "fixture" / "overlap-v1.json"
            command = [sys.executable, "-B", "-m", "app.services.corpus_overlap",
                "--corpus-dir", root, "--query", "Consulta artificial",
                "--dataset", str(dataset), "--output", str(output)]
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(output.read_text("utf-8"))
            self.assertEqual(report["corpus"]["corpus_id"], "fixture")
            self.assertEqual(report["videos"]["fixture0000"], "present_in_original")
            again = subprocess.run(command, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(output.read_text("utf-8"), json.dumps(report, ensure_ascii=False, indent=2) + "\n")
