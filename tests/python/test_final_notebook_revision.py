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
        for cell in self.cells:
            if cell["cell_type"] == "code":
                ast.parse("".join(cell["source"]))
                self.assertFalse(cell["outputs"])
                self.assertIsNone(cell["execution_count"])
                self.assertEqual(cell["metadata"].get("cellView"), "form")
                self.assertIn("hide_input", cell["metadata"].get("tags", []))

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
        self.assertIn("local source package (no Git metadata)", self.sources["runtime-setup"])

    def test_required_ai_declaration_and_course_sample_policy(self):
        refs = self.sources["references"]
        for tool in ("OpenAI Codex", "Claude Code", "Gemini / Google Antigravity"):
            self.assertIn(tool, refs)
        self.assertIn("không phát bộ ảnh mẫu riêng", self.sources["gallery"])
        self.assertNotIn("Đưa cặp ảnh mẫu của môn học", self.sources["conclusion"])

    def test_core_source_snippets_and_parameter_display_are_clean(self):
        params = fn.show_source_lines(
            ROOT, "src/common/v0_config.h",
            ("kV0GaussianSigma =", "kV0FastThreshold =", "kV0MaxKeypoints ="),
            strip_comments=True,
        )
        self.assertNotIn("proposed for Thanh", params)
        for rel, pat in (
            ("src/v2/s5/v2_homography.cu", "__global__ void compute_hypotheses"),
            ("src/v3/s5/v3_homography.cu", "__global__ void __launch_bounds__"),
            ("src/v4/s6/v4_warp_blend.cu", "__global__ void render_canvas_kernel"),
            ("src/v5/v5_image_branch.cu", "__global__ void v5_bitonic_shared_init_kernel"),
            ("src/v5/v5_pipeline.cu", "void schedule_dual("),
        ):
            snippet = fn.show_source_block(ROOT, rel, pat, 25)
            self.assertIn(rel, snippet)
            self.assertIn("```cpp", snippet)

    def test_pipeline_diagram_and_evidence_bundle_render(self):
        ev = fe.load_evidence()
        for render in (
            fe.v1_profiling_markdown, fe.v2_profiling_markdown, fe.v3_profiling_markdown,
            fe.v4_profiling_markdown, fe.v5_profiling_markdown, fe.freeze_verification_markdown,
        ):
            self.assertIn("|", render(ev))
        with tempfile.TemporaryDirectory() as tmp:
            img = fe.plot_pipeline_diagram(Path(tmp) / "pipeline.png")
            self.assertTrue(img.is_file())
            self.assertGreater(img.stat().st_size, 5000)

    def test_essential_code_roles_present(self):
        ids = {c["id"] for c in self.cells if c["cell_type"] == "code"}
        self.assertTrue(set(CODE_ROLES).issubset(ids))


if __name__ == "__main__":
    unittest.main()
