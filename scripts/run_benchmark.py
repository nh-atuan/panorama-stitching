#!/usr/bin/env python3
# Authors: Tran Huu Kim Thanh (23120166), Nguyen Ho Anh Tuan (23120185)
# External source: none

"""Run multi-version panorama benchmark: 3 sites x 3 sizes (docs/final-plan.md).

Supports V0 Sequential and GPU versions (V1 Basic CUDA, V2, V3 Optimized).
The CSV header must match the version (docs/interface.md, section 11.4): V0 prints 8 columns
(S<i>_ms, Total_ms); V1 prints S<i>_V1_ms followed by Total_ms and GPU timings.
V2 prints S<i>_ms followed by GPU timings and Total_ms. A run whose stderr reports a scaffold is
rejected, because stub timings must not give a speedup.

The main benchmark uses the three standard sites. --include-challenge also runs the challenge
pair. A challenge configuration that stitch cannot finish (non-zero exit, for example
NumericalFailure in S6) is written to failures.csv and gets no speedup row; a failure on a
standard site still stops the benchmark.

Output layout in --out:
    v<k>/<site>/<size>.csv            raw stdout of stitch
    v<k>/<site>/<size>.log            stderr of stitch ([debug] diagnostics)
    v<k>/<site>/<size>_panorama.jpg   panorama written by stitch
    v<k>/summary.csv                  stage timing and shares for version k
    v<k>/summary.md                   Markdown summary for version k
    v<k>/failures.csv                 failed challenge configurations (only with --include-challenge)
    speedup.csv                       Total, kernel and per-stage speedups vs V0 and the previous version
    speedup.md                        speedup Markdown tables
    environment.json                  GPU, CPU, time, commands and binary SHA-256

Example:
    python scripts/run_benchmark.py --stitch build/stitch --dataset dataset --runs 5 --out results/benchmark \\
        --versions 0 1 --include-challenge
"""

import argparse
import csv
from datetime import datetime, timezone
import io
import json
import math
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from notebook.midterm_notebook import SITES, SIZES, sha256  # noqa: E402

BENCHMARK_SITES = SITES[:3]  # The standard pairs: the main benchmark table.
CHALLENGE_SITE = SITES[3]  # Failure analysis; benchmarked only with --include-challenge.
BASE_STAGE_COLUMNS = [f"S{i}_ms" for i in range(1, 7)]
CUDA_EXTRA_COLUMNS = ["H2D_ms", "D2H_ms", "Total_Kernel_ms"]
TIMING_COLUMNS = [*BASE_STAGE_COLUMNS, "Total_ms", *CUDA_EXTRA_COLUMNS]
PCT_COLUMNS = [col.replace("_ms", "_pct") for col in BASE_STAGE_COLUMNS]
SUMMARY_COLUMNS = [
    "version", "site", "size", "stat", *TIMING_COLUMNS, *PCT_COLUMNS,
    "other_pct", "hot_stage", "p_hot", "amdahl_limit"
]
STAGE_SPEEDUP_COLUMNS = [f"S{i}_speedup_vs_{base}" for base in ("v0", "prev") for i in range(1, 7)]
SPEEDUP_COLUMNS = [
    "site", "size", "version", "Total_ms", "Total_Kernel_ms",
    "speedup_vs_v0", "speedup_vs_prev", "kernel_speedup_vs_v0", *STAGE_SPEEDUP_COLUMNS
]
FAILURE_COLUMNS = ["version", "site", "size", "exit_code", "error"]
DEBUG_PREFIXES = ("[debug] version=", "[debug] config: ")
SCAFFOLD_MARKER = "infrastructure scaffold"  # Printed by src/main.cu while V1 runs the six stubs.
ERROR_PATTERN = re.compile(r"^Error: \[(\w+)\]", re.MULTILINE)  # main() in src/main.cu
# Six stage times may add up to slightly more than Total_ms: cudaEventElapsedTime has a resolution
# of about 0.5 us, and every value is rounded to 9 decimals.
STAGE_SUM_TOLERANCE_MS = 0.005


class BenchmarkError(RuntimeError):
    """A configuration could not be benchmarked; the message says why."""


def positive_int(text):
    if not text.isdigit() or int(text) <= 0:
        raise argparse.ArgumentTypeError(f"must be a positive integer: '{text}'")
    return int(text)


