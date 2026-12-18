#!/usr/bin/env python3
# Authors: Nguyen Ho Anh Tuan (23120185)
# External source: none

"""Live Nsight Systems / Nsight Compute profiling, V5 stream timeline, and SVG diagram for Group16_Final.ipynb.

Every profiling metric and timeline chart comes strictly from fresh captures on the
current compiled stitch binary in the active session; no historical numbers are bundled.
"""

import csv
import html
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from notebook.final_notebook import (  # noqa: E402
    STYLE_ACCENT, STYLE_BEST, STYLE_HOT, STYLE_SUMMARY, STYLE_WARN, fmt, markdown_table, render_html_table,
)
from run_benchmark import input_paths  # noqa: E402


# ---------------------------------------------------------------- live capture helpers


def _run_cmd(argv, cwd, log_path, timeout=300):
    proc = subprocess.run(
        [str(x) for x in argv], cwd=str(cwd), capture_output=True, text=True, timeout=timeout,
    )
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
    return proc.returncode, proc.stdout, proc.stderr


def _union_duration(intervals):
    if not intervals:
        return 0
    merged_s, merged_e = None, None
    total = 0
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged_s is None:
            merged_s, merged_e = start, end
        elif start <= merged_e:
            merged_e = max(merged_e, end)
        else:
            total += merged_e - merged_s
            merged_s, merged_e = start, end
    if merged_s is not None:
        total += merged_e - merged_s
    return total


def _short_kernel_name(raw_name):
    name = str(raw_name or "kernel")
    if "(" in name:
        name = name.split("(", 1)[0]
    if " " in name:
        name = name.split()[-1]
    if "::" in name:
        name = name.split("::")[-1]
    return name


