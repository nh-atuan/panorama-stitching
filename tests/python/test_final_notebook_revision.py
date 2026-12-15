# Authors: Le Ha Thanh Chuong (23120195), Nguyen Ho Anh Tuan (23120185)
# External source: none

"""Validate the thin Group16_Final.ipynb structure, metadata, and CPU-runnable helpers."""

import ast
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_final_notebook import ANCHORS, CODE_ROLES, section_structure
from notebook import final_evidence as fe, final_notebook as fn


class FinalNotebookRevisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads((ROOT / "Group16_Final.ipynb").read_text(encoding="utf-8"))
        cls.cells = cls.notebook["cells"]
        cls.sources = {c["id"]: "".join(c["source"]) for c in cls.cells}

    def test_sections_anchors_cell_ids_and_output_free_sources(self):
        import nbformat
        nbformat.validate(nbformat.from_dict(self.notebook))
        self.assertEqual(section_structure(self.cells)[1], [])
        self.assertEqual(len({c["id"] for c in self.cells}), len(self.cells))
        markdown = "\n".join("".join(c["source"]) for c in self.cells if c["cell_type"] == "markdown")
        for anchor in ANCHORS:
            self.assertEqual(markdown.count(f'id="{anchor}"'), 1)
        toc_targets = re.findall(r"\]\(#([a-z0-9-]+)\)", self.sources["title"])
        self.assertGreaterEqual(len(toc_targets), 20)
        self.assertNotIn("- 6.1.", self.sources["title"])
        for target in toc_targets:
            self.assertEqual(markdown.count(f'id="{target}"'), 1, f"Missing/duplicate anchor for TOC target #{target}")
        for cell in self.cells:
            if cell["cell_type"] == "code":
                src = "".join(cell["source"])
                ast.parse(src)
                self.assertFalse(cell["outputs"])
                self.assertIsNone(cell["execution_count"])
                self.assertEqual(cell["metadata"].get("cellView"), "form")
                self.assertIn("hide_input", cell["metadata"].get("tags", []))
                if cell["id"] not in ("runtime-setup", "thanh-producer", "v5-nsys-timeline"):
                    self.assertEqual(src.count("display("), 1, f"Cell {cell['id']} should emit a single focused output")

    def test_colab_and_zip_compatibility(self):
        markdown = "\n".join("".join(c["source"]) for c in self.cells if c["cell_type"] == "markdown")
        code = "\n".join("".join(c["source"]) for c in self.cells if c["cell_type"] == "code")
        self.assertNotIn("```mermaid", markdown)
        self.assertEqual(re.findall(r"\]\((?!http|#)[^)]+\)", markdown), [])
        self.assertEqual(re.findall(r"\bP(?:[5-9]|1[0-4])(?:-T\d+)?\b", markdown), [])
        self.assertEqual(re.findall(r"(?i)production|case study|bản nháp", markdown), [])
        self.assertNotIn("Cannot identify the source checkout", code)
        self.assertNotIn("urllib.request.urlopen", code)
        self.assertNotIn("slides/", code)
        self.assertNotIn("docs/report/", code)
        self.assertNotIn("show_source_block", code)
        self.assertIn("local source package (no Git metadata)", self.sources["runtime-setup"])

    def test_required_ai_declaration_and_course_sample_policy(self):
        refs = self.sources["refs-ai"]
        for tool in ("OpenAI Codex", "Claude Code", "Gemini / Google Antigravity"):
            self.assertIn(tool, refs)
        self.assertIn("không phát bộ ảnh mẫu riêng", self.sources["gallery"])
        conclusion_all = "\n".join(
            self.sources[cid] for cid in ("conclusion", "lessons-learned", "limitations", "future-work")
        )
        self.assertNotIn("Đưa cặp ảnh mẫu của môn học", conclusion_all)

    def test_parameter_table_and_orchestration_snippets_are_clean(self):
        params_html = fn.parameters_table_html(ROOT)
        self.assertIn("<table", params_html)
        self.assertIn("kV0MaxKeypoints", params_html)
        self.assertIn("kMaxCanvasPixels", params_html)
        self.assertNotIn("proposed for Thanh", params_html)
        params_md = fn.parameters_table(ROOT)
        self.assertIn("kV0GaussianSigma", params_md)
        v0_snip = fn.show_source_lines(ROOT, "src/v0/v0_pipeline.cpp", ("v0_preprocess(", "v0_warp_blend("))
        self.assertIn("```cpp", v0_snip)

    def test_pipeline_diagram_and_live_profiling_helpers_render(self):
        self.assertFalse((ROOT / "scripts/notebook/final_evidence.json").exists())
        empty_prof = {"nsys": {}, "ncu": {}}
        for render in (
            fe.v1_live_profiling_markdown, fe.v2_live_profiling_markdown, fe.v3_live_profiling_markdown,
            fe.v4_live_profiling_markdown, fe.v5_live_profiling_markdown,
        ):
            out = render(empty_prof)
            self.assertIsInstance(out, str)
            self.assertTrue(out.strip())
        ncu_sample = (
            '==PROF== Connected\n'
            '"ID","Process ID","Kernel Name","Metric Name","Metric Unit","Metric Value"\n'
            '"0","1","compute_hypotheses(int)","Achieved Occupancy","%","37.77"\n'
            '"0","1","compute_hypotheses(int)","Compute (SM) Throughput","%","34.32"\n'
            '"0","1","compute_hypotheses(int)","Registers Per Thread","register/thread","120"\n'
        )
        parsed = fe.parse_ncu_csv(ncu_sample)
        self.assertIn("compute_hypotheses", parsed)
        self.assertAlmostEqual(parsed["compute_hypotheses"]["metrics"]["Achieved Occupancy"]["num"], 37.77)
        svg = fe.pipeline_diagram_svg()
        self.assertIn("<svg", svg)
        self.assertIn("S6 → Panorama", svg)
        self.assertNotIn("V5", svg)
        with tempfile.TemporaryDirectory() as tmp:
            img = fe.plot_pipeline_diagram(Path(tmp) / "pipeline.png")
            self.assertTrue(img.is_file())
            self.assertGreater(img.stat().st_size, 5000)

    def test_essential_code_roles_present(self):
        ids = {c["id"] for c in self.cells if c["cell_type"] == "code"}
        self.assertTrue(set(CODE_ROLES).issubset(ids))


if __name__ == "__main__":
    unittest.main()