def parse_versions(raw_values):
    """Parse list of versions from strings, integers or comma-separated lists."""
    versions = []
    for item in raw_values:
        for part in str(item).split(","):
            part = part.strip()
            if part.lower().startswith("v"):
                part = part[1:]
            if not part.isdigit() or int(part) < 0:
                raise argparse.ArgumentTypeError(f"version must be a non-negative integer: '{part}'")
            val = int(part)
            if val not in versions:
                versions.append(val)
    return versions or [0]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run multi-version benchmark on 3 sites x 3 sizes.")
    parser.add_argument("--stitch", required=True, type=Path, help="stitch binary built with nvcc -arch=sm_75")
    parser.add_argument("--dataset", required=True, type=Path, help="dataset/ folder from prepare_dataset.py")
    parser.add_argument("--runs", default=5, type=positive_int, help="timed runs per configuration (default 5)")
    parser.add_argument("--out", required=True, type=Path, help="folder for CSV, logs, speedups and summaries")
    parser.add_argument("--versions", "--version", dest="versions", nargs="+", default=["0"],
                        help="versions to benchmark (e.g. 0 1, or 0,1; default 0)")
    parser.add_argument("--flat", action="store_true", help="use flat output layout for single version compatibility")
    parser.add_argument("--include-challenge", action="store_true",
                        help="also run the challenge pair; its failed configurations go to failures.csv")
    return parser.parse_args(argv)


def configurations(include_challenge=False):
    sites = [*BENCHMARK_SITES, CHALLENGE_SITE] if include_challenge else BENCHMARK_SITES
    return [(site, size) for site in sites for size in SIZES]


def input_paths(dataset, site, size):
    folder = Path(dataset) / site
    return folder / f"{size}_left.jpg", folder / f"{size}_right.jpg"


def check_inputs(dataset, include_challenge=False):
    """Fail before any run if one of the 18 (24 with the challenge) input images is missing."""
    missing = [str(path) for site, size in configurations(include_challenge)
               for path in input_paths(dataset, site, size) if not path.is_file()]
    if missing:
        raise BenchmarkError("Missing input images:\n  " + "\n  ".join(missing))


def build_command(stitch_cmd, left, right, panorama, runs, version=0):
    return [*map(str, stitch_cmd), str(left), str(right), str(panorama),
            "--version", str(version), "--runs", str(runs), "--debug"]


def run_config(stitch_cmd, dataset, out, site, size, runs, version=0, flat=False):
    """Run stitch for one configuration; save stdout and stderr verbatim.

    Returns (command, result, log_path); the caller decides what a non-zero exit means.
    """
    left, right = input_paths(dataset, site, size)
    version_dir = Path(out) if flat else Path(out) / f"v{version}"
    folder = version_dir / site
    folder.mkdir(parents=True, exist_ok=True)
    command = build_command(stitch_cmd, left, right, folder / f"{size}_panorama.jpg", runs, version)
    result = subprocess.run(command, capture_output=True, text=True)
    csv_path, log_path = folder / f"{size}.csv", folder / f"{size}.log"
    csv_path.write_text(result.stdout, encoding="utf-8", newline="")
    log_path.write_text(result.stderr, encoding="utf-8", newline="")
    return command, result, log_path


def read_error_code(log_text):
    """ErrorCode name from the 'Error: [Name] ...' line of stitch, or 'unknown'."""
    match = ERROR_PATTERN.search(log_text)
    return match.group(1) if match else "unknown"


def version_columns(version):
    """CSV header that stitch prints for `version` (docs/interface.md, section 11.4)."""
    if version == 0:
        return ["Run_Index", *BASE_STAGE_COLUMNS, "Total_ms"]
    if version == 2:
        return ["Run_Index", *BASE_STAGE_COLUMNS, *CUDA_EXTRA_COLUMNS, "Total_ms"]
    stages = [f"S{index}_V{version}_ms" for index in range(1, 7)]
    return ["Run_Index", *stages, "Total_ms", *CUDA_EXTRA_COLUMNS]


