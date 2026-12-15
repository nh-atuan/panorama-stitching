#!/usr/bin/env python3
# Authors: Nguyen Ho Anh Tuan (23120185)
# External source: none

"""Render verified Nsight profiling, regression evidence, and diagrams for Group16_Final.ipynb."""

import html
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from notebook.final_notebook import (  # noqa: E402
    STYLE_ACCENT, STYLE_BEST, STYLE_HOT, STYLE_SUMMARY, STYLE_WARN, render_html_table,
)

EVIDENCE_PATH = Path(__file__).resolve().with_name("final_evidence.json")


def load_evidence(path=EVIDENCE_PATH):
    """Load the verified profiling and freeze-verification JSON bundled with the notebook."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _md_table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines.extend("| " + " | ".join(str(cell) for cell in row) + " |" for row in rows)
    return "\n".join(lines)


def v1_profiling_markdown(evidence=None):
    data = (evidence or load_evidence())["v1_bottleneck"]
    rows = [
        [k["stage"], f"`{k['kernel']}`", k["sol_dram_pct"], k["sol_sm_pct"], k["achieved_occupancy"], k["bound"]]
        for k in data["ncu_kernels"]
    ]
    header = f"*Bằng chứng NCU V1 trên Tesla T4 (ngày {data['date']}):* {data['note']}\n\n"
    return header + _md_table(
        ["Stage", "Kernel chính", "SOL DRAM", "SOL SM", "Occupancy", "Phân loại"], rows
    )


def v2_profiling_markdown(evidence=None):
    data = (evidence or load_evidence())["v2_profiling"]
    nsys_rows = [
        [r["config"], r["compute_hypotheses"], r["refit_homography"], r["gather_b_kernel"]]
        for r in data["nsys_kernels"]
    ]
    ncu_rows = [
        [r["kernel"], r["achieved_occupancy"], r["registers_per_thread"], r["dram_throughput"], r["note"]]
        for r in data["ncu_summary"]
    ]
    parts = [
        f"*Profiling V2 trên Tesla T4 (ngày {data['date']}):* {data['scope']} {data['caveat']}",
        _md_table(["Cấu hình", "`compute_hypotheses`", "`refit_homography`", "`gather_b_kernel` (S6)"], nsys_rows),
        _md_table(["Kernel (NCU)", "Achieved occupancy", "Reg/thread", "DRAM throughput", "Ghi chú"], ncu_rows),
    ]
    return "\n\n".join(parts)


def v3_profiling_markdown(evidence=None):
    data = (evidence or load_evidence())["v3_profiling"]
    nsys_rows = [
        [r["config"], r["compute_ms"], r["compute_share"], r["launches"], r["gather_b_ms"]]
        for r in data["nsys_compare"]
    ]
    ncu_rows = [[r["metric"], r["v2"], r["v3"]] for r in data["ncu_compare_site1_medium"]]
    parts = [
        f"*Profiling V2 → V3 trên Tesla T4 (ngày {data['date']}):* "
        f"{data['scope']} {data['caveat']}",
        _md_table(
            ["Cấu hình (NSYS)", "`compute_hypotheses` V2→V3 (ms)", "Tỷ trọng V2→V3", "Số launch", "`gather_b` V2→V3 (ms)"],
            nsys_rows,
        ),
        _md_table(["Chỉ số NCU (`site1/medium`, `compute_hypotheses`)", "V2", "V3"], ncu_rows),
    ]
    return "\n\n".join(parts)


def v4_profiling_markdown(evidence=None):
    data = (evidence or load_evidence())["v4_profiling"]
    nsys_rows = [
        [r["config"], r["v3_clear_ms"], r["v3_copy_a_ms"], r["v3_gather_b_ms"], r["v3_sum_ms"], r["v4_render_ms"]]
        for r in data["nsys_s6"]
    ]
    ncu_rows = [
        [r["config"], r["v3_read_mb"], r["v4_read_mb"], r["v3_write_mb"], r["v4_write_mb"], r["delta"]]
        for r in data["ncu_dram"]
    ]
    det = data["site2_large_kernel_details"]
    parts = [
        f"*Profiling S6 V3 → V4 trên Tesla T4 (ngày {data['date']}):* {data['scope']} {data['caveat']}",
        _md_table(
            ["Cấu hình (NSYS S6)", "V3 clear (ms)", "V3 copy A (ms)", "V3 gather B (ms)", "V3 tổng (ms)", "V4 render (ms)"],
            nsys_rows,
        ),
        _md_table(
            ["Cấu hình (NCU DRAM)", "V3 đọc (MB)", "V4 đọc (MB)", "V3 ghi (MB)", "V4 ghi (MB)", "Đổi đọc+ghi"],
            ncu_rows,
        ),
        f"*Chi tiết NCU tại `site2/large`:* V3 `gather_b` ({det['v3_gather_b']}); V4 `render_canvas` ({det['v4_render']}).",
    ]
    return "\n\n".join(parts)


def v5_profiling_markdown(evidence=None):
    data = (evidence or load_evidence())["v5_profiling"]
    rows = [
        [r["config"], r["mode"], r["h2d_to_s4_ms"], r["overlap_ms"], r["overlap_pct"], r["streams"], r["peak_vram_mib"]]
        for r in data["nsys_overlap"]
    ]
    parts = [
        f"*Profiling NSYS V5 trên Tesla T4 (ngày {data['date']}):* "
        f"{data['scope']} {data['caveat']}",
        _md_table(
            ["Cấu hình", "Chế độ", "H2D → S4 (ms)", "Chồng lấn (ms)", "Tỷ lệ chồng lấn", "Số stream", "Peak VRAM (MiB)"],
            rows,
        ),
        f"*Chênh lệch VRAM đỉnh so với V4:* `{data['vram_delta_mib']} MiB` trên cả 3 cấu hình `large` (0 byte rò rỉ sau khi kết thúc).",
    ]
    return "\n\n".join(parts)


def freeze_verification_markdown(evidence=None):
    data = (evidence or load_evidence())["freeze_verification"]
    rows = [[s["suite"], s["count"], s["result"]] for s in data["suites"]]
    th = data["thresholds"]
    parts = [
        f"*Nghiệm thu hồi quy và an toàn bộ nhớ trên {data['gpu']}:*",
        _md_table(["Hạng mục kiểm chứng", "Phạm vi", "Kết quả"], rows),
        f"*Ngưỡng nghiệm thu:* synthetic RMSE {th['synthetic_rmse_px']}, Max {th['synthetic_max_px']}, "
        f"drift giữa phiên bản {th['version_drift_px']}, sai lệch RGB {th['rgb_tolerance']}.",
    ]
    return "\n\n".join(parts)


def _code_cell(text):
    return ("raw", f'<code style="font-size:11.5px; color:#0f172a;">{html.escape(str(text))}</code>')


def _footnote_html(text):
    return f'<div style="font-size:12px; color:#475569; margin:4px 0 8px 0;">{text}</div>'


def v1_profiling_html(evidence=None):
    data = (evidence or load_evidence())["v1_bottleneck"]
    rows = [
        [k["stage"], _code_cell(k["kernel"]), k["sol_dram_pct"], k["sol_sm_pct"], k["achieved_occupancy"], k["bound"]]
        for k in data["ncu_kernels"]
    ]
    cell_styles = {}
    for r_idx, k in enumerate(data["ncu_kernels"]):
        if "S5" in k["stage"]:
            cell_styles[(r_idx, 4)] = STYLE_WARN
            cell_styles[(r_idx, 5)] = STYLE_WARN
    return render_html_table(
        ["Stage", "Kernel chính", "SOL DRAM", "SOL SM", "Occupancy", "Phân loại"],
        rows,
        align=["left", "left", "right", "right", "right", "left"],
        cell_styles=cell_styles,
        note=f"Bằng chứng NCU V1 trên Tesla T4 (ngày {data['date']}): {data['note']}",
    )


def v2_profiling_html(evidence=None):
    data = (evidence or load_evidence())["v2_profiling"]
    nsys_rows = [
        [r["config"], r["compute_hypotheses"], r["refit_homography"], r["gather_b_kernel"]]
        for r in data["nsys_kernels"]
    ]
    nsys_styles = {}
    for r_idx, r in enumerate(data["nsys_kernels"]):
        nsys_styles[(r_idx, 1)] = STYLE_HOT
        if "site2/large" in r["config"]:
            nsys_styles[(r_idx, 3)] = STYLE_WARN
    ncu_rows = [
        [_code_cell(r["kernel"]), r["achieved_occupancy"], r["registers_per_thread"], r["dram_throughput"], r["note"]]
        for r in data["ncu_summary"]
    ]
    ncu_styles = {(0, 1): STYLE_WARN, (0, 2): STYLE_WARN}
    return (
        render_html_table(
            ["Cấu hình (NSYS)", "compute_hypotheses", "refit_homography", "gather_b_kernel (S6)"],
            nsys_rows,
            align=["left", "right", "right", "right"],
            cell_styles=nsys_styles,
            note=f"Profiling V2 trên Tesla T4 (ngày {data['date']}): {data['scope']} {data['caveat']}",
        )
        + render_html_table(
            ["Kernel (NCU)", "Achieved occupancy", "Reg/thread", "DRAM throughput", "Ghi chú"],
            ncu_rows,
            align=["left", "right", "right", "right", "left"],
            cell_styles=ncu_styles,
        )
    )


def v3_profiling_html(evidence=None):
    data = (evidence or load_evidence())["v3_profiling"]
    nsys_rows = [
        [r["config"], r["compute_ms"], r["compute_share"], r["launches"], r["gather_b_ms"]]
        for r in data["nsys_compare"]
    ]
    nsys_styles = {(r_idx, 1): STYLE_BEST for r_idx in range(len(nsys_rows))}
    nsys_styles.update({(r_idx, 3): STYLE_ACCENT for r_idx in range(len(nsys_rows))})
    ncu_rows = [[r["metric"], r["v2"], r["v3"]] for r in data["ncu_compare_site1_medium"]]
    ncu_styles = {}
    for r_idx, r in enumerate(data["ncu_compare_site1_medium"]):
        if any(k in r["metric"].lower() for k in ("occupancy", "throughput", "duration", "cycles")):
            ncu_styles[(r_idx, 2)] = STYLE_BEST
        elif any(k in r["metric"].lower() for k in ("barrier", "active")):
            ncu_styles[(r_idx, 2)] = STYLE_WARN
    return (
        render_html_table(
            ["Cấu hình (NSYS)", "compute_hypotheses V2→V3 (ms)", "Tỷ trọng V2→V3", "Số launch", "gather_b V2→V3 (ms)"],
            nsys_rows,
            align=["left", "right", "right", "right", "right"],
            cell_styles=nsys_styles,
            note=f"Profiling V2 → V3 trên Tesla T4 (ngày {data['date']}): {data['scope']} {data['caveat']}",
        )
        + render_html_table(
            ["Chỉ số NCU (site1/medium, compute_hypotheses)", "V2", "V3"],
            ncu_rows,
            align=["left", "right", "right"],
            cell_styles=ncu_styles,
        )
    )


def v4_profiling_html(evidence=None):
    data = (evidence or load_evidence())["v4_profiling"]
    nsys_rows = [
        [r["config"], r["v3_clear_ms"], r["v3_copy_a_ms"], r["v3_gather_b_ms"], r["v3_sum_ms"], r["v4_render_ms"]]
        for r in data["nsys_s6"]
    ]
    nsys_styles = {(r_idx, 5): STYLE_BEST for r_idx in range(len(nsys_rows))}
    ncu_rows = [
        [r["config"], r["v3_read_mb"], r["v4_read_mb"], r["v3_write_mb"], r["v4_write_mb"], r["delta"]]
        for r in data["ncu_dram"]
    ]
    ncu_styles = {(r_idx, 5): STYLE_WARN for r_idx in range(len(ncu_rows))}
    det = data["site2_large_kernel_details"]
    return (
        render_html_table(
            ["Cấu hình (NSYS S6)", "V3 clear (ms)", "V3 copy A (ms)", "V3 gather B (ms)", "V3 tổng (ms)", "V4 render (ms)"],
            nsys_rows,
            align=["left", "right", "right", "right", "right", "right"],
            cell_styles=nsys_styles,
            note=f"Profiling S6 V3 → V4 trên Tesla T4 (ngày {data['date']}): {data['scope']} {data['caveat']}",
        )
        + render_html_table(
            ["Cấu hình (NCU DRAM)", "V3 đọc (MB)", "V4 đọc (MB)", "V3 ghi (MB)", "V4 ghi (MB)", "Đổi đọc+ghi"],
            ncu_rows,
            align=["left", "right", "right", "right", "right", "right"],
            cell_styles=ncu_styles,
        )
        + _footnote_html(
            f"<em>Chi tiết NCU tại <code>site2/large</code>:</em> V3 <code>gather_b</code> ({html.escape(det['v3_gather_b'])}); "
            f"V4 <code>render_canvas</code> ({html.escape(det['v4_render'])})."
        )
    )


def v5_profiling_html(evidence=None):
    data = (evidence or load_evidence())["v5_profiling"]
    rows = [
        [r["config"], r["mode"], r["h2d_to_s4_ms"], r["overlap_ms"], r["overlap_pct"], r["streams"], r["peak_vram_mib"]]
        for r in data["nsys_overlap"]
    ]
    cell_styles, row_styles = {}, {}
    for r_idx, r in enumerate(data["nsys_overlap"]):
        if r["mode"] == "V5 Dual":
            row_styles[r_idx] = "background:#f0fdf4;"
            cell_styles[(r_idx, 2)] = STYLE_BEST
            cell_styles[(r_idx, 4)] = STYLE_BEST
    return (
        render_html_table(
            ["Cấu hình", "Chế độ", "H2D → S4 (ms)", "Chồng lấn (ms)", "Tỷ lệ chồng lấn", "Số stream", "Peak VRAM (MiB)"],
            rows,
            align=["left", "left", "right", "right", "right", "right", "right"],
            cell_styles=cell_styles,
            row_styles=row_styles,
            note=f"Profiling NSYS V5 trên Tesla T4 (ngày {data['date']}): {data['scope']} {data['caveat']}",
        )
        + _footnote_html(
            f"<em>Chênh lệch VRAM đỉnh so với V4:</em> <code>{html.escape(data['vram_delta_mib'])} MiB</code> "
            f"trên cả 3 cấu hình <code>large</code> (0 byte rò rỉ sau khi kết thúc)."
        )
    )


def freeze_verification_html(evidence=None):
    data = (evidence or load_evidence())["freeze_verification"]
    rows = [[s["suite"], s["count"], s["result"]] for s in data["suites"]]
    th = data["thresholds"]
    cell_styles = {(r_idx, 2): STYLE_BEST for r_idx in range(len(rows))}
    return (
        render_html_table(
            ["Hạng mục kiểm chứng", "Phạm vi", "Kết quả"],
            rows,
            align=["left", "left", "left"],
            cell_styles=cell_styles,
            note=f"Nghiệm thu hồi quy và an toàn bộ nhớ trên {data['gpu']}:",
        )
        + _footnote_html(
            f"<em>Ngưỡng nghiệm thu:</em> synthetic RMSE {html.escape(th['synthetic_rmse_px'])}, "
            f"Max {html.escape(th['synthetic_max_px'])}, drift giữa phiên bản {html.escape(th['version_drift_px'])}, "
            f"sai lệch RGB {html.escape(th['rgb_tolerance'])}."
        )
    )


def pipeline_diagram_svg():
    """Minimalist neutral-theme vector SVG diagram of the 6-stage pipeline (Colab & PDF safe)."""
    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 980 282" width="100%" style="max-width:980px; display:block; margin:6px auto; background:#ffffff; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','DejaVu Sans',Arial,sans-serif;">
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#475569"/>
    </marker>
    <marker id="arr-muted" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#94a3b8"/>
    </marker>
  </defs>

  <!-- Subtle grouping box for independent branches -->
  <rect x="136" y="42" width="434" height="196" rx="8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.1" stroke-dasharray="5,4"/>
  <text x="148" y="58" font-size="10.5" fill="#64748b" font-style="italic">Hai nhánh S1–S3 độc lập trước S4 (V5 chạy song song trên 2 CUDA stream)</text>

  <!-- Dashed RGB bypass lines (cleanly above & below with label pill masks) -->
  <path d="M 64 72 L 64 20 L 896 20 L 896 108" fill="none" stroke="#94a3b8" stroke-width="1.15" stroke-dasharray="4,3" marker-end="url(#arr-muted)"/>
  <rect x="424" y="10" width="132" height="18" rx="4" fill="#ffffff"/>
  <text x="490" y="23" text-anchor="middle" font-size="10.5" fill="#64748b">RGB gốc ảnh A → S6</text>

  <path d="M 64 222 L 64 262 L 896 262 L 896 174" fill="none" stroke="#94a3b8" stroke-width="1.15" stroke-dasharray="4,3" marker-end="url(#arr-muted)"/>
  <rect x="424" y="252" width="132" height="18" rx="4" fill="#ffffff"/>
  <text x="490" y="265" text-anchor="middle" font-size="10.5" fill="#64748b">RGB gốc ảnh B → S6</text>

  <!-- Input nodes -->
  <rect x="18" y="72" width="92" height="54" rx="6" fill="#f8fafc" stroke="#64748b" stroke-width="1.2"/>
  <text x="64" y="95" text-anchor="middle" font-size="12.5" font-weight="600" fill="#0f172a">Ảnh A</text>
  <text x="64" y="113" text-anchor="middle" font-size="10.5" fill="#475569">RGB trái</text>

  <rect x="18" y="168" width="92" height="54" rx="6" fill="#f8fafc" stroke="#64748b" stroke-width="1.2"/>
  <text x="64" y="191" text-anchor="middle" font-size="12.5" font-weight="600" fill="#0f172a">Ảnh B</text>
  <text x="64" y="209" text-anchor="middle" font-size="10.5" fill="#475569">RGB phải</text>

  <!-- Branch A: S1 -> S2 -> S3 -->
  <rect x="152" y="72" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="211" y="95" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S1 (A)</text>
  <text x="211" y="113" text-anchor="middle" font-size="10.5" fill="#475569">Gray + Gaussian</text>

  <rect x="294" y="72" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="353" y="95" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S2 (A)</text>
  <text x="353" y="113" text-anchor="middle" font-size="10.5" fill="#475569">FAST + top-K</text>

  <rect x="436" y="72" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="495" y="95" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S3 (A)</text>
  <text x="495" y="113" text-anchor="middle" font-size="10.5" fill="#475569">BRIEF 256-bit</text>

  <!-- Branch B: S1 -> S2 -> S3 -->
  <rect x="152" y="168" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="211" y="191" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S1 (B)</text>
  <text x="211" y="209" text-anchor="middle" font-size="10.5" fill="#475569">Gray + Gaussian</text>

  <rect x="294" y="168" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="353" y="191" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S2 (B)</text>
  <text x="353" y="209" text-anchor="middle" font-size="10.5" fill="#475569">FAST + top-K</text>

  <rect x="436" y="168" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="495" y="191" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S3 (B)</text>
  <text x="495" y="209" text-anchor="middle" font-size="10.5" fill="#475569">BRIEF 256-bit</text>

  <!-- Shared stages: S4 -> S5 -> S6 (Output) -->
  <rect x="602" y="114" width="106" height="56" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="655" y="138" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S4 · Match</text>
  <text x="655" y="156" text-anchor="middle" font-size="10.5" fill="#475569">Hamming + Ratio</text>

  <rect x="728" y="114" width="104" height="56" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="780" y="138" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S5 · RANSAC</text>
  <text x="780" y="156" text-anchor="middle" font-size="10.5" fill="#475569">DLT + MSAC</text>

  <rect x="852" y="114" width="110" height="56" rx="6" fill="#eff6ff" stroke="#2563eb" stroke-width="1.5"/>
  <text x="907" y="138" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">S6 → Panorama</text>
  <text x="907" y="156" text-anchor="middle" font-size="10.5" fill="#1d4ed8">Warp &amp; Blend</text>

  <!-- Solid connectors -->
  <line x1="110" y1="99" x2="149" y2="99" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="270" y1="99" x2="291" y2="99" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="412" y1="99" x2="433" y2="99" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>

  <line x1="110" y1="195" x2="149" y2="195" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="270" y1="195" x2="291" y2="195" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="412" y1="195" x2="433" y2="195" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>

  <!-- Clean orthogonal merge into S4 -->
  <path d="M 554 99 L 580 99 L 580 132 L 599 132" fill="none" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <path d="M 554 195 L 580 195 L 580 152 L 599 152" fill="none" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>

  <line x1="708" y1="142" x2="725" y2="142" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="832" y1="142" x2="849" y2="142" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
</svg>"""


