#!/usr/bin/env python3
# Authors: Le Ha Thanh Chuong (23120195), Nguyen Ho Anh Tuan (23120185)
# External source: none

"""Export saved executed outputs via nbconvert HTML + Chromium; retain fallback logs and QA."""

import argparse
from datetime import datetime, timezone
import importlib.util
import html as html_escape
import json
from pathlib import Path
import re
import shutil
import traceback
import unicodedata

from audit_final_notebook import SECTIONS
from notebook.midterm_notebook import sha256
from profiling.profiling_common import write_json

PRINT_CSS = """
@page { size: A4 landscape; margin: 12mm; }
body { color: #111; background: white; font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 10.5pt; }
main, .jp-Notebook { width: auto !important; max-width: none !important; padding: 0 !important; }
.jp-Cell { overflow: visible !important; }
.jp-OutputArea-output, .jp-RenderedHTMLCommon { overflow: visible !important; }
table { width: 100%; font-size: 9pt; border-collapse: collapse; }
td, th { overflow-wrap: anywhere; padding: 4px; }
tr, figure, img, mjx-container { break-inside: avoid; }
thead { display: table-header-group; }
pre, code { white-space: pre-wrap !important; overflow-wrap: anywhere; font-size: 9pt; }
img, svg { max-width: 100% !important; height: auto; }
img { max-height: 170mm; object-fit: contain; }
h1, h2, h3, h4 { break-after: avoid; }
.jp-InputPrompt, .jp-OutputPrompt { min-width: 32px; font-size: 8pt; }
"""


def prepare_mermaid(notebook):
    """Render-only copy; retain exact authored diagram text for provenance and fallback errors."""
    import copy
    rendered = copy.deepcopy(notebook)
    diagrams = []
    for cell in rendered.cells:
        if cell.cell_type != "markdown":
            continue
        def replace(match):
            code = match.group(1)
            diagrams.append(code)
            return '<div class="group16-mermaid">' + html_escape.escape(code) + '</div>'
        cell.source = re.sub(r"(?m)^```mermaid\s*\n(.*?)^```\s*$", replace, cell.source, flags=re.S)
    return rendered, diagrams


def configure_mathjax(html):
    """Replace nbconvert's v2 Hub config with a v3 config that supports inline dollars."""
    block = r'''<!-- Group16 MathJax 3 configuration -->
<script>window.MathJax = {tex:{inlineMath:[['$','$'],['\\(','\\)']],
displayMath:[['$$','$$'],['\\[','\\]']],processEscapes:true},startup:{typeset:false}};</script>
<script src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-svg-full.js"></script>'''
    html, count = re.subn(r"<!-- Load mathjax -->.*?<!-- End of mathjax configuration -->",
                         lambda match: block, html, flags=re.S)
    if count != 1:
        raise RuntimeError("Unsupported nbconvert MathJax template; review renderer rather than print raw TeX")
    return html


def dependencies():
    return dict(modules={m: importlib.util.find_spec(m) is not None
                         for m in ("nbformat", "nbconvert", "playwright", "pypdf")},
                latex={t: shutil.which(t) for t in ("xelatex", "pandoc")})


def executed_notebook(path):
    import nbformat
    notebook = nbformat.read(path, as_version=4)
    nbformat.validate(notebook)
    cells = [c for c in notebook.cells if c.cell_type == "code"]
    if not cells or [c.execution_count for c in cells] != list(range(1, len(cells) + 1)):
        raise ValueError("PDF requires a complete, ordered executed notebook (counts 1..N)")
    for cell in cells:
        if any(o.output_type == "error" for o in cell.outputs):
            raise ValueError("Notebook contains error outputs; preserve failure evidence, do not export as final")
        if re.search(r"\b(?:display|print)\(", cell.source) and not cell.outputs:
            raise ValueError("Visible output is missing; PDF export must not erase or skip outputs")
    return notebook


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