def parse_version_csv(text, runs=5, version=0):
    """Validate the header of `version`, numbered runs and the average/minimum rows.

    V0 has 8 columns and V1 and later 11; stage keys are always S<i>_ms.
    """
    if runs <= 0:
        raise ValueError("runs must be positive")
    reader = csv.reader(io.StringIO(text.strip()))
    rows = [row for row in reader if row]
    if not rows:
        raise ValueError("Empty CSV output")

    header = [col.strip() for col in rows[0]]
    if header != version_columns(version):
        raise ValueError(f"Unexpected CSV header for version {version}: {header}")
    is_gpu = version != 0
    expected_labels = [str(index) for index in range(1, runs + 1)] + ["Average", "Minimum"]
    if len(rows) != runs + 3 or [row[0] for row in rows[1:]] != expected_labels:
        raise ValueError("Missing, duplicated, or unordered timing rows")
    if any(len(row) != len(header) for row in rows[1:]):
        raise ValueError("Unexpected timing column count")

    timing_keys = [*BASE_STAGE_COLUMNS, "Total_ms"]
    if version == 2:
        timing_keys = [*BASE_STAGE_COLUMNS, *CUDA_EXTRA_COLUMNS, "Total_ms"]
    elif is_gpu:
        timing_keys.extend(CUDA_EXTRA_COLUMNS)
    measurements = []
    for row in rows[1:runs + 1]:
        numbers = [float(val) for val in row[1:]]
        if any(not math.isfinite(val) or val < 0 for val in numbers):
            raise ValueError("Non-finite or negative timing")
        item = dict(zip(timing_keys, numbers))
        if version != 5 and sum(numbers[:6]) > item["Total_ms"] + STAGE_SUM_TOLERANCE_MS:
            raise ValueError("Total_ms is smaller than the sum of the stage times")
        if not is_gpu:
            item.update(H2D_ms=0.0, D2H_ms=0.0, Total_Kernel_ms=item["Total_ms"])
        measurements.append(item)

    avg_row = [float(val) for val in rows[runs + 1][1:]]
    min_row = [float(val) for val in rows[runs + 2][1:]]

    calculated_avg = {key: sum(m[key] for m in measurements) / runs for key in timing_keys}
    calculated_min = {key: min(m[key] for m in measurements) for key in timing_keys}
    if not is_gpu:
        calculated_avg.update(H2D_ms=0.0, D2H_ms=0.0, Total_Kernel_ms=calculated_avg["Total_ms"])
        calculated_min.update(H2D_ms=0.0, D2H_ms=0.0, Total_Kernel_ms=calculated_min["Total_ms"])

    for idx, key in enumerate(timing_keys):
        if not math.isclose(avg_row[idx], calculated_avg[key], rel_tol=1e-5, abs_tol=1e-5):
            raise ValueError(f"Reported average disagrees with measured runs for {key}")
        if not math.isclose(min_row[idx], calculated_min[key], rel_tol=1e-5, abs_tol=1e-5):
            raise ValueError(f"Reported minimum disagrees with measured runs for {key}")

    return {
        "runs": measurements,
        "average": calculated_avg,
        "minimum": calculated_min,
        "is_gpu": is_gpu,
    }


def query_gpu():
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                                capture_output=True, text=True)
    except OSError:
        return "unavailable"
    lines = result.stdout.strip().splitlines()
    return lines[0].strip() if result.returncode == 0 and lines else "unavailable"


def query_cpu():
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(errors="replace").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or "unavailable"


def collect_environment(stitch_path, runs, versions, commands, include_challenge=False):
    return {
        "gpu": query_gpu(), "cpu": query_cpu(),
        "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runs": runs, "versions": versions, "include_challenge": include_challenge,
        "stitch_sha256": sha256(stitch_path) if Path(stitch_path).is_file() else "unavailable",
        "python": platform.python_version(), "commands": commands
    }


def read_debug_config(log_text):
    """Return the debug version/seed lines and Config lines printed by stitch --debug."""
    lines = [line.strip() for line in log_text.splitlines()]
    return [next((line for line in lines if line.startswith(prefix)), "") for prefix in DEBUG_PREFIXES]


def stage_percentages(row):
    """Share of each stage in Total_ms, in percent."""
    total = row["Total_ms"]
    if total <= 0:
        raise BenchmarkError("Total_ms must be positive to compute stage percentages")
    return [100.0 * row[column] / total for column in BASE_STAGE_COLUMNS]