def analyze_nsys_sqlite(sqlite_path):
    """Extract measured-run kernel summary, S6 passes, Pre-S4 stream overlap, and peak VRAM."""
    sqlite_path = Path(sqlite_path)
    with sqlite3.connect(sqlite_path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        strings = {r["id"]: r["value"] for r in db.execute("SELECT id, value FROM StringIds")} if "StringIds" in tables else {}

        ranges = []
        if "NVTX_EVENTS" in tables:
            ranges = list(db.execute(
                "SELECT n.start, n.end, n.globalTid, coalesce(n.text, s.value) AS label "
                "FROM NVTX_EVENTS n LEFT JOIN StringIds s ON n.textId = s.id "
                "WHERE n.end IS NOT NULL ORDER BY n.start"
            ))

        runtime = {}
        if "CUPTI_ACTIVITY_KIND_RUNTIME" in tables:
            runtime = {
                r["correlationId"]: dict(r)
                for r in db.execute(
                    "SELECT r.*, s.value AS api FROM CUPTI_ACTIVITY_KIND_RUNTIME r "
                    "LEFT JOIN StringIds s ON r.nameId = s.id"
                )
            }

        ops = []
        for table, kind in (
            ("CUPTI_ACTIVITY_KIND_KERNEL", "kernel"),
            ("CUPTI_ACTIVITY_KIND_MEMCPY", "memcpy"),
            ("CUPTI_ACTIVITY_KIND_MEMSET", "memset"),
        ):
            if table not in tables:
                continue
            for row in db.execute(f"SELECT * FROM {table}"):
                op = dict(row)
                api = runtime.get(op.get("correlationId"))
                op["api_start"] = api["start"] if api else op["start"]
                op["api_end"] = api["end"] if api else op["end"]
                op["tid"] = api["globalTid"] if api else None
                op["kind"] = kind
                if kind == "kernel":
                    raw = strings.get(op.get("shortName")) or strings.get(op.get("demangledName")) or "kernel"
                    op["name"] = _short_kernel_name(raw)
                elif kind == "memcpy":
                    ck = op.get("copyKind")
                    op["name"] = "H2D" if ck == 1 else ("D2H" if ck == 2 else f"memcpy({ck})")
                else:
                    op["name"] = "cudaMemset"
                ops.append(op)

        if not ops:
            raise ValueError(f"No GPU CUPTI events found in {sqlite_path}")

        # Locate the last measured run using NVTX S4.match (after the warm-up run).
        s4_ranges = [r for r in ranges if r["label"] == "S4.match"]
        if s4_ranges:
            s4 = s4_ranges[-1]
            s4_ops = [
                op for op in ops
                if s4["start"] <= op["api_start"] <= s4["end"]
                and (s4["globalTid"] is None or op["tid"] is None or op["tid"] == s4["globalTid"])
            ]
            first_s4_gpu = min(op["start"] for op in s4_ops) if s4_ops else s4["start"]
            # Two largest H2D uploads immediately preceding the measured S4.match mark run start.
            h2d_before_s4 = [
                op for op in ops
                if op["kind"] == "memcpy" and op.get("copyKind") == 1 and op["api_start"] < s4["start"]
            ]
            if h2d_before_s4:
                max_bytes = max(op.get("bytes", 0) for op in h2d_before_s4)
                big_h2d = sorted(
                    (op for op in h2d_before_s4 if op.get("bytes", 0) >= max_bytes * 0.5),
                    key=lambda o: o["start"],
                )[-2:]
                t0_gpu = min(op["start"] for op in big_h2d)
            else:
                t0_gpu = min(op["start"] for op in ops)
        else:
            t0_gpu = min(op["start"] for op in ops)
            first_s4_gpu = t0_gpu

        run_ops = [op for op in ops if op["end"] > t0_gpu]
        kernel_stats = {}
        total_kernel_ns = 0
        for op in run_ops:
            if op["kind"] != "kernel":
                continue
            dur = max(0, op["end"] - op["start"])
            total_kernel_ns += dur
            rec = kernel_stats.setdefault(op["name"], {"name": op["name"], "launches": 0, "total_ns": 0})
            rec["launches"] += 1
            rec["total_ns"] += dur

        kernels = sorted(
            (
                {
                    "name": rec["name"],
                    "launches": rec["launches"],
                    "total_ms": rec["total_ns"] / 1e6,
                    "share_pct": (100.0 * rec["total_ns"] / total_kernel_ns) if total_kernel_ns > 0 else 0.0,
                }
                for rec in kernel_stats.values()
            ),
            key=lambda r: r["total_ms"],
            reverse=True,
        )

        # S6 pass summary (after S4 start)
        s6_ops = [op for op in run_ops if op["start"] >= first_s4_gpu]
        s6_clear_ms = sum((op["end"] - op["start"]) for op in s6_ops if op["kind"] == "memset") / 1e6
        s6_copy_a_ms = sum((op["end"] - op["start"]) for op in s6_ops if op["kind"] == "kernel" and "copy_a" in op["name"]) / 1e6
        s6_gather_b_ms = sum((op["end"] - op["start"]) for op in s6_ops if op["kind"] == "kernel" and "gather_b" in op["name"]) / 1e6
        s6_render_ms = sum((op["end"] - op["start"]) for op in s6_ops if op["kind"] == "kernel" and "render_canvas" in op["name"]) / 1e6

        # Pre-S4 stream concurrency & overlap
        pres4_ops = [op for op in run_ops if op["start"] < first_s4_gpu]
        by_stream = {}
        timeline_ops = []
        for op in pres4_ops:
            sid = int(op.get("streamId", -1))
            clamped_s = max(op["start"], t0_gpu)
            clamped_e = min(op["end"], first_s4_gpu)
            if clamped_e <= clamped_s:
                continue
            by_stream.setdefault(sid, []).append((clamped_s, clamped_e))
            timeline_ops.append({
                "stream": sid,
                "start_ms": (clamped_s - t0_gpu) / 1e6,
                "dur_ms": (clamped_e - clamped_s) / 1e6,
                "kind": op["kind"],
                "name": op["name"],
            })

        stream_busy_ns = {sid: _union_duration(iv) for sid, iv in by_stream.items()}
        sum_streams_ns = sum(stream_busy_ns.values())
        union_all_ns = _union_duration([iv for ivs in by_stream.values() for iv in ivs])
        overlap_ns = max(0, sum_streams_ns - union_all_ns)

        # Peak device VRAM from CUDA_GPU_MEMORY_USAGE_EVENTS (memKind=2: Device)
        peak_vram_mib = None
        if "CUDA_GPU_MEMORY_USAGE_EVENTS" in tables:
            allocs = {}
            peak_bytes = 0
            for row in db.execute("SELECT contextId, address, bytes, memoryOperationType FROM CUDA_GPU_MEMORY_USAGE_EVENTS WHERE memKind=2 ORDER BY start"):
                key = (row["contextId"], row["address"])
                if row["memoryOperationType"] == 0:
                    allocs[key] = row["bytes"]
                elif row["memoryOperationType"] == 1:
                    allocs.pop(key, None)
                peak_bytes = max(peak_bytes, sum(allocs.values()))
            if peak_bytes > 0:
                peak_vram_mib = peak_bytes / (1024.0 * 1024.0)

        return {
            "total_kernel_ms": total_kernel_ns / 1e6,
            "kernels": kernels,
            "s6": {
                "clear_ms": s6_clear_ms,
                "copy_a_ms": s6_copy_a_ms,
                "gather_b_ms": s6_gather_b_ms,
                "render_ms": s6_render_ms,
                "v3_sum_ms": s6_clear_ms + s6_copy_a_ms + s6_gather_b_ms,
            },
            "pres4": {
                "h2d_to_s4_ms": max(0.0, (first_s4_gpu - t0_gpu) / 1e6),
                "union_busy_ms": union_all_ns / 1e6,
                "overlap_ms": overlap_ns / 1e6,
                "overlap_pct": (100.0 * overlap_ns / union_all_ns) if union_all_ns > 0 else 0.0,
                "active_streams": len(stream_busy_ns),
                "peak_vram_mib": peak_vram_mib,
                "timeline_ops": timeline_ops,
            },
        }


def _to_float(val):
    if val is None:
        return None
    cleaned = str(val).strip().replace(",", "")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_ncu_csv(csv_text):
    """Parse `ncu --csv` output into per-kernel metric dictionaries."""
    lines = [line for line in csv_text.splitlines() if line.strip() and not line.startswith("==")]
    header_idx = next((i for i, line in enumerate(lines) if "Kernel Name" in line and "Metric Name" in line), None)
    if header_idx is None:
        return {}
    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
    by_kernel = {}
    for row in reader:
        kname = _short_kernel_name(row.get("Kernel Name", ""))
        mname = (row.get("Metric Name") or "").strip()
        mval = (row.get("Metric Value") or "").strip()
        munit = (row.get("Metric Unit") or "").strip()
        if not kname or not mname:
            continue
        rec = by_kernel.setdefault(kname, {"kernel": kname, "metrics": {}})
        rec["metrics"][mname] = {"value": mval, "num": _to_float(mval), "unit": munit}
    return by_kernel


def _metric(kernel_rec, candidates, digits=2, suffix=""):
    metrics = (kernel_rec or {}).get("metrics", {})
    for key in candidates:
        if key in metrics:
            item = metrics[key]
            if item["num"] is not None:
                unit = item["unit"]
                if suffix:
                    return f"{item['num']:.{digits}f}{suffix}"
                return f"{item['num']:.{digits}f} {unit}".strip() if unit else f"{item['num']:.{digits}f}"
            return item["value"]
    return "—"


def _bytes_mb(kernel_rec, candidates):
    metrics = (kernel_rec or {}).get("metrics", {})
    for key in candidates:
        if key in metrics and metrics[key]["num"] is not None:
            num = metrics[key]["num"]
            unit = (metrics[key]["unit"] or "").lower()
            if "gbyte" in unit or unit == "gb":
                return num * 1000.0
            if "mbyte" in unit or unit == "mb":
                return num
            if "kbyte" in unit or unit == "kb":
                return num / 1000.0
            return num / 1e6
    return None


def _capture_nsys(nsys_bin, repo_root, stitch, dataset_dir, out_dir, tag, site, size, flags):
    case_dir = Path(out_dir) / "nsys" / tag
    case_dir.mkdir(parents=True, exist_ok=True)
    left, right = input_paths(dataset_dir, site, size)
    rep_base = case_dir / "capture"
    sqlite_path = case_dir / "capture.sqlite"
    out_img = case_dir / "panorama.jpg"
    rc, _, err = _run_cmd(
        [
            nsys_bin, "profile", "--trace=cuda,nvtx", "--cuda-memory-usage=true",
            "--sample=none", "--cpuctxsw=none", "--force-overwrite=true",
            "-o", rep_base, stitch, left, right, out_img, *flags, "--runs", "1",
        ],
        repo_root, case_dir / "nsys_profile.log", timeout=300,
    )
    if rc != 0 or not rep_base.with_suffix(".nsys-rep").is_file():
        return {"status": "failed", "reason": err.strip().splitlines()[-1] if err.strip() else f"exit {rc}"}
    rc2, _, err2 = _run_cmd(
        [nsys_bin, "export", "--type=sqlite", "--force-overwrite=true", "-o", sqlite_path, rep_base.with_suffix(".nsys-rep")],
        repo_root, case_dir / "nsys_export.log", timeout=180,
    )
    if rc2 != 0 or not sqlite_path.is_file():
        return {"status": "failed", "reason": err2.strip().splitlines()[-1] if err2.strip() else f"export exit {rc2}"}
    try:
        parsed = analyze_nsys_sqlite(sqlite_path)
    except Exception as exc:
        return {"status": "failed", "reason": str(exc)}
    return {
        "status": "ok",
        "site": site,
        "size": size,
        "rep": str(rep_base.with_suffix(".nsys-rep")),
        "sqlite": str(sqlite_path),
        **parsed,
    }


def _capture_ncu(ncu_bin, repo_root, stitch, dataset_dir, out_dir, tag, site, size, flags, kernel_regex):
    case_dir = Path(out_dir) / "ncu" / tag
    case_dir.mkdir(parents=True, exist_ok=True)
    left, right = input_paths(dataset_dir, site, size)
    out_img = case_dir / "panorama.jpg"
    rc, out, err = _run_cmd(
        [
            ncu_bin, "--set", "basic",
            "--metrics", "dram__bytes_read.sum,dram__bytes_write.sum,lts__t_sector_hit_rate.pct",
            "--target-processes", "all",
            "--kernel-name", "regex:" + kernel_regex,
            "--launch-count", "1",
            "--csv",
            stitch, left, right, out_img, *flags, "--runs", "1",
        ],
        repo_root, case_dir / "ncu.log", timeout=240,
    )
    combined = out + "\n" + err
    if "ERR_NVGPUCTRPERM" in combined:
        return {"status": "unavailable", "reason": "ERR_NVGPUCTRPERM (GPU performance counter bị hạn chế quyền)"}
    if rc != 0:
        tail = err.strip().splitlines()[-1] if err.strip() else f"exit {rc}"
        return {"status": "failed", "reason": tail}
    parsed = parse_ncu_csv(out)
    if not parsed:
        return {"status": "failed", "reason": "Không đọc được bảng chỉ số từ đầu ra ncu --csv"}
    return {"status": "ok", "site": site, "size": size, "kernels": parsed}


def run_live_profiling(repo_root, stitch, dataset_dir, out_dir):
    """Collect fresh targeted NSYS and NCU captures on the current compiled stitch binary."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    nsys_bin = shutil.which("nsys")
    ncu_bin = shutil.which("ncu")
    result = {
        "nsys_available": bool(nsys_bin),
        "ncu_available": bool(ncu_bin),
        "nsys": {},
        "ncu": {},
    }

    nsys_jobs = [
        ("v1_site1_medium", "site1", "medium", ["--version", "1"]),
        ("v2_site1_medium", "site1", "medium", ["--version", "2"]),
        ("v3_site1_medium", "site1", "medium", ["--version", "3"]),
        ("v3_site2_large", "site2", "large", ["--version", "3"]),
        ("v4_site1_large", "site1", "large", ["--version", "4"]),
        ("v4_site2_large", "site2", "large", ["--version", "4"]),
        ("v4_site3_large", "site3", "large", ["--version", "4"]),
        ("v5_seq_site1_large", "site1", "large", ["--version", "5", "--v5-schedule", "sequential"]),
        ("v5_dual_site1_large", "site1", "large", ["--version", "5", "--v5-schedule", "dual"]),
        ("v5_seq_site2_large", "site2", "large", ["--version", "5", "--v5-schedule", "sequential"]),
        ("v5_dual_site2_large", "site2", "large", ["--version", "5", "--v5-schedule", "dual"]),
        ("v5_seq_site3_large", "site3", "large", ["--version", "5", "--v5-schedule", "sequential"]),
        ("v5_dual_site3_large", "site3", "large", ["--version", "5", "--v5-schedule", "dual"]),
    ]
    if nsys_bin:
        for tag, site, size, flags in nsys_jobs:
            result["nsys"][tag] = _capture_nsys(nsys_bin, repo_root, stitch, dataset_dir, out_dir, tag, site, size, flags)

    ncu_jobs = [
        ("v1_s5", "site1", "medium", ["--version", "1"], "compute_hypotheses"),
        ("v2_s5", "site1", "medium", ["--version", "2"], "compute_hypotheses"),
        ("v3_s5", "site1", "medium", ["--version", "3"], "compute_hypotheses"),
        ("v3_s6_copy_a", "site2", "large", ["--version", "3"], "copy_a_kernel"),
        ("v3_s6_gather_b", "site2", "large", ["--version", "3"], "gather_b_kernel"),
        ("v4_s6_render", "site2", "large", ["--version", "4"], "render_canvas_kernel"),
        ("v5_s2_bitonic", "site2", "large", ["--version", "5", "--v5-schedule", "dual"], "v5_bitonic_shared_init_kernel"),
    ]
    if ncu_bin:
        ncu_perm_blocked = False
        for tag, site, size, flags, kregex in ncu_jobs:
            if ncu_perm_blocked:
                result["ncu"][tag] = {"status": "unavailable", "reason": "Bỏ qua sau khi gặp ERR_NVGPUCTRPERM"}
                continue
            rec = _capture_ncu(ncu_bin, repo_root, stitch, dataset_dir, out_dir, tag, site, size, flags, kregex)
            result["ncu"][tag] = rec
            if rec.get("status") == "unavailable":
                ncu_perm_blocked = True

    summary_copy = {
        "nsys_available": result["nsys_available"],
        "ncu_available": result["ncu_available"],
        "nsys_status": {k: v.get("status") for k, v in result["nsys"].items()},
        "ncu_status": {k: v.get("status") for k, v in result["ncu"].items()},
    }
    (out_dir / "live_profiling_summary.json").write_text(
        json.dumps(summary_copy, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    return result


# ---------------------------------------------------------------- live HTML renderers


def _code_cell(text):
    return ("raw", f'<code style="font-size:11.5px; color:#0f172a;">{html.escape(str(text))}</code>')


def _status_box(message):
    return (
        '<div style="padding:8px 12px; margin:6px 0; background:#f8fafc; border:1px solid #cbd5e1; '
        'border-radius:6px; font-size:12.5px; color:#475569;">'
        f'{html.escape(message)}</div>'
    )


def _find_kernel_row(nsys_rec, substring):
    for k in (nsys_rec or {}).get("kernels", []):
        if substring in k["name"]:
            return k
    return None


def _first_ncu_kernel(ncu_rec):
    kernels = (ncu_rec or {}).get("kernels", {})
    return next(iter(kernels.values()), None)


def _ncu_summary_row(label, ncu_rec):
    k = _first_ncu_kernel(ncu_rec)
    if not k:
        reason = (ncu_rec or {}).get("reason", "không khả dụng")
        return [label, "—", "—", "—", "—", "—", reason]
    occ = _metric(k, ("Achieved Occupancy",), 2, "%")
    sm = _metric(k, ("Compute (SM) Throughput",), 2, "%")
    dram = _metric(k, ("DRAM Throughput", "Memory Throughput"), 2, "%")
    regs = _metric(k, ("Registers Per Thread",), 0)
    grid_block = f"{_metric(k, ('Grid Size',), 0)} / {_metric(k, ('Block Size',), 0)}"
    dur = _metric(k, ("Duration",), 2)
    return [label, _code_cell(k["kernel"]), occ, sm, dram, regs, f"{grid_block} ({dur})"]


def v1_live_profiling_html(profiling):
    """Live NSYS top kernels + NCU metrics for V1 on site1/medium."""
    parts = []
    nsys = profiling.get("nsys", {}).get("v1_site1_medium")
    if nsys and nsys.get("status") == "ok":
        top = nsys["kernels"][:6]
        rows = [[_code_cell(k["name"]), k["launches"], fmt(k["total_ms"]), f"{k['share_pct']:.1f}%"] for k in top]
        styles = {(0, 2): STYLE_HOT, (0, 3): STYLE_WARN} if rows else {}
        parts.append(render_html_table(
            ["Kernel (NSYS live · V1 · site1/medium)", "Số launch", "Tổng thời gian (ms)", "Tỷ trọng kernel"],
            rows, align=["left", "right", "right", "right"], cell_styles=styles,
        ))
    else:
        parts.append(_status_box("NSYS không khả dụng hoặc chưa thu được trace V1 trong môi trường này."))

    ncu = profiling.get("ncu", {}).get("v1_s5")
    if ncu and ncu.get("status") == "ok":
        row = _ncu_summary_row("V1 · site1/medium", ncu)
        parts.append(render_html_table(
            ["Cấu hình (NCU live)", "Kernel S5", "Achieved occupancy", "SM throughput", "DRAM throughput", "Reg/thread", "Grid / Block (Duration)"],
            [row], align=["left", "left", "right", "right", "right", "right", "right"],
            cell_styles={(0, 2): STYLE_WARN},
        ))
    elif ncu:
        parts.append(_status_box(f"NCU V1 chưa thu được trong phiên này: {ncu.get('reason', 'không khả dụng')}"))
    return "".join(parts)


def v2_live_profiling_html(profiling):
    """Live NSYS top kernels + NCU metrics for V2 on site1/medium."""
    parts = []
    nsys = profiling.get("nsys", {}).get("v2_site1_medium")
    if nsys and nsys.get("status") == "ok":
        top = nsys["kernels"][:6]
        rows = [[_code_cell(k["name"]), k["launches"], fmt(k["total_ms"]), f"{k['share_pct']:.1f}%"] for k in top]
        styles = {(0, 1): STYLE_WARN, (0, 2): STYLE_HOT, (0, 3): STYLE_WARN} if rows else {}
        parts.append(render_html_table(
            ["Kernel (NSYS live · V2 · site1/medium)", "Số launch", "Tổng thời gian (ms)", "Tỷ trọng kernel"],
            rows, align=["left", "right", "right", "right"], cell_styles=styles,
        ))
    else:
        parts.append(_status_box("NSYS không khả dụng hoặc chưa thu được trace V2 trong môi trường này."))

    ncu = profiling.get("ncu", {}).get("v2_s5")
    if ncu and ncu.get("status") == "ok":
        row = _ncu_summary_row("V2 · site1/medium", ncu)
        parts.append(render_html_table(
            ["Cấu hình (NCU live)", "Kernel S5", "Achieved occupancy", "SM throughput", "DRAM throughput", "Reg/thread", "Grid / Block (Duration)"],
            [row], align=["left", "left", "right", "right", "right", "right", "right"],
            cell_styles={(0, 2): STYLE_WARN, (0, 5): STYLE_WARN},
        ))
    elif ncu:
        parts.append(_status_box(f"NCU V2 chưa thu được trong phiên này: {ncu.get('reason', 'không khả dụng')}"))
    return "".join(parts)


def v3_live_profiling_html(profiling):
    """Live NSYS and NCU comparison V2 -> V3 for compute_hypotheses on site1/medium."""
    parts = []
    n2 = profiling.get("nsys", {}).get("v2_site1_medium")
    n3 = profiling.get("nsys", {}).get("v3_site1_medium")
    if n2 and n3 and n2.get("status") == "ok" and n3.get("status") == "ok":
        k2 = _find_kernel_row(n2, "compute_hypotheses")
        k3 = _find_kernel_row(n3, "compute_hypotheses")
        if k2 and k3:
            rows = [
                ["V2 (lô 32 block)", k2["launches"], fmt(k2["total_ms"]), f"{k2['share_pct']:.1f}%", fmt(n2["total_kernel_ms"])],
                ["V3 (lô 128 block)", k3["launches"], fmt(k3["total_ms"]), f"{k3['share_pct']:.1f}%", fmt(n3["total_kernel_ms"])],
            ]
            styles = {(1, 1): STYLE_ACCENT, (1, 2): STYLE_BEST, (1, 4): STYLE_BEST}
            parts.append(render_html_table(
                ["Phiên bản (NSYS live · site1/medium)", "Số launch compute_hypotheses", "Thời gian compute_hypotheses (ms)", "Tỷ trọng kernel", "Tổng kernel (ms)"],
                rows, align=["left", "right", "right", "right", "right"], cell_styles=styles,
            ))
    else:
        parts.append(_status_box("NSYS V2/V3 chưa sẵn sàng trong môi trường này."))

    c2 = profiling.get("ncu", {}).get("v2_s5")
    c3 = profiling.get("ncu", {}).get("v3_s5")
    if c2 and c3 and c2.get("status") == "ok" and c3.get("status") == "ok":
        rows = [_ncu_summary_row("V2 · site1/medium", c2), _ncu_summary_row("V3 · site1/medium", c3)]
        styles = {(1, 2): STYLE_BEST, (1, 3): STYLE_BEST}
        parts.append(render_html_table(
            ["Phiên bản (NCU live)", "Kernel S5", "Achieved occupancy", "SM throughput", "DRAM throughput", "Reg/thread", "Grid / Block (Duration)"],
            rows, align=["left", "left", "right", "right", "right", "right", "right"], cell_styles=styles,
        ))
    elif c3:
        parts.append(_status_box(f"NCU V2 → V3 chưa thu được trong phiên này: {c3.get('reason', 'không khả dụng')}"))
    return "".join(parts)


def v4_live_profiling_html(profiling):
    """Live NSYS S6 passes and NCU DRAM/L2 comparison V3 -> V4 on site2/large."""
    parts = []
    n3 = profiling.get("nsys", {}).get("v3_site2_large")
    n4 = profiling.get("nsys", {}).get("v4_site2_large")
    if n3 and n4 and n3.get("status") == "ok" and n4.get("status") == "ok":
        s3, s4 = n3["s6"], n4["s6"]
        rows = [[
            "site2/large",
            fmt(s3["clear_ms"], 3), fmt(s3["copy_a_ms"], 3), fmt(s3["gather_b_ms"], 3),
            fmt(s3["v3_sum_ms"], 3), fmt(s4["render_ms"], 3),
        ]]
        styles = {(0, 5): STYLE_BEST if s4["render_ms"] <= s3["v3_sum_ms"] else STYLE_WARN}
        parts.append(render_html_table(
            ["Cấu hình (NSYS live · S6)", "V3 memset (ms)", "V3 copy_a (ms)", "V3 gather_b (ms)", "V3 tổng 3 lượt (ms)", "V4 render_canvas (ms)"],
            rows, align=["left", "right", "right", "right", "right", "right"], cell_styles=styles,
        ))
    else:
        parts.append(_status_box("NSYS V3/V4 trên site2/large chưa sẵn sàng trong môi trường này."))

    c_copy = profiling.get("ncu", {}).get("v3_s6_copy_a")
    c_gather = profiling.get("ncu", {}).get("v3_s6_gather_b")
    c_render = profiling.get("ncu", {}).get("v4_s6_render")
    if c_copy and c_gather and c_render and all(x.get("status") == "ok" for x in (c_copy, c_gather, c_render)):
        k_copy, k_gather, k_render = _first_ncu_kernel(c_copy), _first_ncu_kernel(c_gather), _first_ncu_kernel(c_render)
        rows = []
        for tag, k in (("V3 · copy_a_kernel", k_copy), ("V3 · gather_b_kernel", k_gather), ("V4 · render_canvas_kernel", k_render)):
            rb = _bytes_mb(k, ("dram__bytes_read.sum",))
            wb = _bytes_mb(k, ("dram__bytes_write.sum",))
            l2 = _metric(k, ("lts__t_sector_hit_rate.pct", "L2 Hit Rate"), 2, "%")
            occ = _metric(k, ("Achieved Occupancy",), 2, "%")
            regs = _metric(k, ("Registers Per Thread",), 0)
            rows.append([tag, occ, regs, l2, fmt(rb), fmt(wb)])
        parts.append(render_html_table(
            ["Kernel S6 (NCU live · site2/large)", "Achieved occupancy", "Reg/thread", "L2 Hit Rate", "DRAM đọc (MB)", "DRAM ghi (MB)"],
            rows, align=["left", "right", "right", "right", "right", "right"],
            note="NCU không bao phủ bước cudaMemsetAsync xóa canvas của V3; số liệu chỉ phản ánh các kernel CUDA được lấy mẫu trực tiếp.",
        ))
    elif c_render:
        parts.append(_status_box(f"NCU S6 V3 → V4 chưa thu được trong phiên này: {c_render.get('reason', 'không khả dụng')}"))
    return "".join(parts)


def v5_live_profiling_html(profiling):
    """Live NSYS stream overlap & Peak VRAM table (V4, V5 Seq, V5 Dual) + V5 S2 bitonic NCU."""
    parts = []
    nsys_map = profiling.get("nsys", {})
    rows, cell_styles, row_styles = [], {}, {}
    for site in ("site1", "site2", "site3"):
        for mode_label, key in (
            ("V4 (1 stream)", f"v4_{site}_large"),
            ("V5 Sequential", f"v5_seq_{site}_large"),
            ("V5 Dual (2 stream)", f"v5_dual_{site}_large"),
        ):
            rec = nsys_map.get(key)
            if not rec or rec.get("status") != "ok":
                continue
            p = rec["pres4"]
            r_idx = len(rows)
            rows.append([
                f"{site}/large", mode_label,
                fmt(p["h2d_to_s4_ms"], 3), fmt(p["overlap_ms"], 3),
                f"{p['overlap_pct']:.1f}%", p["active_streams"],
                fmt(p["peak_vram_mib"], 2),
            ])
            if "Dual" in mode_label:
                row_styles[r_idx] = "background:#f0fdf4;"
                cell_styles[(r_idx, 2)] = STYLE_BEST
                cell_styles[(r_idx, 4)] = STYLE_BEST
    if rows:
        parts.append(render_html_table(
            ["Cấu hình (NSYS live)", "Chế độ", "H2D → S4 (ms)", "Chồng lấn (ms)", "Tỷ lệ chồng lấn", "Stream Pre-S4", "Peak VRAM (MiB)"],
            rows, align=["left", "left", "right", "right", "right", "right", "right"],
            cell_styles=cell_styles, row_styles=row_styles,
        ))
    else:
        parts.append(_status_box("NSYS V5 chưa sẵn sàng trong môi trường này."))

    c_bit = profiling.get("ncu", {}).get("v5_s2_bitonic")
    if c_bit and c_bit.get("status") == "ok":
        row = _ncu_summary_row("V5 · S2 shared bitonic", c_bit)
        parts.append(render_html_table(
            ["Cấu hình (NCU live)", "Kernel S2", "Achieved occupancy", "SM throughput", "DRAM throughput", "Reg/thread", "Grid / Block (Duration)"],
            [row], align=["left", "left", "right", "right", "right", "right", "right"],
            cell_styles={(0, 2): STYLE_ACCENT},
        ))
    return "".join(parts)


def _ncu_summary_row_md(label, ncu_rec):
    k = _first_ncu_kernel(ncu_rec)
    if not k:
        reason = (ncu_rec or {}).get("reason", "không khả dụng")
        return [label, "—", "—", "—", "—", "—", reason]
    occ = _metric(k, ("Achieved Occupancy",), 2, "%")
    sm = _metric(k, ("Compute (SM) Throughput",), 2, "%")
    dram = _metric(k, ("DRAM Throughput", "Memory Throughput"), 2, "%")
    regs = _metric(k, ("Registers Per Thread",), 0)
    grid_block = f"{_metric(k, ('Grid Size',), 0)} / {_metric(k, ('Block Size',), 0)}"
    dur = _metric(k, ("Duration",), 2)
    return [label, f"`{k['kernel']}`", occ, sm, dram, regs, f"{grid_block} ({dur})"]


def v1_live_profiling_markdown(profiling):
    """Default Markdown live NSYS + NCU profiling tables for V1 on site1/medium."""
    parts = []
    nsys = profiling.get("nsys", {}).get("v1_site1_medium")
    if nsys and nsys.get("status") == "ok":
        rows = [[f"`{k['name']}`", str(k["launches"]), fmt(k["total_ms"]), f"{k['share_pct']:.1f}%"] for k in nsys["kernels"][:6]]
        parts.append(markdown_table(["Kernel (NSYS · V1 · site1/medium)", "Số launch", "Tổng thời gian (ms)", "Tỷ trọng kernel"], rows))
    else:
        parts.append("*NSYS chưa khả dụng trong môi trường này.*")

    ncu = profiling.get("ncu", {}).get("v1_s5")
    if ncu and ncu.get("status") == "ok":
        parts.append(markdown_table(
            ["Cấu hình (NCU)", "Kernel S5", "Achieved occupancy", "SM throughput", "DRAM throughput", "Reg/thread", "Grid / Block (Duration)"],
            [_ncu_summary_row_md("V1 · site1/medium", ncu)],
        ))
    elif ncu:
        parts.append(f"*NCU V1 chưa thu được: {ncu.get('reason', 'không khả dụng')}*")
    return "\n\n".join(parts)


def v2_live_profiling_markdown(profiling):
    """Default Markdown live NSYS + NCU profiling tables for V2 on site1/medium."""
    parts = []
    nsys = profiling.get("nsys", {}).get("v2_site1_medium")
    if nsys and nsys.get("status") == "ok":
        rows = [[f"`{k['name']}`", str(k["launches"]), fmt(k["total_ms"]), f"{k['share_pct']:.1f}%"] for k in nsys["kernels"][:6]]
        parts.append(markdown_table(["Kernel (NSYS · V2 · site1/medium)", "Số launch", "Tổng thời gian (ms)", "Tỷ trọng kernel"], rows))
    else:
        parts.append("*NSYS chưa khả dụng trong môi trường này.*")

    ncu = profiling.get("ncu", {}).get("v2_s5")
    if ncu and ncu.get("status") == "ok":
        parts.append(markdown_table(
            ["Cấu hình (NCU)", "Kernel S5", "Achieved occupancy", "SM throughput", "DRAM throughput", "Reg/thread", "Grid / Block (Duration)"],
            [_ncu_summary_row_md("V2 · site1/medium", ncu)],
        ))
    elif ncu:
        parts.append(f"*NCU V2 chưa thu được: {ncu.get('reason', 'không khả dụng')}*")
    return "\n\n".join(parts)


def v3_live_profiling_markdown(profiling):
    """Default Markdown live NSYS + NCU comparison V2 -> V3 on site1/medium."""
    parts = []
    n2 = profiling.get("nsys", {}).get("v2_site1_medium")
    n3 = profiling.get("nsys", {}).get("v3_site1_medium")
    if n2 and n3 and n2.get("status") == "ok" and n3.get("status") == "ok":
        k2, k3 = _find_kernel_row(n2, "compute_hypotheses"), _find_kernel_row(n3, "compute_hypotheses")
        if k2 and k3:
            rows = [
                ["V2 (lô 32 block)", str(k2["launches"]), fmt(k2["total_ms"]), f"{k2['share_pct']:.1f}%", fmt(n2["total_kernel_ms"])],
                ["V3 (lô 128 block)", str(k3["launches"]), fmt(k3["total_ms"]), f"{k3['share_pct']:.1f}%", fmt(n3["total_kernel_ms"])],
            ]
            parts.append(markdown_table(
                ["Phiên bản (NSYS · site1/medium)", "Số launch compute_hypotheses", "Thời gian compute_hypotheses (ms)", "Tỷ trọng kernel", "Tổng kernel (ms)"],
                rows,
            ))
    else:
        parts.append("*NSYS V2/V3 chưa sẵn sàng trong môi trường này.*")

    c2 = profiling.get("ncu", {}).get("v2_s5")
    c3 = profiling.get("ncu", {}).get("v3_s5")
    if c2 and c3 and c2.get("status") == "ok" and c3.get("status") == "ok":
        parts.append(markdown_table(
            ["Phiên bản (NCU)", "Kernel S5", "Achieved occupancy", "SM throughput", "DRAM throughput", "Reg/thread", "Grid / Block (Duration)"],
            [_ncu_summary_row_md("V2 · site1/medium", c2), _ncu_summary_row_md("V3 · site1/medium", c3)],
        ))
    elif c3:
        parts.append(f"*NCU V2 → V3 chưa thu được: {c3.get('reason', 'không khả dụng')}*")
    return "\n\n".join(parts)


def v3_s6_bottleneck_markdown(profiling):
    """Default Markdown live NSYS + NCU bottleneck evidence for V3 S6 on site2/large."""
    parts = []
    n3 = profiling.get("nsys", {}).get("v3_site2_large")
    if n3 and n3.get("status") == "ok":
        s3 = n3["s6"]
        parts.append(markdown_table(
            ["Cấu hình (NSYS · V3 · S6)", "cudaMemsetAsync (ms)", "copy_a_kernel (ms)", "gather_b_kernel (ms)", "Tổng 3 lượt S6 (ms)"],
            [["site2/large", fmt(s3["clear_ms"], 3), fmt(s3["copy_a_ms"], 3), fmt(s3["gather_b_ms"], 3), fmt(s3["v3_sum_ms"], 3)]],
        ))
    else:
        parts.append("*NSYS S6 của V3 trên site2/large chưa sẵn sàng trong môi trường này.*")

    c_copy = profiling.get("ncu", {}).get("v3_s6_copy_a")
    c_gather = profiling.get("ncu", {}).get("v3_s6_gather_b")
    if c_copy and c_gather and c_copy.get("status") == "ok" and c_gather.get("status") == "ok":
        rows = []
        for tag, rec in (("V3 · copy_a_kernel", c_copy), ("V3 · gather_b_kernel", c_gather)):
            k = _first_ncu_kernel(rec)
            rows.append([
                tag,
                _metric(k, ("Achieved Occupancy",), 2, "%"),
                _metric(k, ("Registers Per Thread",), 0),
                _metric(k, ("lts__t_sector_hit_rate.pct", "L2 Hit Rate"), 2, "%"),
                fmt(_bytes_mb(k, ("dram__bytes_read.sum",))),
                fmt(_bytes_mb(k, ("dram__bytes_write.sum",))),
            ])
        parts.append(markdown_table(
            ["Kernel S6 của V3 (NCU · site2/large)", "Achieved occupancy", "Reg/thread", "L2 Hit Rate", "DRAM đọc (MB)", "DRAM ghi (MB)"],
            rows,
        ))
    elif c_gather:
        parts.append(f"*NCU S6 của V3 chưa thu được: {c_gather.get('reason', 'không khả dụng')}*")
    return "\n\n".join(parts)


def v4_pres4_bottleneck_markdown(profiling):
    """Default Markdown live NSYS bottleneck evidence for V4 Pre-S4 serialization and S2 bitonic sort."""
    nsys_map = profiling.get("nsys", {})
    rows = []
    for site in ("site1", "site2", "site3"):
        rec = nsys_map.get(f"v4_{site}_large")
        if not rec or rec.get("status") != "ok":
            continue
        p = rec["pres4"]
        bitonic = _find_kernel_row(rec, "bitonic_step_kernel")
        b_launches = str(bitonic["launches"]) if bitonic else "—"
        b_ms = fmt(bitonic["total_ms"], 3) if bitonic else "—"
        rows.append([
            f"{site}/large",
            fmt(p["h2d_to_s4_ms"], 3),
            str(p["active_streams"]),
            f"{p['overlap_pct']:.1f}%",
            b_launches,
            b_ms,
            fmt(p["peak_vram_mib"], 2),
        ])
    if rows:
        return markdown_table(
            ["Cấu hình (NSYS · V4)", "H2D → S4 (ms)", "Stream Pre-S4", "Chồng lấn", "Số launch bitonic_step", "Thời gian bitonic_step (ms)", "Peak VRAM (MiB)"],
            rows,
        )
    return "*NSYS Pre-S4 của V4 chưa sẵn sàng trong môi trường này.*"


def v4_live_profiling_markdown(profiling):
    """Default Markdown live NSYS + NCU S6 comparison V3 -> V4 on site2/large."""
    parts = []
    n3 = profiling.get("nsys", {}).get("v3_site2_large")
    n4 = profiling.get("nsys", {}).get("v4_site2_large")
    if n3 and n4 and n3.get("status") == "ok" and n4.get("status") == "ok":
        s3, s4 = n3["s6"], n4["s6"]
        parts.append(markdown_table(
            ["Cấu hình (NSYS · S6)", "V3 memset (ms)", "V3 copy_a (ms)", "V3 gather_b (ms)", "V3 tổng 3 lượt (ms)", "V4 render_canvas (ms)"],
            [["site2/large", fmt(s3["clear_ms"], 3), fmt(s3["copy_a_ms"], 3), fmt(s3["gather_b_ms"], 3), fmt(s3["v3_sum_ms"], 3), fmt(s4["render_ms"], 3)]],
        ))
    else:
        parts.append("*NSYS V3/V4 trên site2/large chưa sẵn sàng trong môi trường này.*")

    c_copy = profiling.get("ncu", {}).get("v3_s6_copy_a")
    c_gather = profiling.get("ncu", {}).get("v3_s6_gather_b")
    c_render = profiling.get("ncu", {}).get("v4_s6_render")
    if c_copy and c_gather and c_render and all(x.get("status") == "ok" for x in (c_copy, c_gather, c_render)):
        rows = []
        for tag, rec in (("V3 · copy_a_kernel", c_copy), ("V3 · gather_b_kernel", c_gather), ("V4 · render_canvas_kernel", c_render)):
            k = _first_ncu_kernel(rec)
            rows.append([
                tag,
                _metric(k, ("Achieved Occupancy",), 2, "%"),
                _metric(k, ("Registers Per Thread",), 0),
                _metric(k, ("lts__t_sector_hit_rate.pct", "L2 Hit Rate"), 2, "%"),
                fmt(_bytes_mb(k, ("dram__bytes_read.sum",))),
                fmt(_bytes_mb(k, ("dram__bytes_write.sum",))),
            ])
        parts.append(markdown_table(
            ["Kernel S6 (NCU · site2/large)", "Achieved occupancy", "Reg/thread", "L2 Hit Rate", "DRAM đọc (MB)", "DRAM ghi (MB)"],
            rows,
        ))
        parts.append("*Lưu ý: NCU không bao phủ bước `cudaMemsetAsync` xóa canvas của V3; số liệu phản ánh các kernel CUDA được lấy mẫu trực tiếp.*")
    elif c_render:
        parts.append(f"*NCU S6 V3 → V4 chưa thu được: {c_render.get('reason', 'không khả dụng')}*")
    return "\n\n".join(parts)


def v5_live_profiling_markdown(profiling):
    """Default Markdown live NSYS overlap & Peak VRAM + NCU S2 bitonic tables for V5."""
    parts = []
    nsys_map = profiling.get("nsys", {})
    rows = []
    for site in ("site1", "site2", "site3"):
        for mode_label, key in (
            ("V4 (1 stream)", f"v4_{site}_large"),
            ("V5 Sequential", f"v5_seq_{site}_large"),
            ("V5 Dual (2 stream)", f"v5_dual_{site}_large"),
        ):
            rec = nsys_map.get(key)
            if not rec or rec.get("status") != "ok":
                continue
            p = rec["pres4"]
            rows.append([
                f"{site}/large", mode_label,
                fmt(p["h2d_to_s4_ms"], 3), fmt(p["overlap_ms"], 3),
                f"{p['overlap_pct']:.1f}%", str(p["active_streams"]),
                fmt(p["peak_vram_mib"], 2),
            ])
    if rows:
        parts.append(markdown_table(
            ["Cấu hình (NSYS)", "Chế độ", "H2D → S4 (ms)", "Chồng lấn (ms)", "Tỷ lệ chồng lấn", "Stream Pre-S4", "Peak VRAM (MiB)"],
            rows,
        ))
    else:
        parts.append("*NSYS V5 chưa sẵn sàng trong môi trường này.*")

    c_bit = profiling.get("ncu", {}).get("v5_s2_bitonic")
    if c_bit and c_bit.get("status") == "ok":
        parts.append(markdown_table(
            ["Cấu hình (NCU)", "Kernel S2", "Achieved occupancy", "SM throughput", "DRAM throughput", "Reg/thread", "Grid / Block (Duration)"],
            [_ncu_summary_row_md("V5 · S2 shared bitonic", c_bit)],
        ))
    return "\n\n".join(parts)


def _merge_stream_ops(ops, gap_ms=0.08):
    """Merge adjacent same-kind operations on a stream to avoid micro-kernel barcode artifacts."""
    grouped = {}
    for op in ops:
        grouped.setdefault((op["stream"], op["kind"]), []).append(op)
    merged = []
    for (stream, kind), items in grouped.items():
        items.sort(key=lambda o: (o["start_ms"], o["dur_ms"]))
        cur_s = items[0]["start_ms"]
        cur_e = cur_s + items[0]["dur_ms"]
        for it in items[1:]:
            s = it["start_ms"]
            e = s + it["dur_ms"]
            if s <= cur_e + gap_ms:
                cur_e = max(cur_e, e)
            else:
                merged.append({"stream": stream, "kind": kind, "start_ms": cur_s, "dur_ms": cur_e - cur_s})
                cur_s, cur_e = s, e
        merged.append({"stream": stream, "kind": kind, "start_ms": cur_s, "dur_ms": cur_e - cur_s})
    return merged


def plot_v5_nsys_timeline(profiling, out_dir):
    """Plot a clean two-row GPU stream timeline directly from live V5 NSYS SQLite traces."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    seq = profiling.get("nsys", {}).get("v5_seq_site2_large")
    dual = profiling.get("nsys", {}).get("v5_dual_site2_large")
    if not (seq and dual and seq.get("status") == "ok" and dual.get("status") == "ok"):
        return None

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    style_map = {
        "memcpy": ("#94a3b8", None, "none", 0.0, "H2D / D2H Memcpy"),
        "kernel": ("#1e3a8a", None, "none", 0.0, "CUDA Kernel (S1–S3)"),
        "memset": ("#e2e8f0", "///", "#94a3b8", 0.4, "Memset"),
    }

    fig, axes = plt.subplots(2, 1, figsize=(10.8, 4.4), sharex=True)
    fig.patch.set_facecolor("white")
    seq_s4 = seq["pres4"]["h2d_to_s4_ms"]
    dual_s4 = dual["pres4"]["h2d_to_s4_ms"]
    max_x = max(seq_s4, dual_s4) * 1.16

    seen_legend = set()
    for panel_idx, (ax, title, rec) in enumerate((
        (axes[0], "V5 Sequential (chạy nối tiếp từng ảnh)", seq),
        (axes[1], "V5 Dual (hai CUDA stream chạy chồng lấn)", dual),
    )):
        p = rec["pres4"]
        raw_ops = p["timeline_ops"]
        # Keep only the 2 active image-branch streams (drop idle/S4 stream such as Stream 15)
        stream_totals = {}
        stream_first = {}
        for op in raw_ops:
            sid = op["stream"]
            stream_totals[sid] = stream_totals.get(sid, 0.0) + op["dur_ms"]
            stream_first[sid] = min(stream_first.get(sid, op["start_ms"]), op["start_ms"])
        top_streams = sorted(stream_totals, key=lambda s: stream_totals[s], reverse=True)[:2]
        streams = sorted(top_streams, key=lambda s: stream_first[s])
        y_map = {sid: idx for idx, sid in enumerate(streams)}
        branch_labels = [f"Nhánh ảnh {'AB'[idx]}" if idx < 2 else f"Stream {sid}" for idx, sid in enumerate(streams)]

        ops = _merge_stream_ops([op for op in raw_ops if op["stream"] in y_map])
        for op in ops:
            if op["kind"] == "memset" and op["dur_ms"] < 0.05:
                continue
            kind = op["kind"]
            clr, hatch, ec, lw, text_lbl = style_map.get(kind, ("#64748b", None, "none", 0.0, kind))
            lbl = text_lbl if kind not in seen_legend else None
            seen_legend.add(kind)
            ax.barh(
                y_map[op["stream"]], max(0.06, op["dur_ms"]), left=op["start_ms"],
                height=0.48, color=clr, hatch=hatch, edgecolor=ec, linewidth=lw,
                alpha=0.95, label=lbl, zorder=3,
            )

        s4_ms = p["h2d_to_s4_ms"]
        ax.axvline(s4_ms, color="#0f172a", linestyle="--", linewidth=1.3, zorder=4)
        mid_y = (len(streams) - 1) * 0.5 if streams else 0.0

        if panel_idx == 1 and seq_s4 > dual_s4 + 0.15:
            saved_ms = seq_s4 - dual_s4
            saved_pct = 100.0 * saved_ms / seq_s4 if seq_s4 > 0 else 0.0
            ax.axvspan(dual_s4, seq_s4, color="#dbeafe", alpha=0.55, zorder=1)
            ax.axvline(seq_s4, color="#94a3b8", linestyle=":", linewidth=1.1, zorder=2)
            ax.annotate(
                "", xy=(dual_s4, mid_y), xytext=(seq_s4, mid_y),
                arrowprops=dict(arrowstyle="<->", color="#1e3a8a", lw=1.3),
                zorder=5,
            )
            ax.text(
                (dual_s4 + seq_s4) / 2.0, mid_y - 0.14,
                f"Rút ngắn {saved_ms:.2f} ms (−{saved_pct:.1f}%)",
                ha="center", va="bottom", fontsize=8.4, fontweight="bold", color="#1e3a8a",
                bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor="none", alpha=0.85),
                zorder=6,
            )
            ax.text(
                s4_ms - max_x * 0.012, -0.44, f"S4: {s4_ms:.2f} ms",
                color="#0f172a", fontsize=8.2, fontweight="bold", va="top", ha="right",
            )
        else:
            ax.text(
                s4_ms + max_x * 0.014, mid_y, f"S4 bắt đầu\n{s4_ms:.2f} ms",
                color="#0f172a", fontsize=8.3, fontweight="bold", va="center", ha="left",
            )

        ax.set_yticks(range(len(streams)))
        ax.set_yticklabels(branch_labels, fontsize=9.0, fontweight="bold", color="#1e293b")
        ax.set_ylim(-0.55, max(0.55, len(streams) - 0.45))
        ax.invert_yaxis()
        ax.set_title(
            f"{title}  ·  H2D → S4: {s4_ms:.2f} ms  |  Chồng lấn: {p['overlap_ms']:.2f} ms ({p['overlap_pct']:.1f}%)",
            fontsize=9.8, fontweight="bold", color="#0f172a", pad=7,
        )
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#cbd5e1")
        ax.spines["bottom"].set_color("#cbd5e1")
        ax.grid(axis="x", linestyle=":", linewidth=0.65, color="#cbd5e1", alpha=0.8)
        ax.set_axisbelow(True)
        ax.set_xlim(0, max_x)

    axes[1].set_xlabel("Thời gian từ lượt H2D đầu tiên của lượt đo chính (ms) · site2/large", fontsize=9.2, color="#1e293b")
    handles, labels = [], []
    for ax in axes:
        h, l = ax.get_legend_handles_labels()
        handles.extend(h)
        labels.extend(l)
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 1.03), ncol=3, frameon=False, fontsize=8.8)
    fig.text(
        0.5, -0.02,
        "Biểu đồ dựng trực tiếp từ file SQLite của nsys profile trong chính phiên chạy này (các kernel liên tiếp cùng nhánh được gộp khối liền mạch).",
        ha="center", fontsize=8.2, color="#475569", style="italic",
    )
    fig.tight_layout(rect=(0, 0.02, 1, 0.94), h_pad=1.6)
    path = out_dir / "v5_nsys_stream_timeline.png"
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


