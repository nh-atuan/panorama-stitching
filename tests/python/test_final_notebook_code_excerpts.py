# Authors: Tran Huu Kim Thanh (23120166)
# External source: none

"""Check that every C++/CUDA excerpt in Group16_Final.ipynb is copied verbatim from src/."""

import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / "Group16_Final.ipynb"
EXCERPT = re.compile(r"`(src/[^`]+)` \(dòng ([^)]+)\)\n\n```cpp\n(.*?)\n```", re.S)
ELISION = "// ..."


def excerpts():
    cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    for cell in cells:
        if cell["cell_type"] == "markdown":
            for match in EXCERPT.finditer("".join(cell["source"])):
                yield cell["id"], match.group(1), match.group(2), match.group(3).split("\n")


def ranges(label):
    for part in label.split(", "):
        first, _, last = part.partition("–")
        yield int(first), int(last or first)


class FinalNotebookCodeExcerptTests(unittest.TestCase):

    def test_required_sections_show_code(self):
        found = {cell_id for cell_id, *_ in excerpts()}
        for cell_id in ("v0", "v1", "v2-idea-impl", "v3-idea-impl", "v4-idea-impl", "v5-idea-impl"):
            self.assertIn(cell_id, found, f"{cell_id} has no source excerpt")

    def test_excerpts_match_cited_source_lines(self):
        count = 0
        for cell_id, path, label, body in excerpts():
            count += 1
            source = (ROOT / path).read_text(encoding="utf-8").splitlines()
            expected = []
            for index, (first, last) in enumerate(ranges(label)):
                self.assertTrue(1 <= first <= last <= len(source), f"{cell_id}: bad range {label} in {path}")
                if index:
                    expected.append(ELISION)
                expected.extend(source[first - 1:last])
            self.assertEqual(body, expected, f"{cell_id}: excerpt of {path} ({label}) differs from src/")
        self.assertGreaterEqual(count, 10)

    def test_excerpts_are_markdown_not_executed_source(self):
        cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
        code = "\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
        self.assertNotIn("%%writefile", code)


if __name__ == "__main__":
    unittest.main()