def hot_stage(percentages):
    """Index of the largest share; a tie goes to the earlier stage."""
    return max(range(len(percentages)), key=lambda index: (percentages[index], -index))


def summary_rows(site, size, parsed, version=0):
    """One average row with percentages and Amdahl, one minimum row with times only."""
    average = {
        "version": f"V{version}", "site": site, "size": size, "stat": "average",
        **parsed["average"]
    }
    percentages = stage_percentages(parsed["average"])
    hot = hot_stage(percentages)
    p_hot = percentages[hot] / 100.0
    average.update(zip(PCT_COLUMNS, percentages))
    average.update(
        other_pct=max(0.0, 100.0 - sum(percentages)),
        hot_stage=f"S{hot + 1}",
        p_hot=p_hot,
        amdahl_limit=1.0 / max(1e-9, 1.0 - p_hot)
    )
    minimum = {
        "version": f"V{version}", "site": site, "size": size, "stat": "minimum",
        **parsed["minimum"]
    }
    return [average, minimum]


def format_value(value):
    return f"{value:.6f}" if isinstance(value, float) else str(value)


def write_summary_csv(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=SUMMARY_COLUMNS, restval="", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: format_value(value) for key, value in row.items() if key in SUMMARY_COLUMNS})


def markdown_table(header, body):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(cells) + " |" for cells in body]
    return "\n".join(lines)


def write_failures_csv(path, failures):
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FAILURE_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(failures)


def failure_lines(failures):
    """One Markdown table of the failed configurations, or a sentence when there is none."""
    if not failures:
        return ["No configuration failed."]
    body = [[row["version"], row["site"], row["size"], str(row["exit_code"]), row["error"]] for row in failures]
    return [markdown_table(["Version", "Site", "Size", "Exit code", "Error"], body)]


def write_summary_md(path, rows, environment, debug_configs, version=0, failures=None):
    """failures is None when the challenge was not requested, so the section is left out."""
    averages = [row for row in rows if row["stat"] == "average"]
    minima = [row for row in rows if row["stat"] == "minimum"]
    stages = [column[:-3] for column in BASE_STAGE_COLUMNS]

    has_gpu_transfers = any(row.get("H2D_ms", 0.0) > 0 for row in averages)
    extra_headers = ["H2D", "D2H", "Total_Kernel"] if has_gpu_transfers else []

    average_body = []
    for row in averages:
        cells = [
            row["site"], row["size"],
            *(f"{row[ms]:.3f} ({row[pct]:.1f}%)" for ms, pct in zip(BASE_STAGE_COLUMNS, PCT_COLUMNS)),
            f"{row['Total_ms']:.3f}"
        ]
        if has_gpu_transfers:
            cells.extend([f"{row['H2D_ms']:.3f}", f"{row['D2H_ms']:.3f}", f"{row['Total_Kernel_ms']:.3f}"])
        cells.extend([row["hot_stage"], f"{row['p_hot']:.3f}", f"{row['amdahl_limit']:.3f}"])
        average_body.append(cells)

    minimum_body = []
    for row in minima:
        cells = [row["site"], row["size"], *(f"{row[col]:.3f}" for col in BASE_STAGE_COLUMNS), f"{row['Total_ms']:.3f}"]
        if has_gpu_transfers:
            cells.extend([f"{row['H2D_ms']:.3f}", f"{row['D2H_ms']:.3f}", f"{row['Total_Kernel_ms']:.3f}"])
        minimum_body.append(cells)

    config_body = [[site, size, " | ".join(filter(None, debug_info))]
                   for (site, size), debug_info in debug_configs.items()]

    headers_avg = ["Site", "Size", *stages, "Total", *extra_headers, "Hot stage", "p", "1/(1-p)"]
    headers_min = ["Site", "Size", *stages, "Total", *extra_headers]

    warmup_note = "one untimed warm-up" if version == 0 else "four untimed warm-ups"
    sections = [
        f"# V{version} benchmark",
        f"GPU: {environment['gpu']}. CPU: {environment['cpu']}. Time (UTC): {environment['time_utc']}. "
        f"Runs per configuration: {environment['runs']}, after {warmup_note}.",
        "## Average (ms, share of Total_ms)",
        markdown_table(headers_avg, average_body),
        "## Minimum (ms)",
        markdown_table(headers_min, minimum_body),
        "## Config diagnostics",
        markdown_table(["Site", "Size", "Diagnostics"], config_body),
    ]
    if failures is not None:
        sections += ["## Failed configurations", *failure_lines(failures)]
    Path(path).write_text("\n\n".join(sections) + "\n", encoding="utf-8", newline="")