# ---------------------------------------------------------------- neutral pipeline diagram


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

  <rect x="136" y="42" width="434" height="196" rx="8" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.1" stroke-dasharray="5,4"/>
  <text x="148" y="58" font-size="10.5" fill="#64748b" font-style="italic">Hai nhánh S1–S3 độc lập trước S4</text>

  <path d="M 64 72 L 64 20 L 896 20 L 896 108" fill="none" stroke="#94a3b8" stroke-width="1.15" stroke-dasharray="4,3" marker-end="url(#arr-muted)"/>
  <rect x="424" y="10" width="132" height="18" rx="4" fill="#ffffff"/>
  <text x="490" y="23" text-anchor="middle" font-size="10.5" fill="#64748b">RGB gốc ảnh A → S6</text>

  <path d="M 64 222 L 64 262 L 896 262 L 896 174" fill="none" stroke="#94a3b8" stroke-width="1.15" stroke-dasharray="4,3" marker-end="url(#arr-muted)"/>
  <rect x="424" y="252" width="132" height="18" rx="4" fill="#ffffff"/>
  <text x="490" y="265" text-anchor="middle" font-size="10.5" fill="#64748b">RGB gốc ảnh B → S6</text>

  <rect x="18" y="72" width="92" height="54" rx="6" fill="#f8fafc" stroke="#64748b" stroke-width="1.2"/>
  <text x="64" y="95" text-anchor="middle" font-size="12.5" font-weight="600" fill="#0f172a">Ảnh A</text>
  <text x="64" y="113" text-anchor="middle" font-size="10.5" fill="#475569">RGB trái</text>

  <rect x="18" y="168" width="92" height="54" rx="6" fill="#f8fafc" stroke="#64748b" stroke-width="1.2"/>
  <text x="64" y="191" text-anchor="middle" font-size="12.5" font-weight="600" fill="#0f172a">Ảnh B</text>
  <text x="64" y="209" text-anchor="middle" font-size="10.5" fill="#475569">RGB phải</text>

  <rect x="152" y="72" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="211" y="95" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S1 (A)</text>
  <text x="211" y="113" text-anchor="middle" font-size="10.5" fill="#475569">Gray + Gaussian</text>

  <rect x="294" y="72" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="353" y="95" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S2 (A)</text>
  <text x="353" y="113" text-anchor="middle" font-size="10.5" fill="#475569">FAST + top-K</text>

  <rect x="436" y="72" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="495" y="95" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S3 (A)</text>
  <text x="495" y="113" text-anchor="middle" font-size="10.5" fill="#475569">BRIEF 256-bit</text>

  <rect x="152" y="168" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="211" y="191" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S1 (B)</text>
  <text x="211" y="209" text-anchor="middle" font-size="10.5" fill="#475569">Gray + Gaussian</text>

  <rect x="294" y="168" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="353" y="191" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S2 (B)</text>
  <text x="353" y="209" text-anchor="middle" font-size="10.5" fill="#475569">FAST + top-K</text>

  <rect x="436" y="168" width="118" height="54" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="495" y="191" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S3 (B)</text>
  <text x="495" y="209" text-anchor="middle" font-size="10.5" fill="#475569">BRIEF 256-bit</text>

  <rect x="602" y="114" width="106" height="56" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="655" y="138" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S4 · Match</text>
  <text x="655" y="156" text-anchor="middle" font-size="10.5" fill="#475569">Hamming + Ratio</text>

  <rect x="728" y="114" width="104" height="56" rx="6" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
  <text x="780" y="138" text-anchor="middle" font-size="12" font-weight="600" fill="#0f172a">S5 · RANSAC</text>
  <text x="780" y="156" text-anchor="middle" font-size="10.5" fill="#475569">DLT + MSAC</text>

  <rect x="852" y="114" width="110" height="56" rx="6" fill="#eff6ff" stroke="#2563eb" stroke-width="1.5"/>
  <text x="907" y="138" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">S6 → Panorama</text>
  <text x="907" y="156" text-anchor="middle" font-size="10.5" fill="#1d4ed8">Warp &amp; Blend</text>

  <line x1="110" y1="99" x2="149" y2="99" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="270" y1="99" x2="291" y2="99" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="412" y1="99" x2="433" y2="99" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>

  <line x1="110" y1="195" x2="149" y2="195" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="270" y1="195" x2="291" y2="195" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="412" y1="195" x2="433" y2="195" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>

  <path d="M 554 99 L 580 99 L 580 132 L 599 132" fill="none" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <path d="M 554 195 L 580 195 L 580 152 L 599 152" fill="none" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>

  <line x1="708" y1="142" x2="725" y2="142" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
  <line x1="832" y1="142" x2="849" y2="142" stroke="#475569" stroke-width="1.25" marker-end="url(#arr)"/>