def heading_pages(page_texts, expected_sections):
    """PDF glyph positioning may insert spaces inside accented Vietnamese words.

    Ignore extraction whitespace only. Keep accents, letters and punctuation so
    genuinely missing or incorrect headings still fail, without fuzzy matching.
    """
    compact = lambda text: "".join(normalized(text).split())
    pages = [compact(text) for text in page_texts]
    return {title: [i for i, text in enumerate(pages, 1) if compact(title) in text]
            for title in expected_sections}


def inspect_pdf(path, expected_sections=SECTIONS, expect_raster=False):
    from pypdf import PdfReader
    path = Path(path)
    if not path.is_file() or path.stat().st_size < 100 or not path.read_bytes().startswith(b"%PDF-"):
        raise ValueError("Missing, empty or invalid PDF header")
    reader = PdfReader(path, strict=True)
    if not reader.pages:
        raise ValueError("PDF has no pages")
    page_texts = [page.extract_text() or "" for page in reader.pages]
    text = "\n".join(page_texts)
    headings = heading_pages(page_texts, expected_sections)
    missing = [title for title, pages in headings.items() if not pages]
    figures = sum(len(page.images) for page in reader.pages)
    problems = []
    if missing:
        problems.append(f"Missing PDF headings: {missing}")
    if not text.strip() or "\ufffd" in text or "\u25a1" in text:
        problems.append("Empty text or possible Unicode replacement glyphs")
    if expect_raster and figures == 0:
        problems.append("Raster notebook outputs exist but PDF contains no image objects")
    result = dict(pages=len(reader.pages), size_bytes=path.stat().st_size, sha256=sha256(path),
                  missing_headings=missing, raster_images=figures, problems=problems,
                  heading_pages=headings,
                  heading_matching="NFC/case/whitespace normalization only; diacritics retained",
                  visual_review="pending: inspect rendered pages for clipping, tables, math and captions")
    path.with_suffix(".txt").write_text(text, encoding="utf-8")
    return result