def ratio(baseline, current):
    """baseline / current, or '' when the baseline was not measured or current is not positive."""
    return baseline / current if baseline is not None and current > 0 else ""


def compute_speedups(all_averages, versions, include_challenge=False):
    """Speedup vs V0 and vs the previous version of Total_ms, the kernel total and every stage.

    A configuration gets a row only for the versions that measured it. A cell is empty when its
    baseline (V0 or the previous version) has no measurement there, for example a challenge
    configuration that failed in V0 but not in V1. The first version is its own previous version.
    """
    rows = []
    sorted_v = sorted(versions)
    v0_data = all_averages.get(0, {})

    for idx, v in enumerate(sorted_v):
        prev_data = all_averages[sorted_v[idx - 1]] if idx > 0 else all_averages[v]
        for site, size in configurations(include_challenge):
            curr = all_averages[v].get((site, size))
            if curr is None:
                continue
            v0 = v0_data.get((site, size), {})
            prev = prev_data.get((site, size), {})
            total_ms = curr["Total_ms"]
            kernel_ms = curr.get("Total_Kernel_ms", total_ms)
            row = {
                "site": site, "size": size, "version": f"V{v}",
                "Total_ms": total_ms, "Total_Kernel_ms": kernel_ms,
                "speedup_vs_v0": ratio(v0.get("Total_ms"), total_ms),
                "speedup_vs_prev": ratio(prev.get("Total_ms"), total_ms),
                "kernel_speedup_vs_v0": ratio(v0.get("Total_ms"), kernel_ms),
            }
            for index, column in enumerate(BASE_STAGE_COLUMNS, start=1):
                row[f"S{index}_speedup_vs_v0"] = ratio(v0.get(column), curr[column])
                row[f"S{index}_speedup_vs_prev"] = ratio(prev.get(column), curr[column])
            rows.append(row)
    return rows


def write_speedup_csv(path, speedup_rows):
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=SPEEDUP_COLUMNS, restval="", lineterminator="\n")
        writer.writeheader()
        for row in speedup_rows:
            writer.writerow({key: format_value(value) for key, value in row.items()})


def speedup_cell(value):
    return f"{value:.2f}x" if value != "" else "-"


def write_speedup_md(path, speedup_rows, failures=()):
    header = ["Site", "Size", "Version", "Total (ms)", "Kernel (ms)", "Speedup vs V0", "Speedup vs Prev"]
    body = [[
        row["site"], row["size"], row["version"],
        f"{row['Total_ms']:.3f}", f"{row['Total_Kernel_ms']:.3f}",
        speedup_cell(row["speedup_vs_v0"]), speedup_cell(row["speedup_vs_prev"])
    ] for row in speedup_rows]
    stages = [column[:-3] for column in BASE_STAGE_COLUMNS]
    sections = ["# Multi-Version Speedup Summary", markdown_table(header, body)]
    for base, title in (("v0", "V0"), ("prev", "the previous version")):
        stage_body = [[row["site"], row["size"], row["version"],
                       *(speedup_cell(row[f"S{index}_speedup_vs_{base}"]) for index in range(1, 7))]
                      for row in speedup_rows]
        sections += [f"## Per-stage speedup vs {title}",
                     markdown_table(["Site", "Size", "Version", *stages], stage_body)]
    if failures:
        missing = [f"- {row['version']} {row['site']}/{row['size']}: {row['error']} (exit code {row['exit_code']})"
                   for row in failures]
        sections += ["## Configurations without timing", "\n".join(missing)]
    Path(path).write_text("\n\n".join(sections) + "\n", encoding="utf-8", newline="")


