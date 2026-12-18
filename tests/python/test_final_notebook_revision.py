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
        self.assertNotIn("show_source_lines", code)
        self.assertIn("fn.plot_speedup_trajectory", self.sources["thanh-charts"])
        self.assertIn("fn.plot_bottleneck_shift", self.sources["chart-heatmap"])
        self.assertIn("fn.plot_best_stage_breakdown", self.sources["chart-breakdown"])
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
            fe.v3_s6_bottleneck_markdown, fe.v4_pres4_bottleneck_markdown,
            fe.v4_live_profiling_markdown, fe.v5_live_profiling_markdown,
        ):
            out = render(empty_prof)
            self.assertIsInstance(out, str)
            self.assertTrue(out.strip())
        ids = [c["id"] for c in self.cells]
        for md_id, prof_id in (
            ("v2", "v1-profiling"),
            ("v3", "v2-profiling"),
            ("v4", "v3-s6-bottleneck"),
            ("v5", "v4-pres4-bottleneck"),
        ):
            self.assertEqual(ids.index(prof_id), ids.index(md_id) + 1, f"{prof_id} should appear right after {md_id} bottleneck")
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

    def test_minimalist_charts_render_cleanly(self):
        summary = []
        for v_num in (0, 1, 2, 3, 4, 5):
            v_lbl = f"V{v_num}"
            scale = {0: 1.0, 1: 0.12, 2: 0.04, 3: 0.02, 4: 0.019, 5: 0.018}[v_num]
            for site_idx, site in enumerate(fn.BENCHMARK_SITES, start=1):
                for sz_idx, size in enumerate(fn.SIZES, start=1):
                    base = 500.0 * sz_idx * (1.0 + 0.1 * site_idx) * scale
                    row = {
                        "version": v_lbl, "site": site, "size": size, "stat": "average",
                        "S1_ms": base * 0.04, "S2_ms": base * 0.10, "S3_ms": base * 0.03,
                        "S4_ms": base * 0.02, "S5_ms": base * 0.48, "S6_ms": base * 0.25,
                        "H2D_ms": 0.0 if v_num == 0 else base * 0.05,
                        "D2H_ms": 0.0 if v_num == 0 else base * 0.03,
                        "Total_Kernel_ms": 0.0 if v_num == 0 else base * 0.92,
                        "Total_ms": base,
                        "hot_stage": "S5",
                    }
                    summary.append(row)
        data = fn.BenchmarkData(
            Path("."), {"versions": [0, 1, 2, 3, 4, 5]}, summary, [], [],
        )
        with tempfile.TemporaryDirectory() as tmp:
            p1 = fn.plot_speedup_trajectory(data, tmp)
            p2 = fn.plot_bottleneck_shift(data, tmp)
            p3 = fn.plot_best_stage_breakdown(data, "V5", tmp)
            mock_prof = {
                "nsys": {
                    "v5_seq_site2_large": {
                        "status": "ok",
                        "pres4": {
                            "h2d_to_s4_ms": 18.8, "overlap_ms": 0.0, "overlap_pct": 0.0,
                            "timeline_ops": [
                                {"stream": 13, "kind": "memcpy", "start_ms": 0.0, "dur_ms": 2.0},
                                {"stream": 13, "kind": "kernel", "start_ms": 2.0, "dur_ms": 1.2},
                                {"stream": 13, "kind": "kernel", "start_ms": 3.22, "dur_ms": 5.5},
                                {"stream": 14, "kind": "memcpy", "start_ms": 9.4, "dur_ms": 2.0},
                                {"stream": 14, "kind": "kernel", "start_ms": 11.4, "dur_ms": 7.0},
                                {"stream": 15, "kind": "kernel", "start_ms": 18.78, "dur_ms": 0.02},
                            ],
                        },
                    },
                    "v5_dual_site2_large": {
                        "status": "ok",
                        "pres4": {
                            "h2d_to_s4_ms": 13.0, "overlap_ms": 2.5, "overlap_pct": 19.2,
                            "timeline_ops": [
                                {"stream": 13, "kind": "memcpy", "start_ms": 0.0, "dur_ms": 2.0},
                                {"stream": 13, "kind": "kernel", "start_ms": 2.0, "dur_ms": 6.8},
                                {"stream": 14, "kind": "memcpy", "start_ms": 2.1, "dur_ms": 2.0},
                                {"stream": 14, "kind": "kernel", "start_ms": 5.0, "dur_ms": 7.8},
                                {"stream": 15, "kind": "kernel", "start_ms": 12.98, "dur_ms": 0.02},
                            ],
                        },
                    },
                },
                "ncu": {},
            }
            p4 = fe.plot_v5_nsys_timeline(mock_prof, tmp)
            for p in (p1, p2, p3, p4):
                self.assertTrue(p.is_file())
                self.assertGreater(p.stat().st_size, 5000)


if __name__ == "__main__":
    unittest.main()