</svg>"""


def plot_pipeline_diagram(out_path):
    """Draw a minimalist neutral-theme PNG of the 6-stage pipeline (for PNG callers/tests)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch

    fig, ax = plt.subplots(figsize=(12.2, 3.6))
    fig.patch.set_facecolor("white")
    ax.set_xlim(0, 12.2)
    ax.set_ylim(0, 3.6)
    ax.axis("off")

    group = FancyBboxPatch(
        (1.55, 0.50), 5.30, 2.55, boxstyle="round,pad=0.04,rounding_size=0.10",
        facecolor="#f8fafc", edgecolor="#cbd5e1", linewidth=1.0, linestyle="--",
    )
    ax.add_patch(group)
    ax.text(1.70, 2.92, "Hai nhánh S1–S3 độc lập trước S4",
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

    ax.plot([6.72, 7.00, 7.00], [2.28, 2.28, 1.82], color="#475569", lw=1.15)
    arrow(7.00, 1.82, 7.20, 1.82)
    ax.plot([6.72, 7.00, 7.00], [1.08, 1.08, 1.56], color="#475569", lw=1.15)
    arrow(7.00, 1.56, 7.20, 1.56)
    arrow(8.64, 1.69, 8.88, 1.69)
    arrow(10.32, 1.69, 10.56, 1.69)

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