def run_benchmark(stitch_cmd, stitch_path, dataset, runs, out, versions=(0,), flat=False, include_challenge=False):
    """Run benchmark for all requested versions and generate summaries & speedups."""
    check_inputs(dataset, include_challenge)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    all_commands = []
    all_averages = {}
    all_failures = []
    last_version_rows = []

    print(f"Beginning benchmark for version(s): {list(versions)}", flush=True)
    env = collect_environment(stitch_path, runs, list(versions), all_commands, include_challenge)
    print(f"GPU: {env['gpu']}\nCPU: {env['cpu']}", flush=True)

    for v in versions:
        v_out = out if flat else out / f"v{v}"
        v_out.mkdir(parents=True, exist_ok=True)
        v_rows = []
        v_failures = []
        debug_configs = {}

        print(f"\n--- Benchmarking V{v} ---", flush=True)
        for site, size in configurations(include_challenge):
            print(f"[{site}/{size}] Running V{v} ({runs} runs) ...", flush=True)
            cmd, result, log_path = run_config(stitch_cmd, dataset, out, site, size, runs, version=v, flat=flat)
            all_commands.append(cmd)
            name = f"{site}/{size} (version {v})"
            if result.returncode != 0:
                if site != CHALLENGE_SITE:
                    raise BenchmarkError(f"stitch failed on {name} with exit code {result.returncode}; "
                                         f"see {log_path}")
                error = read_error_code(result.stderr)
                v_failures.append({"version": f"V{v}", "site": site, "size": size,
                                   "exit_code": result.returncode, "error": error})
                print(f"[{site}/{size}] V{v} failed with {error}; recorded in failures.csv", flush=True)
                continue
            if SCAFFOLD_MARKER in result.stderr:
                raise BenchmarkError(f"{name} ran the V1 infrastructure scaffold stubs, whose timings are not "
                                     f"a benchmark (docs/interface.md); see {log_path}")
            try:
                parsed = parse_version_csv(result.stdout, runs, version=v)
            except ValueError as error:
                raise BenchmarkError(f"Invalid CSV from {name}: {error}") from error
            v_rows.extend(summary_rows(site, size, parsed, version=v))
            debug_configs[(site, size)] = read_debug_config(result.stderr)

        write_summary_csv(v_out / "summary.csv", v_rows)
        failures = v_failures if include_challenge else None
        write_summary_md(v_out / "summary.md", v_rows, env, debug_configs, version=v, failures=failures)
        if include_challenge:
            write_failures_csv(v_out / "failures.csv", v_failures)
        all_averages[v] = {(r["site"], r["size"]): r for r in v_rows if r["stat"] == "average"}
        all_failures.extend(v_failures)
        last_version_rows = v_rows

    # Write root summary.csv / summary.md when V0 is included or in flat mode
    if 0 in all_averages and not flat:
        v0_csv = out / "v0" / "summary.csv"
        v0_md = out / "v0" / "summary.md"
        if v0_csv.is_file():
            shutil.copy2(v0_csv, out / "summary.csv")
        if v0_md.is_file():
            shutil.copy2(v0_md, out / "summary.md")
    elif flat and versions:
        write_summary_csv(out / "summary.csv", last_version_rows)
        write_summary_md(out / "summary.md", last_version_rows, env, debug_configs, version=versions[0],
                         failures=failures)

    # If multiple versions, or if both V0 and another version exist, generate speedup tables
    if len(versions) > 1 or (not flat and 0 in all_averages and len(all_averages) > 1):
        speedup_rows = compute_speedups(all_averages, versions, include_challenge)
        write_speedup_csv(out / "speedup.csv", speedup_rows)
        write_speedup_md(out / "speedup.md", speedup_rows, all_failures)
        print(f"Wrote speedup tables to {out / 'speedup.csv'} and {out / 'speedup.md'}")

    env["commands"] = all_commands
    (out / "environment.json").write_text(json.dumps(env, indent=2) + "\n", encoding="utf-8")
    print(f"Saved benchmark environment to {out / 'environment.json'}")
    return last_version_rows


def main(argv=None):
    args = parse_args(argv)
    if not args.stitch.is_file():
        print(f"error: stitch binary not found: {args.stitch}", file=sys.stderr)
        return 1
    versions = parse_versions(args.versions)
    try:
        run_benchmark(
            [args.stitch], args.stitch, args.dataset, args.runs, args.out,
            versions=versions, flat=args.flat, include_challenge=args.include_challenge
        )
    except BenchmarkError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
