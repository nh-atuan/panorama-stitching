#!/usr/bin/env python3
# Authors: Nguyen Ho Anh Tuan (23120185)
# External source: none

"""Render verified Nsight profiling, regression evidence, and diagrams for Group16_Final.ipynb."""

import json
from pathlib import Path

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
        f"*Profiling V2 → V3 trên Tesla T4 (ngày {data['date']}, source `{data['source_sha']}`):* "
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
        f"*Profiling NSYS V5 trên Tesla T4 (ngày {data['date']}, source `{data['source_sha']}`):* "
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
        f"*Nghiệm thu hồi quy và an toàn bộ nhớ trên {data['gpu']} (source `{data['source_sha']}`):*",
        _md_table(["Hạng mục kiểm chứng", "Phạm vi", "Kết quả"], rows),
        f"*Ngưỡng nghiệm thu:* synthetic RMSE {th['synthetic_rmse_px']}, Max {th['synthetic_max_px']}, "
        f"drift giữa phiên bản {th['version_drift_px']}, sai lệch RGB {th['rgb_tolerance']}.",
    ]
    return "\n\n".join(parts)


def plot_pipeline_diagram(out_path):
    """Draw the 6-stage dual-branch panorama stitching pipeline with matplotlib (Colab & PDF safe)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch

    fig, ax = plt.subplots(figsize=(12.2, 3.6))
    ax.set_xlim(0, 12.2)
    ax.set_ylim(0, 3.6)
    ax.axis("off")

    def box(x, y, w, h, title, sub="", fc="#eef4fb", ec="#2b5b84", lw=1.3):
        rect = FancyBboxPatch(
            (x, y), w, h, boxstyle="round,pad=0.06,rounding_size=0.12",
            facecolor=fc, edgecolor=ec, linewidth=lw,
        )
        ax.add_patch(rect)
        if sub:
            ax.text(x + w / 2, y + h * 0.63, title, ha="center", va="center", fontsize=9.5, fontweight="bold", color="#111")
            ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center", fontsize=8.0, color="#333")
        else:
            ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=9.5, fontweight="bold", color="#111")

    def arrow(x1, y1, x2, y2, ls="-", color="#334155"):
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3, linestyle=ls, shrinkA=2, shrinkB=2),
        )

    # Branch A (top) and Branch B (bottom)
    box(0.15, 2.35, 1.1, 0.85, "Ảnh A", "RGB trái", fc="#f8fafc", ec="#475569")
    box(0.15, 0.45, 1.1, 0.85, "Ảnh B", "RGB phải", fc="#f8fafc", ec="#475569")

    for y, label_suffix in ((2.35, "A"), (0.45, "B")):
        box(1.65, y, 1.4, 0.85, f"S1 ({label_suffix})", "Gray + Gaussian")
        box(3.45, y, 1.4, 0.85, f"S2 ({label_suffix})", "FAST + top-K")
        box(5.25, y, 1.4, 0.85, f"S3 ({label_suffix})", "BRIEF 256-bit")
        arrow(1.25, y + 0.425, 1.65, y + 0.425)
        arrow(3.05, y + 0.425, 3.45, y + 0.425)
        arrow(4.85, y + 0.425, 5.25, y + 0.425)

    # Shared S4 -> S5 -> S6 -> Panorama
    box(7.15, 1.40, 1.35, 0.85, "S4", "Hamming + Ratio", fc="#fef3c7", ec="#b45309")
    box(8.90, 1.40, 1.40, 0.85, "S5", "RANSAC + DLT", fc="#fee2e2", ec="#b91c1c")
    box(10.65, 1.40, 1.40, 0.85, "S6 → Out", "Warp & Blend", fc="#dcfce7", ec="#15803d")

    arrow(6.65, 2.775, 7.15, 1.98)
    arrow(6.65, 0.875, 7.15, 1.67)
    arrow(8.50, 1.825, 8.90, 1.825)
    arrow(10.30, 1.825, 10.65, 1.825)

    # Dashed RGB bypass to S6
    ax.plot([0.70, 0.70, 11.35, 11.35], [3.20, 3.48, 3.48, 2.30], linestyle="--", color="#64748b", lw=1.0)
    arrow(11.35, 2.40, 11.35, 2.25, ls="--", color="#64748b")
    ax.plot([0.70, 0.70, 11.35, 11.35], [0.45, 0.12, 0.12, 1.35], linestyle="--", color="#64748b", lw=1.0)
    arrow(11.35, 1.25, 11.35, 1.40, ls="--", color="#64748b")
    ax.text(6.0, 3.36, "RGB gốc ảnh A → S6", ha="center", va="bottom", fontsize=7.8, color="#475569")
    ax.text(6.0, 0.16, "RGB gốc ảnh B → S6  |  Hai nhánh S1–S3 độc lập trước S4 (V5 chạy song song trên 2 CUDA stream)", ha="center", va="bottom", fontsize=7.8, color="#475569")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path
