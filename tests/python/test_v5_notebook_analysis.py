# Authors: Le Ha Thanh Chuong (23120195), Nguyen Ho Anh Tuan (23120185)
# External source: none

"""Verify bundled profiling evidence and V5 schedule ablation formatting for Group16_Final.ipynb."""

import json
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_final_notebook import section_structure
from notebook import final_evidence as fe, final_notebook as fn


class V5NotebookAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads((ROOT / "Group16_Final.ipynb").read_text(encoding="utf-8"))
        cls.cells = cls.notebook["cells"]
        cls.sources = {c["id"]: "".join(c["source"]) for c in cls.cells}
        cls.evidence = fe.load_evidence()

    def test_bundled_evidence_covers_v1_to_v5_and_freeze(self):
        for key in ("v1_bottleneck", "v2_profiling", "v3_profiling", "v4_profiling", "v5_profiling", "freeze_verification"):
            self.assertIn(key, self.evidence)
        self.assertEqual(len(self.evidence["v4_profiling"]["nsys_s6"]), 4)
        self.assertEqual(len(self.evidence["v4_profiling"]["ncu_dram"]), 4)
        self.assertEqual(len(self.evidence["v5_profiling"]["nsys_overlap"]), 9)
        self.assertEqual(self.evidence["v5_profiling"]["vram_delta_mib"], "+64,30")

    def test_v5_prose_separates_sort_and_concurrency(self):
        prose = self.sources["v5"] + "\n" + self.sources["v5-analysis"]
        for phrase in ("shared memory", "sequential", "dual", "cudaStreamWaitEvent", "Amdahl"):
            self.assertIn(phrase, prose)
        self.assertIn("fn.run_v5_schedule_comparison", self.sources["thanh-producer"])
        self.assertIn("fn.v5_schedule_table_html", self.sources["v5-ablation-table"])
        self.assertIn("fn.plot_v5_ablation", self.sources["v5-ablation-chart"])

    def test_v5_schedule_table_computes_exact_geomean(self):
        sample = [
            {
                "site": "site1", "size": "small",
                "total_sequential_avg": 20.0, "total_sequential_min": 19.5,
                "total_dual_avg": 16.0, "total_dual_min": 15.8,
                "dual_vs_seq": 1.25,
                "pres4_sequential_avg": 8.0, "pres4_dual_avg": 6.0,
                "pres4_speedup": 8.0 / 6.0,
            },
            {
                "site": "site2", "size": "large",
                "total_sequential_avg": 60.0, "total_sequential_min": 59.0,
                "total_dual_avg": 60.0, "total_dual_min": 59.0,
                "dual_vs_seq": 1.0,
                "pres4_sequential_avg": 12.0, "pres4_dual_avg": 10.0,
                "pres4_speedup": 1.2,
            },
        ]
        table = fn.v5_schedule_table(sample)
        expected_gm = math.sqrt(1.25 * 1.0)
        self.assertIn(f"{expected_gm:.2f}×", table)
        self.assertIn("GM 9 chuẩn", table)
        table_html = fn.v5_schedule_table_html(sample)
        self.assertIn("<table", table_html)
        self.assertIn(f"{expected_gm:.2f}×", table_html)

    def test_structure_and_no_outputs_in_git_notebook(self):
        self.assertEqual(section_structure(self.cells)[1], [])
        self.assertTrue(all(not c.get("outputs") and c.get("execution_count") is None
                            for c in self.cells if c["cell_type"] == "code"))


if __name__ == "__main__":
    unittest.main()