def plot_pipeline_diagram(out_path):
    """Draw a minimalist neutral-theme PNG of the 6-stage pipeline (kept for PNG callers/tests)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch

    fig, ax = plt.subplots(figsize=(12.2, 3.6))
    fig.patch.set_facecolor("white")
    ax.set_xlim(0, 12.2)
    ax.set_ylim(0, 3.6)
    ax.axis("off")

    # Subtle container around independent branches
    group = FancyBboxPatch(
        (1.55, 0.50), 5.30, 2.55, boxstyle="round,pad=0.04,rounding_size=0.10",
        facecolor="#f8fafc", edgecolor="#cbd5e1", linewidth=1.0, linestyle="--",
    )
    ax.add_patch(group)
    ax.text(1.70, 2.92, "Hai nhánh S1–S3 độc lập trước S4 (V5 chạy song song trên 2 CUDA stream)",
            ha="left", va="top", fontsize=7.6, color="#64748b", style="italic")

    def box(x, y, w, h, title, sub="", fc="#ffffff", ec="#334155", lw=1.1, tc="#0f172a", sc="#475569"):
        rect = FancyBboxPatch(
            (x, y), w, h, boxstyle="round,pad=0.04,rounding_size=0.08",
            facecolor=fc, edgecolor=ec, linewidth=lw,
        )
        ax.add_patch(rect)
        ax.text(x + w / 2, y + h * 0.63, title, ha="center", va="center", fontsize=9.2, fontweight="bold", color=tc)
        if sub:
            ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center", fontsize=7.8, color=sc)

    def arrow(x1, y1, x2, y2, color="#475569", ls="-"):
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>", color=color, lw=1.15, linestyle=ls, shrinkA=1, shrinkB=1),
        )

    box(0.18, 1.92, 1.05, 0.72, "Ảnh A", "RGB trái", fc="#f8fafc", ec="#64748b")
    box(0.18, 0.72, 1.05, 0.72, "Ảnh B", "RGB phải", fc="#f8fafc", ec="#64748b")

    for y, sfx in ((1.92, "A"), (0.72, "B")):
        box(1.70, y, 1.42, 0.72, f"S1 ({sfx})", "Gray + Gaussian")
        box(3.48, y, 1.42, 0.72, f"S2 ({sfx})", "FAST + top-K")
        box(5.26, y, 1.42, 0.72, f"S3 ({sfx})", "BRIEF 256-bit")
        arrow(1.27, y + 0.36, 1.66, y + 0.36)
        arrow(3.16, y + 0.36, 3.44, y + 0.36)
        arrow(4.94, y + 0.36, 5.22, y + 0.36)

    box(7.24, 1.32, 1.36, 0.74, "S4 · Match", "Hamming + Ratio")
    box(8.92, 1.32, 1.36, 0.74, "S5 · RANSAC", "DLT + MSAC")
    box(10.60, 1.32, 1.42, 0.74, "S6 → Panorama", "Warp & Blend", fc="#eff6ff", ec="#2563eb", lw=1.4, tc="#1e3a8a", sc="#1d4ed8")

    # Orthogonal merges
    ax.plot([6.72, 7.00, 7.00], [2.28, 2.28, 1.82], color="#475569", lw=1.15)
    arrow(7.00, 1.82, 7.20, 1.82)
    ax.plot([6.72, 7.00, 7.00], [1.08, 1.08, 1.56], color="#475569", lw=1.15)
    arrow(7.00, 1.56, 7.20, 1.56)
    arrow(8.64, 1.69, 8.88, 1.69)
    arrow(10.32, 1.69, 10.56, 1.69)

    # Clean dashed RGB bypass with white label box (zero collision)
    ax.plot([0.70, 0.70, 11.31, 11.31], [2.68, 3.36, 3.36, 2.18], linestyle="--", color="#94a3b8", lw=1.05)
    arrow(11.31, 2.24, 11.31, 2.10, color="#94a3b8", ls="--")
    ax.text(6.0, 3.36, " RGB gốc ảnh A → S6 ", ha="center", va="center", fontsize=7.8, color="#64748b",
            bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="none"))

    ax.plot([0.70, 0.70, 11.31, 11.31], [0.68, 0.22, 0.22, 1.20], linestyle="--", color="#94a3b8", lw=1.05)
    arrow(11.31, 1.14, 11.31, 1.28, color="#94a3b8", ls="--")
    ax.text(6.0, 0.22, " RGB gốc ảnh B → S6 ", ha="center", va="center", fontsize=7.8, color="#64748b",
            bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="none"))

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path