def browser_pdf(html, output, browser_path=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as driver:
        options = dict(headless=True, args=["--no-sandbox"])
        if browser_path:
            options["executable_path"] = str(browser_path)
        browser = driver.chromium.launch(**options)
        try:
            page = browser.new_page(viewport={"width": 1120, "height": 800})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(Path(html).resolve().as_uri(), wait_until="networkidle", timeout=90000)
            page.add_style_tag(content=PRINT_CSS)
            mermaid_count = page.locator(".group16-mermaid").count()
            if mermaid_count:
                page.evaluate("""async () => {
                    const {default: mermaid} = await import('https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.esm.min.mjs');
                    mermaid.initialize({startOnLoad:false, securityLevel:'strict', theme:'neutral',
                        fontFamily:'DejaVu Sans, Arial', flowchart:{htmlLabels:false}});
                    const nodes = Array.from(document.querySelectorAll('.group16-mermaid'));
                    for (let i=0; i<nodes.length; i++) {
                        const {svg} = await mermaid.render('group16diagram'+i, nodes[i].textContent);
                        nodes[i].innerHTML = svg;
                    }
                }""")
                if page.locator(".group16-mermaid svg").count() != mermaid_count:
                    raise RuntimeError("Mermaid did not render every diagram; refuse raw Mermaid PDF")
            has_math = page.locator(".math").count() > 0 or page.evaluate(r"""() =>
                Array.from(document.querySelectorAll('.jp-RenderedHTMLCommon p, .jp-RenderedHTMLCommon li, .jp-RenderedHTMLCommon td'))
                .some(e => /\$[^$\n]+\$/.test(e.textContent))""")
            if has_math:
                page.wait_for_function("window.MathJax && window.MathJax.startup && window.MathJax.typesetPromise", timeout=60000)
                page.evaluate("async () => { await MathJax.startup.promise; await MathJax.typesetPromise(); }")
                if not page.locator("mjx-container").count():
                    raise RuntimeError("MathJax produced no rendered equations; refuse raw TeX PDF")
            page.evaluate("() => document.fonts.ready")
            page.wait_for_function("Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)", timeout=30000)
            if page.locator("mjx-merror, [data-mjx-error]").count():
                raise RuntimeError("MathJax reported an equation rendering error")
            if errors:
                raise RuntimeError(f"HTML JavaScript rendering errors: {errors}")
            widths = page.evaluate("""() => Array.from(document.querySelectorAll('table,pre,img,.group16-mermaid svg'))
                .filter(e => e.getBoundingClientRect().right > innerWidth)
                .map(e => ({tag:e.tagName, width:e.getBoundingClientRect().width}))""")
            page.pdf(path=str(output), prefer_css_page_size=True, print_background=True)
            return dict(math_rendered=page.locator("mjx-container").count(),
                        mermaid_rendered=mermaid_count,
                        html_images=page.locator("img").count(), clipping_candidates=widths)
        finally:
            browser.close()


def export(notebook_path, directory, smoke=False, browser_path=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / ("Group16_PDF_Smoke.pdf" if smoke else "Group16_Final.pdf")
    if output.exists() or (directory / "pdf_export.json").exists():
        raise FileExistsError("Use a new export directory; never overwrite earlier PDF evidence")
    report = dict(status="failed", started_utc=datetime.now(timezone.utc).isoformat(),
                  dependencies=dependencies(), input_sha256=sha256(notebook_path), smoke=smoke, attempts=[])
    try:
        notebook = executed_notebook(notebook_path)
        rendered_notebook, diagrams = prepare_mermaid(notebook)
        write_json(directory / "mermaid_sources.json", diagrams)
        from nbconvert import HTMLExporter
        from traitlets.config import Config
        cfg = Config()
        cfg.TagRemovePreprocessor.remove_input_tags = {"hide_input"}
        cfg.TagRemovePreprocessor.enabled = True
        exporter = HTMLExporter(config=cfg, embed_images=True)
        exporter.mathjax_url = "https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-svg-full.js"
        html, _ = exporter.from_notebook_node(rendered_notebook, resources={"metadata": {"path": str(Path(notebook_path).parent)}})
        html = configure_mathjax(html)
        html_path = directory / "Group16_Final.html"
        html_path.write_text(html, encoding="utf-8")
        try:
            details = browser_pdf(html_path, output, browser_path)
            report["attempts"].append(dict(engine="chromium-html", status="passed", **details))
        except Exception:
            (directory / "chromium-error.log").write_text(traceback.format_exc(), encoding="utf-8")
            report["attempts"].append(dict(engine="chromium-html", status="failed", log="chromium-error.log"))
            if diagrams:
                raise RuntimeError("Mermaid/Chromium export failed; raw Mermaid LaTeX fallback is disabled. Retain HTML/source/log and retry Chromium.")
            # Explicit fallback keeps executed outputs and uses XeLaTeX's Unicode support.
            if not all(report["dependencies"]["latex"].values()):
                raise RuntimeError("Chromium failed; fallback needs pandoc + xelatex. See retained HTML/log.")
            from nbconvert import PDFExporter
            try:
                fallback = PDFExporter()
                fallback.latex_command = ["xelatex", "-interaction=nonstopmode", "{filename}"]
                pdf, _ = fallback.from_notebook_node(notebook)
                output.write_bytes(pdf)
                report["attempts"].append(dict(engine="xelatex", status="passed"))
            except Exception:
                (directory / "xelatex-error.log").write_text(traceback.format_exc(), encoding="utf-8")
                raise
        raster = any(any(key.startswith("image/") and key != "image/svg+xml" for key in o.get("data", {}))
                     for c in notebook.cells if c.cell_type == "code" for o in c.outputs)
        report["qa"] = inspect_pdf(output, () if smoke else SECTIONS, raster)
        report["status"] = "qa_failed" if report["qa"]["problems"] else "exported_visual_review_pending"
        return report
    except Exception as error:
        report["error"] = str(error)
        (directory / "pdf-error.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
    finally:
        write_json(directory / "pdf_export.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebook", type=Path, nargs="?")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--browser", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--check-deps", action="store_true")
    args = parser.parse_args()
    if args.check_deps:
        print(json.dumps(dependencies(), indent=2))
    elif not args.notebook or not args.output_dir:
        parser.error("notebook and --output-dir are required")
    else:
        result = export(args.notebook, args.output_dir, args.smoke, args.browser)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(int(result["status"] != "exported_visual_review_pending"))
