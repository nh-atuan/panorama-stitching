# Authors: Le Ha Thanh Chuong (23120195)
# External source: none

"""Execute authored CPU cells and reject evidence/session mixing without running CUDA."""

import ast
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_final_notebook import ANCHORS, NOTEBOOK_ASSETS, constants, section_structure


@contextlib.contextmanager
def archive_environment(path):
    # Change one key only; rebuilding Windows' inherited environment loses
    # intentionally empty GIT_CONFIG_VALUE entries used by the sandbox.
    previous = os.environ.get("GROUP16_P10_ARCHIVE")
    os.environ["GROUP16_P10_ARCHIVE"] = str(path)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("GROUP16_P10_ARCHIVE", None)
        else:
            os.environ["GROUP16_P10_ARCHIVE"] = previous


class FinalNotebookRevisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads((ROOT / "Group16_Final.ipynb").read_text(encoding="utf-8"))
        cls.sources = {c["id"]: "".join(c["source"]) for c in cls.notebook["cells"]}
        cls.scope = {"REPO_ROOT": ROOT, "WORK_DIR": ROOT / "build/final-notebook-sync"}
        cls.output = io.StringIO()
        cls.displays = []
        with contextlib.redirect_stdout(cls.output), patch("IPython.display.display", side_effect=cls.displays.append):
            for role in ("method-settings", "v0-evidence", "v1-evidence", "v2-evidence", "v3-evidence",
                         "v4-p9-results", "v4-p9-verification", "v5-code-evidence", "v5-p10-results", "v5-slide-results"):
                exec(compile(cls.sources[role], role, "exec"), cls.scope)

    def test_sections_anchors_cell_ids_and_output_free_sources(self):
        import nbformat
        nbformat.validate(nbformat.from_dict(self.notebook))
        self.assertEqual(section_structure(self.notebook["cells"])[1], [])
        self.assertEqual(len({c["id"] for c in self.notebook["cells"]}), len(self.notebook["cells"]))
        markdown = "\n".join(c["source"] if isinstance(c["source"], str) else "".join(c["source"])
                             for c in self.notebook["cells"] if c["cell_type"] == "markdown")
        for anchor in ANCHORS:
            self.assertEqual(markdown.count(f'id="{anchor}"'), 1)
        for cell in self.notebook["cells"]:
            if cell["cell_type"] == "code":
                ast.parse("".join(cell["source"]))
                self.assertFalse(cell["outputs"])
                self.assertIsNone(cell["execution_count"])

    def test_new_source_and_slide_files_exist_at_public_pin(self):
        import subprocess
        pin = constants(self.sources["runtime-setup"])["SOURCE_REF"]
        self.assertEqual(pin, "71e32aaeb9223046b52969fab20681541c67bdab")
        files = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", pin], cwd=ROOT, text=True).splitlines()
        self.assertTrue(set(NOTEBOOK_ASSETS).issubset(files))
        code = subprocess.check_output(["git", "show", f"{pin}:src/v5/v5_image_branch.cu"], cwd=ROOT).decode()
        self.assertIn("v5_bitonic_shared_merge_kernel", code)

    def test_code_explanation_separates_sort_and_concurrency(self):
        prose = self.sources["v5"]
        for phrase in ("shared-memory", "busy polling", "sequential", "dual", "global memory"):
            self.assertIn(phrase, prose)
        self.assertIn("không gọi `std::this_thread::yield()`", prose)
        self.assertIn("source predates shared-memory sort", self.output.getvalue())
        self.assertNotIn("gọi `yield` khi", prose)

    def test_slide_summary_is_read_from_the_committed_tables(self):
        rows = self.scope["slide_versions"]
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-1]["GM vs V0 ×"], 46.52)
        self.assertEqual(rows[-2]["GM vs V0 ×"], 45.07)
        self.assertEqual(rows[-1]["site2/large ms"], 60.0)
        self.assertEqual(self.scope["slide_schedules"][-1]["Pre-S4 ×"], 1.28)
        self.assertIn("raw CSV not verified here", self.output.getvalue())
        self.assertIn("not the live notebook protocol", self.output.getvalue())

    def run_slide_cell(self, transform):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for relative in self.scope["SLIDE_FILES"]:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                text = (ROOT / relative).read_text(encoding="utf-8")
                path.write_text(transform(relative, text), encoding="utf-8")
            scope = dict(self.scope, REPO_ROOT=root)
            scope["display_report_table"] = lambda rows: None
            with contextlib.redirect_stdout(io.StringIO()):
                exec(compile(self.sources["v5-slide-results"], "v5-slide-results", "exec"), scope)
            return scope

    def test_changed_source_table_changes_output_without_stale_literal(self):
        scope = self.run_slide_cell(lambda name, text: text.replace("46,52", "47,25"))
        self.assertEqual(scope["slide_versions"][-1]["GM vs V0 ×"], 47.25)

    def test_missing_slide_row_and_malformed_number_fail_clearly(self):
        for change in (lambda name, s: "\n".join(line for line in s.splitlines() if not line.startswith("V5 (")),
                       lambda name, s: s.replace("46,52", "NaN")):
            with self.assertRaisesRegex(ValueError, "incomplete|numeric"):
                self.run_slide_cell(change)

    def test_duplicate_schedule_size_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "three sizes"):
            self.run_slide_cell(lambda name, s: s.replace("medium &", "small &"))

    def test_slide_unit_and_decimal_parsing(self):
        numeric = self.scope["slide_numeric"]
        self.assertEqual(numeric(r"1,28$\times$", "ratio"), 1.28)
        self.assertEqual(numeric("60,0 ms", "time"), 60)
        self.assertEqual(numeric("--", "missing", True), "—")
        with self.assertRaises(ValueError):
            numeric("--", "required")

    def test_no_silent_cache_reuse_or_historical_to_new_source_verdict(self):
        self.assertIn("Use a fresh BENCHMARK_DIR", self.sources["thanh-producer"])
        self.assertIn("kết luận lịch sử", self.sources["conclusion"])
        self.assertIn("raw evidence ngày 25/11", self.sources["conclusion"])
        self.assertIn("stage breakdown", self.sources["comparison"])

    def test_corrupt_raw_archive_cannot_fall_back_to_report_numbers(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wrong.zip"
            path.write_bytes(b"not the cited evidence")
            with archive_environment(path), self.assertRaisesRegex(ValueError, "checksum mismatch"):
                exec(compile(self.sources["v5-raw-evidence"], "v5-raw-evidence", "exec"), dict(self.scope))

    def test_raw_archive_received_from_user_replays_without_network(self):
        path = ROOT / "build/final-notebook-sync/drive/Group16_P10_T05_Evidence.zip"
        if not path.is_file():
            self.skipTest("User-supplied historical archive is local evidence, not a committed CI fixture")
        scope = dict(self.scope)
        with archive_environment(path), contextlib.redirect_stdout(io.StringIO()), \
                patch("urllib.request.urlopen", side_effect=AssertionError("must use supplied archive")):
            exec(compile(self.sources["v5-raw-evidence"], "v5-raw-evidence", "exec"), scope)
        self.assertEqual(scope["raw_environment"]["git_sha_resolved"], "26c8f241e056a7cf5e0c5bb0d85f036d9eafd9e1")
        self.assertAlmostEqual(scope["raw_metrics"]["GM V5/V4"], 1.0686413082672301, places=12)
        self.assertAlmostEqual(scope["raw_metrics"]["GM Pre-S4 Seq/Dual"], 1.256450246125135, places=12)
        self.assertEqual(sum(r > 1 for r in scope["block_ratios"]), 3)


if __name__ == "__main__":
    unittest.main()
