#!/usr/bin/env python3
# Authors: Tran Huu Kim Thanh (23120166), Nguyen Ho Anh Tuan (23120185)
# External source: none

"""Data producer, loader, tables, charts and gallery for Group16_Final.ipynb.

The notebook calls these functions; it holds no copy of the code. The producer fetches the
final dataset, builds stitch and runs one benchmark session for every version the build
supports. The loader reads the files that run_benchmark.py writes and the views turn them
into Markdown tables and PNG charts.
No timing is measured in Python: every number comes from the stitch CSV.
"""

import csv
import html
import json
import math
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from notebook.midterm_notebook import SIZES, preview_image, safe_extract, sha256, validate_dataset  # noqa: E402
from run_benchmark import (  # noqa: E402
    BASE_STAGE_COLUMNS, BENCHMARK_SITES, CHALLENGE_SITE, CUDA_EXTRA_COLUMNS, FAILURE_COLUMNS,
    PCT_COLUMNS, SPEEDUP_COLUMNS, SUMMARY_COLUMNS, input_paths,
)

DATASET_DRIVE_URL = "https://drive.google.com/drive/folders/1_J_q5q-K1g7ZNnczTWvXBzwpOsof9ghL?usp=sharing"
# manifest.csv SHA-256 of the final dataset.
DATASET_MANIFEST_SHA256 = "99fc712988075326a351d0bf580405e418bb28d24d56d4cc1b31505c480bdd9d"
CANDIDATE_VERSIONS = (0, 1, 2, 3, 4, 5)
STAGES = [column[:-3] for column in BASE_STAGE_COLUMNS]
TEXT_COLUMNS = {"version", "site", "size", "stat", "hot_stage", "error"}
MISSING = "—"


class NotebookDataError(RuntimeError):
    """The benchmark artifacts cannot back the report; the message says why."""


# ---------------------------------------------------------------- producer

def download_dataset_zip(work_dir, drive_url=DATASET_DRIVE_URL):
    """Download the Drive folder with gdown and return the path of its single dataset.zip."""
    from fetch_and_prepare_dataset import ensure_gdown

    ensure_gdown()
    import gdown

    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if not list(work_dir.rglob("dataset.zip")):
        gdown.download_folder(url=drive_url, output=str(work_dir) + "/", quiet=True, use_cookies=False)
    archives = list(work_dir.rglob("dataset.zip"))
    if len(archives) != 1:
        raise NotebookDataError(f"Expected one dataset.zip in {work_dir}, found {len(archives)}")
    return archives[0]


def fetch_dataset(dataset_dir, work_dir, drive_url=DATASET_DRIVE_URL):
    """Return a verified dataset folder, downloading and extracting it when it is not there yet."""
    dataset_dir = Path(dataset_dir)
    if not (dataset_dir / "manifest.csv").is_file():
        safe_extract(download_dataset_zip(work_dir, drive_url), dataset_dir)
    manifest_hash = sha256(dataset_dir / "manifest.csv")
    if manifest_hash != DATASET_MANIFEST_SHA256:
        raise NotebookDataError(f"manifest.csv SHA-256 {manifest_hash} is not the final dataset's")
    return dataset_dir, validate_dataset(dataset_dir)


def run_logged(command, cwd, log_path, tail=5):
    """Run `command`, keep its full output in `log_path` and print the last lines.

    A notebook cell does not show the output of a child process, so the log is the record;
    a failure raises with the end of the log.
    """
    result = subprocess.run(list(map(str, command)), cwd=cwd, capture_output=True, text=True)
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(result.stdout + result.stderr, encoding="utf-8")
    last = "\n".join((result.stdout + result.stderr).strip().splitlines()[-tail:])
    if result.returncode != 0:
        raise NotebookDataError(f"{Path(command[1]).name} exited with {result.returncode}; "
                                f"see {log_path}\n{last}")
    print(last)
    return log_path


def build_stitch(repo_root, out_dir="build"):
    """Build stitch for the T4 with the repository script and return the binary path."""
    run_logged([sys.executable, "scripts/build.py", "--compiler", "nvcc", "--require-t4",
                "--out-dir", out_dir], repo_root, Path(repo_root) / out_dir / "build.log", tail=1)
    return Path(repo_root) / out_dir / "stitch"


def supported_versions(stitch, candidates=CANDIDATE_VERSIONS):
    """Versions the binary accepts; the CLI rejects the others before it reads any image."""
    accepted = []
    for version in candidates:
        result = subprocess.run([str(stitch), "missing_a.jpg", "missing_b.jpg", "unused.png",
                                 "--version", str(version)], capture_output=True, text=True)
        if "[UnsupportedVersion]" not in result.stderr:
            accepted.append(version)
    return accepted


def run_benchmark_session(repo_root, stitch, dataset_dir, benchmark_dir, versions, runs=5):
    """Run every version in one session into a fresh folder, challenge included.

    The runner log goes next to the folder (<benchmark_dir>.log), so the folder holds only
    what run_benchmark.py writes.
    """
    benchmark_dir = Path(benchmark_dir)
    if benchmark_dir.exists() and any(benchmark_dir.iterdir()):
        raise NotebookDataError(f"{benchmark_dir} is not empty; use a fresh folder for one session")
    run_logged([sys.executable, "scripts/run_benchmark.py", "--stitch", stitch, "--dataset", dataset_dir,
                "--runs", runs, "--out", benchmark_dir, "--versions", *versions, "--include-challenge"],
               repo_root, benchmark_dir.with_name(benchmark_dir.name + ".log"))
    return benchmark_dir


# ---------------------------------------------------------------- loader

def to_number(text):
    return float(text) if text not in ("", None) else None


def read_rows(path, columns):
    """Rows of a CSV whose header must be exactly `columns`; numeric cells become float or None."""
    path = Path(path)
    if not path.is_file():
        raise NotebookDataError(f"Missing benchmark file: {path}")
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(columns):
            raise NotebookDataError(f"Unexpected header in {path}: {reader.fieldnames}")
        return [{key: value if key in TEXT_COLUMNS else to_number(value) for key, value in row.items()}
                for row in reader]


def version_label(version):
    return f"V{version}"


class BenchmarkData:
    """The four benchmark objects read once from one benchmark folder."""

    def __init__(self, root, environment, summary, speedup, failures):
        self.root = Path(root)
        self.environment = environment
        self.summary = summary
        self.speedup = speedup
        self.failures = failures

    @property
    def versions(self):
        return [version_label(version) for version in sorted(self.environment["versions"])]

    def averages(self, version):
        return {(row["site"], row["size"]): row for row in self.summary
                if row["version"] == version and row["stat"] == "average"}

    def minima(self, version):
        return {(row["site"], row["size"]): row for row in self.summary
                if row["version"] == version and row["stat"] == "minimum"}

    def failure(self, version, site, size):
        return next((row for row in self.failures
                     if (row["version"], row["site"], row["size"]) == (version, site, size)), None)


def check_coverage(summary, failures, versions, include_challenge):
    """Every standard configuration is measured; every challenge one is measured or failed."""
    for version in versions:
        measured = {(row["site"], row["size"]) for row in summary
                    if row["version"] == version and row["stat"] == "average"}
        missing = [f"{site}/{size}" for site in BENCHMARK_SITES for size in SIZES
                   if (site, size) not in measured]
        if missing:
            raise NotebookDataError(f"{version} has no timing for " + ", ".join(missing))
        if not include_challenge:
            continue
        failed = {(row["site"], row["size"]) for row in failures if row["version"] == version}
        unknown = [size for size in SIZES
                   if (CHALLENGE_SITE, size) not in measured | failed]
        if unknown:
            raise NotebookDataError(f"{version} challenge has neither timing nor failure for "
                                    + ", ".join(unknown))


def load_benchmark(benchmark_dir, versions):
    """Load summary, speedup, failures and environment for `versions` (integers)."""
    root = Path(benchmark_dir)
    environment_path = root / "environment.json"
    if not environment_path.is_file():
        raise NotebookDataError(f"Missing benchmark file: {environment_path}")
    environment = json.loads(environment_path.read_text(encoding="utf-8"))
    if sorted(environment.get("versions", [])) != sorted(versions):
        raise NotebookDataError(f"environment.json lists versions {environment.get('versions')}, "
                                f"the notebook expects {sorted(versions)}")
    include_challenge = bool(environment.get("include_challenge"))
    summary, failures = [], []
    for version in sorted(versions):
        rows = read_rows(root / f"v{version}" / "summary.csv", SUMMARY_COLUMNS)
        if any(row["version"] != version_label(version) for row in rows):
            raise NotebookDataError(f"v{version}/summary.csv holds rows of another version")
        summary.extend(rows)
        if include_challenge:
            failures.extend(read_rows(root / f"v{version}" / "failures.csv", FAILURE_COLUMNS))
    speedup = read_rows(root / "speedup.csv", SPEEDUP_COLUMNS) if len(versions) > 1 else []
    check_coverage(summary, failures, [version_label(v) for v in sorted(versions)], include_challenge)
    return BenchmarkData(root, environment, summary, speedup, failures)


# ---------------------------------------------------------------- tables

def fmt(value, digits=2, suffix=""):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return MISSING
    return f"{value:.{digits}f}{suffix}"


def markdown_table(header, body):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(cells) + " |" for cells in body]
    return "\n".join(lines)


def configurations(data):
    """Standard configurations, then the challenge ones the session ran, in report order."""
    sites = [*BENCHMARK_SITES]
    if data.environment.get("include_challenge"):
        sites.append(CHALLENGE_SITE)
    return [(site, size) for site in sites for size in SIZES]


def stage_table(data, version, include_min=False):
    """Average per-stage time in ms, with optional minimum Total_ms, transfer and kernel totals."""
    gpu = version != "V0"
    header = [
        "Site", "Size", *STAGES, "Total",
        *(["Min"] if include_min else []),
        *(["H2D", "D2H", "Kernel"] if gpu else []),
        "Hot stage",
    ]
    averages = data.averages(version)
    minima = data.minima(version) if include_min else {}
    body = []
    for site, size in configurations(data):
        row = averages.get((site, size))
        if row is None:
            failure = data.failure(version, site, size)
            status = f"failed: {failure['error']}" if failure else "not run"
            body.append([site, size, *[MISSING] * (len(header) - 3), status])
            continue
        hot_share = row[PCT_COLUMNS[STAGES.index(row["hot_stage"])]]
        min_row = minima.get((site, size))
        body.append([
            site, size,
            *(fmt(row[column]) for column in BASE_STAGE_COLUMNS),
            fmt(row["Total_ms"]),
            *([fmt(min_row["Total_ms"]) if min_row else MISSING] if include_min else []),
            *([fmt(row[column]) for column in CUDA_EXTRA_COLUMNS] if gpu else []),
            f"{row['hot_stage']} ({fmt(hot_share, 1)}%)",
        ])
    return markdown_table(header, body)


def dominant_stages(data, version):
    """Per size, the mean share of every stage over the three standard sites and the largest one."""
    averages = data.averages(version)
    result = {}
    for size in SIZES:
        shares = [sum(averages[(site, size)][column] for site in BENCHMARK_SITES) / len(BENCHMARK_SITES)
                  for column in PCT_COLUMNS]
        hot = max(range(len(shares)), key=lambda index: (shares[index], -index))
        result[size] = {"shares": dict(zip(STAGES, shares)), "hot_stage": STAGES[hot]}
    return result


def dominant_stage_table(data, version):
    shares = dominant_stages(data, version)
    body = [[size, *(fmt(shares[size]["shares"][stage], 1) for stage in STAGES), shares[size]["hot_stage"]]
            for size in SIZES]
    return markdown_table(["Size", *(f"{stage} %" for stage in STAGES), "Dominant"], body)


SITE_ORDER = (*BENCHMARK_SITES, CHALLENGE_SITE)


def speedup_rows(data, version=None):
    """Rows in report order: standard sites, then challenge; sizes small to large; versions."""
    rows = [row for row in data.speedup if version is None or row["version"] == version]
    return sorted(rows, key=lambda row: (SITE_ORDER.index(row["site"]), list(SIZES).index(row["size"]),
                                         int(row["version"].lstrip("V"))))


def speedup_table(data, version=None):
    """Total time, speedup vs V0 and vs the previous version, kernel time; failures as status."""
    header = ["Site", "Size", "Version", "Total ms", "vs V0", "vs prev", "Kernel ms", "Kernel vs V0"]
    body = [[row["site"], row["size"], row["version"], fmt(row["Total_ms"]),
             fmt(row["speedup_vs_v0"], suffix="x"), fmt(row["speedup_vs_prev"], suffix="x"),
             fmt(row["Total_Kernel_ms"]) if row["version"] != "V0" else MISSING,
             fmt(row["kernel_speedup_vs_v0"], suffix="x") if row["version"] != "V0" else MISSING]
            for row in speedup_rows(data, version)]
    body += [[row["site"], row["size"], row["version"], f"failed: {row['error']}", *[MISSING] * 4]
             for row in data.failures if version is None or row["version"] == version]
    return markdown_table(header, body)


def geomean(values):
    values = [value for value in values if value]
    return math.exp(sum(math.log(value) for value in values) / len(values)) if values else None


def geomean_speedups(data):
    """Per version, the geometric mean of speedup vs V0 over the nine standard configurations."""
    return {version: geomean(row["speedup_vs_v0"] for row in data.speedup
                             if row["version"] == version and row["site"] in BENCHMARK_SITES)
            for version in data.versions}


def best_version(data):
    """The version with the highest geometric-mean speedup vs V0 on the standard sites."""
    means = geomean_speedups(data)
    return max((version for version in means if means[version]), key=lambda version: means[version])


def geomean_table(data):
    means = geomean_speedups(data)
    return markdown_table(["Version", "Geomean speedup vs V0 (9 standard configs)"],
                          [[version, fmt(means[version], suffix="x")] for version in data.versions])


def failure_table(data):
    if not data.failures:
        return "No configuration failed."
    return markdown_table(["Version", "Site", "Size", "Exit code", "Error"],
                          [[row["version"], row["site"], row["size"], fmt(row["exit_code"], 0), row["error"]]
                           for row in data.failures])


# ---------------------------------------------------------------- charts

def plot_speedup_charts(data, out_dir):
    """speedup.png and stage_speedup_v<k>.png from the session's speedup.csv."""
    import plot_benchmark

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "speedup.png"
    plot_benchmark.plot_speedup(data.root / "speedup.csv", path)
    return [path, *plot_benchmark.plot_stage_speedups(data.root / "speedup.csv", out_dir)]


def plot_stage_breakdown(data, version, out_dir):
    """Stacked per-stage average time of `version`, one panel per site."""
    import plot_benchmark

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"stage_timing_{version.lower()}.png"
    plot_benchmark.plot_stacked(data.averages(version), BASE_STAGE_COLUMNS, "Average time (ms)", path)
    return path


# ---------------------------------------------------------------- gallery

def panorama_preview(data, version, site, size):
    """A bounded JPEG of one benchmark panorama, for IPython.display.Image(data=...)."""
    path = data.root / f"v{version[1:]}" / site / f"{size}_panorama.jpg"
    if not path.is_file():
        raise NotebookDataError(f"Missing panorama: {path}")
    return preview_image(path)


def gallery_entries(data, dataset_dir, version, size, sites=(*BENCHMARK_SITES, CHALLENGE_SITE)):
    """Inputs and panorama of each site; a failed configuration carries its status and log."""
    entries = []
    for site in sites:
        left, right = input_paths(dataset_dir, site, size)
        panorama = data.root / f"v{version[1:]}" / site / f"{size}_panorama.jpg"
        failure = data.failure(version, site, size)
        log = data.root / f"v{version[1:]}" / site / f"{size}.log"
        entries.append({
            "site": site, "size": size, "version": version, "left": left, "right": right,
            "panorama": panorama if failure is None and panorama.is_file() else None,
            "status": f"failed: {failure['error']}" if failure else ("ok" if panorama.is_file() else "missing"),
            "log": log if log.is_file() else None,
        })
    return entries


def log_tail(path, lines=3):
    return "\n".join(Path(path).read_text(encoding="utf-8").strip().splitlines()[-lines:]) if path else ""


def thumbnail(path, width=900):
    from PIL import Image

    with Image.open(path) as image:
        image = image.convert("RGB")
        image.thumbnail((width, width))
        return image.copy()


def plot_gallery(entries, out_path):
    """One row per entry: image A, image B and the panorama, or the failure status and log."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axes = plt.subplots(len(entries), 3, figsize=(15, 3.4 * len(entries)), squeeze=False,
                                gridspec_kw={"width_ratios": [1, 1, 2]})
    for row, entry in zip(axes, entries):
        name = f"{entry['site']}/{entry['size']} {entry['version']}"
        for axis, key, title in zip(row, ("left", "right"), ("A (left)", "B (right)")):
            axis.imshow(thumbnail(entry[key]))
            axis.set_title(f"{name} · {title}", fontsize=9)
        if entry["panorama"] is not None:
            row[2].imshow(thumbnail(entry["panorama"], 1600))
            row[2].set_title(f"{name} · panorama", fontsize=9)
        else:
            row[2].text(0.5, 0.5, f"{entry['status']}\n\n{log_tail(entry['log'])}", ha="center",
                        va="center", wrap=True, fontsize=9, family="monospace")
            row[2].set_title(f"{name} · no panorama", fontsize=9)
        for axis in row:
            axis.axis("off")
    figure.tight_layout()
    # JPEG keeps the embedded photos small in the saved notebook and its PDF export.
    out_path = Path(out_path).with_suffix(".jpg")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(out_path, dpi=90, bbox_inches="tight", pil_kwargs={"quality": 85})
    plt.close(figure)
    return out_path


# ---------------------------------------------------------------- compact report views


def version_speedup_table(data, version, prev_version=None):
    """Compact live timing & speedup table for one GPU version, including Minimum and Geomean."""
    averages = data.averages(version)
    minima = data.minima(version)
    v0_avg = data.averages("V0")
    show_prev = bool(prev_version and prev_version != "V0" and prev_version in data.versions)
    prev_avg = data.averages(prev_version) if show_prev else {}
    header = ["Site", "Size", "Avg (ms)", "Min (ms)", "vs V0", *([f"vs {prev_version}"] if show_prev else []), "Kernel (ms)"]
    body = []
    vs_v0_std, vs_prev_std = [], []
    for site, size in configurations(data):
        row = averages.get((site, size))
        if row is None:
            failure = data.failure(version, site, size)
            status = f"failed: {failure['error']}" if failure else "not run"
            body.append([site, size, status, *[MISSING] * (len(header) - 3)])
            continue
        min_row = minima.get((site, size))
        v0_row = v0_avg.get((site, size))
        prev_row = prev_avg.get((site, size))
        r_v0 = (v0_row["Total_ms"] / row["Total_ms"]) if (v0_row and row["Total_ms"]) else None
        r_prev = (prev_row["Total_ms"] / row["Total_ms"]) if (prev_row and row["Total_ms"]) else None
        if site in BENCHMARK_SITES:
            if r_v0:
                vs_v0_std.append(r_v0)
            if r_prev:
                vs_prev_std.append(r_prev)
        body.append([
            site, size,
            fmt(row["Total_ms"]),
            fmt(min_row["Total_ms"]) if min_row else MISSING,
            fmt(r_v0, suffix="×"),
            *([fmt(r_prev, suffix="×")] if show_prev else []),
            fmt(row["Total_Kernel_ms"]),
        ])
    body.append([
        "Geomean (9 chuẩn)", "—", "—", "—",
        fmt(geomean(vs_v0_std), suffix="×"),
        *([fmt(geomean(vs_prev_std), suffix="×")] if show_prev else []),
        "—",
    ])
    return markdown_table(header, body)


def compact_comparison_table(data):
    """Horizontal V0–V5 comparison table (9 standard configs + size-group & overall Geomean)."""
    versions = data.versions
    avgs = {v: data.averages(v) for v in versions}
    header = ["Size", "Site", *[f"{v} (ms)" for v in versions], f"{versions[-1]}/V0"]
    body = []
    for size in SIZES:
        for site in BENCHMARK_SITES:
            v0_ms = avgs["V0"][(site, size)]["Total_ms"]
            cells = [fmt(avgs[v][(site, size)]["Total_ms"]) for v in versions]
            last_ms = avgs[versions[-1]][(site, size)]["Total_ms"]
            body.append([size, site, *cells, fmt(v0_ms / last_ms, suffix="×")])
        # Per-size Geomean speedup vs V0 row
        gm_cells = []
        for v in versions:
            if v == "V0":
                gm_cells.append("1.00×")
            else:
                ratios = [avgs["V0"][(s, size)]["Total_ms"] / avgs[v][(s, size)]["Total_ms"] for s in BENCHMARK_SITES]
                gm_cells.append(fmt(geomean(ratios), suffix="×"))
        body.append([f"GM {size}", "vs V0", *gm_cells, gm_cells[-1]])
    # Overall 9-config Geomean row
    overall = []
    for v in versions:
        if v == "V0":
            overall.append("1.00×")
        else:
            ratios = [
                avgs["V0"][(s, sz)]["Total_ms"] / avgs[v][(s, sz)]["Total_ms"]
                for s in BENCHMARK_SITES for sz in SIZES
            ]
            overall.append(fmt(geomean(ratios), suffix="×"))
    body.append(["GM 9 chuẩn", "vs V0", *overall, overall[-1]])
    return markdown_table(header, body)


def geomean_summary_table(data):
    """Geomean speedup vs V0 and vs previous version across the 9 standard configurations."""
    versions = data.versions
    avgs = {v: data.averages(v) for v in versions}
    header = ["Phiên bản", "Small vs V0", "Medium vs V0", "Large vs V0", "GM 9 chuẩn vs V0", "GM vs bản trước"]
    body = []
    for idx, v in enumerate(versions):
        row = [v]
        for size in SIZES:
            if v == "V0":
                row.append("1.00×")
            else:
                r = [avgs["V0"][(s, size)]["Total_ms"] / avgs[v][(s, size)]["Total_ms"] for s in BENCHMARK_SITES]
                row.append(fmt(geomean(r), suffix="×"))
        if v == "V0":
            row.extend(["1.00×", MISSING])
        else:
            r_all = [
                avgs["V0"][(s, sz)]["Total_ms"] / avgs[v][(s, sz)]["Total_ms"]
                for s in BENCHMARK_SITES for sz in SIZES
            ]
            prev = versions[idx - 1]
            r_prev = [
                avgs[prev][(s, sz)]["Total_ms"] / avgs[v][(s, sz)]["Total_ms"]
                for s in BENCHMARK_SITES for sz in SIZES
            ]
            row.extend([fmt(geomean(r_all), suffix="×"), fmt(geomean(r_prev), suffix="×")])
        body.append(row)
    return markdown_table(header, body)


def show_source_lines(repo_root, relative, identifiers, strip_comments=False, lang="cpp"):
    """Return a clean fenced Markdown snippet of selected lines from `relative`."""
    lines = (Path(repo_root) / relative).read_text(encoding="utf-8").splitlines()
    picked = []
    for item in identifiers:
        matches = [(num, line) for num, line in enumerate(lines, 1) if item in line]
        if not matches:
            raise ValueError(f"{relative}: missing source statement {item!r}")
        num, text = matches[0]
        if strip_comments and "//" in text:
            text = text.split("//", 1)[0].rstrip()
        picked.append(f"{num:>4} | {text.strip()}")
    return f"**`{relative}`**\n```{lang}\n" + "\n".join(picked) + "\n```"


def show_source_block(repo_root, relative, start_pattern, max_lines=32, lang="cpp"):
    """Return a contiguous fenced Markdown block starting at `start_pattern` from `relative`."""
    lines = (Path(repo_root) / relative).read_text(encoding="utf-8").splitlines()
    start_idx = next((i for i, line in enumerate(lines) if start_pattern in line), None)
    if start_idx is None:
        raise ValueError(f"{relative}: missing start pattern {start_pattern!r}")
    end_idx = min(len(lines), start_idx + max_lines)
    # Trim cleanly at closing top-level brace if found after start
    depth = 0
    seen_brace = False
    for i in range(start_idx, end_idx):
        depth += lines[i].count("{") - lines[i].count("}")
        if "{" in lines[i]:
            seen_brace = True
        if seen_brace and depth <= 0:
            end_idx = i + 1
            break
    body = [f"{i + 1:>4} | {lines[i]}" for i in range(start_idx, end_idx)]
    return f"**`{relative}` (dòng {start_idx + 1}–{end_idx})**\n```{lang}\n" + "\n".join(body) + "\n```"


def run_v5_schedule_comparison(repo_root, stitch, dataset_dir, out_dir, runs=5):
    """Run live V5 sequential vs dual comparison with --v5-detail-csv on the 9 standard configs."""
    from run_benchmark import parse_version_csv

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "v5_schedule_comparison.csv"
    rows = []
    for size in SIZES:
        for site in BENCHMARK_SITES:
            left, right = input_paths(dataset_dir, site, size)
            rec = {"site": site, "size": size}
            for mode in ("sequential", "dual"):
                detail_csv = out_dir / f"v5_{mode}_{site}_{size}_detail.csv"
                out_img = out_dir / f"v5_{mode}_{site}_{size}.jpg"
                cmd = [
                    str(stitch), str(left), str(right), str(out_img),
                    "--version", "5", "--runs", str(runs),
                    "--v5-schedule", mode, "--v5-detail-csv", str(detail_csv),
                ]
                proc = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True)
                if proc.returncode != 0:
                    raise NotebookDataError(f"V5 {mode} failed on {site}/{size}: {proc.stderr.strip()}")
                parsed = parse_version_csv(proc.stdout, runs=runs, version=5)
                rec[f"total_{mode}_avg"] = parsed["average"]["Total_ms"]
                rec[f"total_{mode}_min"] = parsed["minimum"]["Total_ms"]
                with detail_csv.open(encoding="utf-8", newline="") as f:
                    drows = list(csv.DictReader(f))
                rec[f"pres4_{mode}_avg"] = sum(float(r["PreS4_ms"]) for r in drows) / len(drows)
            rec["dual_vs_seq"] = rec["total_sequential_avg"] / rec["total_dual_avg"]
            rec["pres4_speedup"] = rec["pres4_sequential_avg"] / rec["pres4_dual_avg"]
            rows.append(rec)
    fieldnames = [
        "site", "size", "total_sequential_avg", "total_sequential_min",
        "total_dual_avg", "total_dual_min", "dual_vs_seq",
        "pres4_sequential_avg", "pres4_dual_avg", "pres4_speedup",
    ]
    with summary_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return rows


def load_v5_schedule_comparison(out_dir):
    path = Path(out_dir) / "v5_schedule_comparison.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return [
            {k: v if k in ("site", "size") else float(v) for k, v in row.items()}
            for row in csv.DictReader(f)
        ]


def v5_schedule_table(rows):
    """Format the live V5 sequential vs dual ablation table with Geomean."""
    if not rows:
        return "*Chưa có dữ liệu đối chứng V5 sequential vs dual.*"
    header = [
        "Size", "Site", "V5 Seq Avg (ms)", "V5 Dual Avg (ms)", "Dual/Seq",
        "Pre-S4 Seq (ms)", "Pre-S4 Dual (ms)", "Pre-S4 ×",
    ]
    body = [
        [
            r["size"], r["site"],
            fmt(r["total_sequential_avg"]), fmt(r["total_dual_avg"]),
            fmt(r["dual_vs_seq"], suffix="×"),
            fmt(r["pres4_sequential_avg"]), fmt(r["pres4_dual_avg"]),
            fmt(r["pres4_speedup"], suffix="×"),
        ]
        for r in rows
    ]
    body.append([
        "GM 9 chuẩn", "—", "—", "—",
        fmt(geomean(r["dual_vs_seq"] for r in rows), suffix="×"),
        "—", "—",
        fmt(geomean(r["pres4_speedup"] for r in rows), suffix="×"),
    ])
    return markdown_table(header, body)


def plot_stage_speedups_log(data, out_dir):
    """Plot per-stage speedup vs V0 on a log10 scale across GPU versions (readable for S4 and S5/S6)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    gpu_versions = [v for v in data.versions if v != "V0"]
    v0_avg = data.averages("V0")
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.4), sharey=True)
    x = np.arange(len(STAGES))
    width = 0.78 / max(1, len(gpu_versions))
    colors = ["#64748b", "#3b82f6", "#0ea5e9", "#10b981", "#f59e0b"]

    for ax, size in zip(axes, SIZES):
        for idx, v in enumerate(gpu_versions):
            v_avg = data.averages(v)
            vals = []
            for col in BASE_STAGE_COLUMNS:
                ratios = [v0_avg[(s, size)][col] / v_avg[(s, size)][col] for s in BENCHMARK_SITES if v_avg[(s, size)][col] > 0]
                vals.append(geomean(ratios) or 1.0)
            offset = (idx - (len(gpu_versions) - 1) / 2) * width
            ax.bar(x + offset, vals, width, label=v, color=colors[idx % len(colors)])
        ax.set_yscale("log")
        ax.axhline(1.0, color="#334155", linewidth=0.8, linestyle="--")
        ax.set_xticks(x)
        ax.set_xticklabels(STAGES)
        ax.set_title(f"Stage speedup vs V0 · {size} (GM 3 site)")
        ax.grid(axis="y", which="both", linestyle=":", alpha=0.5)
    axes[0].set_ylabel("Speedup vs V0 (thang log)")
    axes[0].legend(loc="upper left", ncol=len(gpu_versions), fontsize=8, frameon=True)
    fig.tight_layout()
    path = out_dir / "stage_speedup_log.png"
    fig.savefig(path, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def plot_best_breakdown(data, version, out_dir):
    """Stacked stage breakdown including H2D and D2H, with actual Total_ms marker for overlap clarity."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    avgs = data.averages(version)
    cols = ["H2D_ms", *BASE_STAGE_COLUMNS, "D2H_ms"] if version != "V0" else list(BASE_STAGE_COLUMNS)
    labels = ["H2D", *STAGES, "D2H"] if version != "V0" else list(STAGES)
    colors = ["#94a3b8", "#3b82f6", "#06b6d4", "#10b981", "#eab308", "#ef4444", "#8b5cf6", "#475569"]

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.4), sharey=False)
    x = np.arange(len(SIZES))
    for ax, site in zip(axes, BENCHMARK_SITES):
        bottom = np.zeros(len(SIZES))
        for col, lbl, clr in zip(cols, labels, colors):
            vals = np.array([avgs[(site, sz)][col] for sz in SIZES], dtype=float)
            ax.bar(x, vals, bottom=bottom, width=0.55, label=lbl, color=clr)
            bottom += vals
        totals = [avgs[(site, sz)]["Total_ms"] for sz in SIZES]
        ax.plot(x, totals, color="#111827", marker="D", markersize=6, linewidth=1.5, linestyle="--", label="Total_ms thực đo")
        ax.set_xticks(x)
        ax.set_xticklabels(SIZES)
        ax.set_title(f"{site} · {version}")
        ax.set_ylabel("Thời gian (ms)")
        ax.grid(axis="y", linestyle=":", alpha=0.5)
    axes[0].legend(loc="upper left", fontsize=7.8, ncol=2, frameon=True)
    title = f"Phân rã thời gian từng stage + H2D/D2H của {version}"
    if version == "V5":
        title += " (lưu ý: H2D và S1–S3 cộng hai stream chồng lấn nên tổng cột có thể lớn hơn Total_ms)"
    fig.suptitle(title, fontsize=10.5)
    fig.tight_layout()
    path = out_dir / f"stage_breakdown_{version.lower()}.png"
    fig.savefig(path, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def verify_live_parity(data):
    """Check dimensions and max RGB channel diff of V1–V5 live panoramas against V0 on standard sites."""
    from PIL import Image
    import numpy as np

    gpu_versions = [v for v in data.versions if v != "V0"]
    header = ["Phiên bản", "Cấu hình chuẩn khớp kích thước", "Max RGB delta vs V0 (9 chuẩn)", "Trạng thái challenge"]
    body = []
    for v in gpu_versions:
        v_num = v[1:]
        same_dims = 0
        max_rgb = 0
        for site in BENCHMARK_SITES:
            for size in SIZES:
                p0 = data.root / "v0" / site / f"{size}_panorama.jpg"
                pv = data.root / f"v{v_num}" / site / f"{size}_panorama.jpg"
                if not (p0.is_file() and pv.is_file()):
                    continue
                with Image.open(p0) as i0, Image.open(pv) as iv:
                    a0 = np.asarray(i0.convert("RGB"), dtype=np.int16)
                    av = np.asarray(iv.convert("RGB"), dtype=np.int16)
                if a0.shape == av.shape:
                    same_dims += 1
                    diff = int(np.max(np.abs(a0 - av)))
                    if diff > max_rgb:
                        max_rgb = diff
        ch_fails = [f"{r['size']}:{r['error']}" for r in data.failures if r["version"] == v and r["site"] == CHALLENGE_SITE]
        ch_ok = [sz for sz in SIZES if (CHALLENGE_SITE, sz) in data.averages(v)]
        ch_summary = ", ".join([*(f"{sz}:Success" for sz in ch_ok), *ch_fails]) or "—"
        body.append([v, f"{same_dims}/9", f"{max_rgb} mức/kênh", ch_summary])
    return markdown_table(header, body)


# ---------------------------------------------------------------- styled HTML tables

STYLE_BEST = "background-color:rgba(30, 58, 138, 0.14); font-weight:700;"
STYLE_SUMMARY = "border-top:1.5px solid rgba(128, 128, 128, 0.55); font-weight:600;"
STYLE_WARN = "background-color:rgba(230, 159, 0, 0.32); font-weight:700;"
STYLE_HOT = "background-color:rgba(230, 159, 0, 0.22); font-weight:600;"
STYLE_FAIL = "background-color:rgba(220, 38, 38, 0.16); font-weight:600;"
STYLE_ACCENT = "background-color:rgba(30, 58, 138, 0.10); font-weight:600;"
STYLE_TOTAL = "font-weight:600;"


def render_html_table(headers, rows, align=None, cell_styles=None, row_styles=None, note=None):
    """Render a minimalist Midterm-style HTML table (thin rules, translucent highlights, theme-safe)."""
    align = align or ["left"] * len(headers)
    cell_styles = cell_styles or {}
    row_styles = row_styles or {}

    parts = ['<div style="overflow-x:auto; margin:4px 0 14px 0;">']
    if note:
        parts.append(
            f'<div style="font-size:13px; opacity:0.8; margin:0 0 6px 0;">'
            f'{html.escape(note)}</div>'
        )
    parts.append(
        '<table style="border-collapse:collapse; font-size:13.5px; line-height:1.45; '
        'margin:0;">'
    )
    parts.append("<thead><tr>")
    for idx, col in enumerate(headers):
        al = align[idx] if idx < len(align) else "left"
        parts.append(
            f'<th style="text-align:{al}; font-weight:600; '
            f'padding:6px 12px; border-bottom:1.5px solid #888; '
            f'white-space:nowrap;">{html.escape(str(col))}</th>'
        )
    parts.append("</tr></thead><tbody>")

    for r_idx, row in enumerate(rows):
        r_style = row_styles.get(r_idx, "")
        tr_attr = f' style="{r_style}"' if r_style else ""
        parts.append(f"<tr{tr_attr}>")
        for c_idx, val in enumerate(row):
            al = align[c_idx] if c_idx < len(align) else "left"
            extra = cell_styles.get((r_idx, c_idx), "")
            if isinstance(val, tuple) and len(val) == 2 and val[0] == "raw":
                rendered = val[1]
            else:
                rendered = html.escape(str(val))
            parts.append(
                f'<td style="text-align:{al}; padding:5px 12px; '
                f'border-bottom:1px solid rgba(128,128,128,0.25); '
                f'font-variant-numeric:tabular-nums; white-space:nowrap; {extra}">{rendered}</td>'
            )
        parts.append("</tr>")

    parts.append("</tbody></table></div>")
    return "".join(parts)


PARAMETER_SPECS = (
    ("S1", "src/common/v0_config.h", "kV0GaussianSigma", "Độ lệch chuẩn Gaussian lọc ảnh xám"),
    ("S1", "src/common/v0_config.h", "kV0GaussianRadius", "Bán kính kernel lọc Gaussian (cửa sổ 7×7)"),
    ("S2", "src/common/v0_config.h", "kV0FastThreshold", "Ngưỡng tương phản góc FAST trên thang [0, 1]"),
    ("S2", "src/common/v0_config.h", "kV0MaxKeypoints", "Số keypoint tối đa giữ lại mỗi ảnh sau top-K"),
    ("S2", "src/common/fast_corner.h", "kFastArcLength", "Độ dài cung liên tiếp trên vòng tròn 16 pixel"),
    ("S3", "src/common/brief_pattern.h", "kBriefTests", "Độ dài descriptor nhị phân BRIEF (bit)"),
    ("S3", "src/common/brief_pattern.h", "kBriefPatchRadius", "Bán kính cửa sổ lấy mẫu BRIEF (31×31 pixel)"),
    ("S3", "src/common/brief_pattern.h", "kBriefSmoothSigma", "Độ lệch chuẩn làm mượt riêng trước BRIEF"),
    ("S3", "src/common/brief_pattern.h", "kBriefSmoothRadius", "Bán kính cửa sổ làm mượt trước BRIEF (9×9)"),
    ("S4", "src/common/feature_support.h", "kRatio", "Ngưỡng Lowe's ratio test (d1 < ratio · d2)"),
    ("S5", "src/common/feature_support.h", "kMaxIterations", "Số vòng lặp tối đa RANSAC"),
    ("S5", "src/common/feature_support.h", "kConfidence", "Độ tin cậy dừng sớm thích nghi của RANSAC"),
    ("S5", "src/common/feature_support.h", "kSeed", "Seed cố định cho bộ sinh số giả ngẫu nhiên"),
    ("S5", "src/common/feature_support.h", "kReferenceThreshold", "Ngưỡng sai số inlier tham chiếu (px, tỉ lệ theo đường chéo)"),
    ("S6", "src/common/s6_cuda_setup.cuh", "kCoordinateEpsilon", "Ngưỡng kiểm tra mẫu số phép chiếu đồng nhất"),
    ("S6", "src/common/s6_cuda_setup.cuh", "kMaxCanvasDimension", "Giới hạn cạnh tối đa của canvas panorama (px)"),
    ("S6", "src/common/s6_cuda_setup.cuh", "kMaxCanvasPixels", "Giới hạn tổng số pixel canvas (chống suy biến H)"),
)


def extract_parameter_rows(repo_root):
    """Read constant values directly from src/common/ headers without hardcoding."""
    cache = {}
    rows = []
    for stage, rel, name, meaning in PARAMETER_SPECS:
        if rel not in cache:
            cache[rel] = (Path(repo_root) / rel).read_text(encoding="utf-8")
        pattern = rf"\b{re.escape(name)}\s*=\s*([^;]+);"
        match = re.search(pattern, cache[rel])
        if not match:
            raise ValueError(f"{rel}: missing constant {name!r}")
        raw_val = match.group(1).strip().rstrip("fFuUlL")
        rows.append((stage, name, raw_val, rel, meaning))
    return rows


def parameters_table(repo_root):
    """Markdown table of shared algorithm parameters read directly from src/common/."""
    rows = [
        [stage, f"`{name}`", f"`{val}`", f"`{rel}`", meaning]
        for stage, name, val, rel, meaning in extract_parameter_rows(repo_root)
    ]
    return markdown_table(["Stage", "Hằng số", "Giá trị", "Tệp nguồn", "Vai trò"], rows)


def parameters_table_html(repo_root):
    """Styled HTML table of shared parameters parsed live from src/common/."""
    headers = ["Stage", "Hằng số", "Giá trị", "Tệp nguồn", "Vai trò"]
    align = ["center", "left", "right", "left", "left"]
    rows = []
    cell_styles = {}
    for r_idx, (stage, name, val, rel, meaning) in enumerate(extract_parameter_rows(repo_root)):
        rows.append([
            stage,
            ("raw", f'<code style="font-size:12.5px;">{html.escape(name)}</code>'),
            val,
            ("raw", f'<code style="font-size:12px; opacity:0.85;">{html.escape(rel)}</code>'),
            meaning,
        ])
        cell_styles[(r_idx, 0)] = "font-weight:600;"
        cell_styles[(r_idx, 2)] = "font-weight:600;"
        cell_styles[(r_idx, 4)] = "white-space:normal;"
    return render_html_table(headers, rows, align=align, cell_styles=cell_styles)


def stage_table_html(data, version, include_min=False):
    """Styled HTML per-stage timing table highlighting each row's hot stage and failure rows."""
    gpu = version != "V0"
    headers = [
        "Site", "Size", *STAGES, "Total",
        *(["Min"] if include_min else []),
        *(["H2D", "D2H", "Kernel"] if gpu else []),
        "Hot stage",
    ]
    align = ["left", "left", *(["right"] * (len(headers) - 3)), "left"]
    averages = data.averages(version)
    minima = data.minima(version) if include_min else {}
    total_col = 2 + len(STAGES)
    hot_col = len(headers) - 1
    body, cell_styles, row_styles = [], {}, {}

    for r_idx, (site, size) in enumerate(configurations(data)):
        row = averages.get((site, size))
        if row is None:
            failure = data.failure(version, site, size)
            status = f"failed: {failure['error']}" if failure else "not run"
            body.append([site, size, *[MISSING] * (len(headers) - 3), status])
            cell_styles[(r_idx, hot_col)] = STYLE_FAIL
            continue
        hot_stage = row["hot_stage"]
        hot_idx = STAGES.index(hot_stage)
        hot_share = row[PCT_COLUMNS[hot_idx]]
        min_row = minima.get((site, size))
        body.append([
            site, size,
            *(fmt(row[column]) for column in BASE_STAGE_COLUMNS),
            fmt(row["Total_ms"]),
            *([fmt(min_row["Total_ms"]) if min_row else MISSING] if include_min else []),
            *([fmt(row[column]) for column in CUDA_EXTRA_COLUMNS] if gpu else []),
            f"{hot_stage} ({fmt(hot_share, 1)}%)",
        ])
        cell_styles[(r_idx, 2 + hot_idx)] = STYLE_HOT
        cell_styles[(r_idx, total_col)] = STYLE_TOTAL
        cell_styles[(r_idx, hot_col)] = STYLE_WARN if hot_share >= 50.0 else STYLE_HOT
    return render_html_table(headers, body, align=align, cell_styles=cell_styles, row_styles=row_styles)


def dominant_stage_table_html(data, version):
    """Styled HTML table of mean stage shares per resolution, highlighting the dominant stage."""
    shares = dominant_stages(data, version)
    headers = ["Size", *(f"{stage} (%)" for stage in STAGES), "Dominant"]
    align = ["left", *(["right"] * len(STAGES)), "center"]
    body, cell_styles = [], {}
    for r_idx, size in enumerate(SIZES):
        dom = shares[size]["hot_stage"]
        dom_idx = STAGES.index(dom)
        body.append([size, *(fmt(shares[size]["shares"][stage], 1) for stage in STAGES), dom])
        cell_styles[(r_idx, 1 + dom_idx)] = STYLE_WARN
        cell_styles[(r_idx, len(headers) - 1)] = STYLE_ACCENT
    return render_html_table(headers, body, align=align, cell_styles=cell_styles)


def version_speedup_table_html(data, version, prev_version=None):
    """Styled HTML speedup table for one GPU version highlighting best speedup, regressions and Geomean."""
    averages = data.averages(version)
    minima = data.minima(version)
    v0_avg = data.averages("V0")
    show_prev = bool(prev_version and prev_version != "V0" and prev_version in data.versions)
    prev_avg = data.averages(prev_version) if show_prev else {}
    headers = ["Site", "Size", "Avg (ms)", "Min (ms)", "vs V0", *([f"vs {prev_version}"] if show_prev else []), "Kernel (ms)"]
    align = ["left", "left", *(["right"] * (len(headers) - 2))]
    body, cell_styles, row_styles = [], {}, {}
    vs_v0_std, vs_prev_std = [], []
    std_v0_cells, std_prev_cells = [], []

    for r_idx, (site, size) in enumerate(configurations(data)):
        row = averages.get((site, size))
        if row is None:
            failure = data.failure(version, site, size)
            status = f"failed: {failure['error']}" if failure else "not run"
            body.append([site, size, status, *[MISSING] * (len(headers) - 3)])
            cell_styles[(r_idx, 2)] = STYLE_FAIL
            continue
        min_row = minima.get((site, size))
        v0_row = v0_avg.get((site, size))
        prev_row = prev_avg.get((site, size))
        r_v0 = (v0_row["Total_ms"] / row["Total_ms"]) if (v0_row and row["Total_ms"]) else None
        r_prev = (prev_row["Total_ms"] / row["Total_ms"]) if (prev_row and row["Total_ms"]) else None
        if site in BENCHMARK_SITES:
            if r_v0:
                vs_v0_std.append(r_v0)
                std_v0_cells.append((r_idx, r_v0))
            if r_prev:
                vs_prev_std.append(r_prev)
                std_prev_cells.append((r_idx, r_prev))
        body.append([
            site, size,
            fmt(row["Total_ms"]),
            fmt(min_row["Total_ms"]) if min_row else MISSING,
            fmt(r_v0, suffix="×"),
            *([fmt(r_prev, suffix="×")] if show_prev else []),
            fmt(row["Total_Kernel_ms"]),
        ])
        if show_prev and r_prev is not None and r_prev < 1.0:
            cell_styles[(r_idx, 5)] = STYLE_WARN

    if std_v0_cells:
        best_r = max(std_v0_cells, key=lambda item: item[1])[0]
        cell_styles[(best_r, 4)] = STYLE_BEST
    if show_prev and std_prev_cells:
        best_pr, best_pv = max(std_prev_cells, key=lambda item: item[1])
        if best_pv >= 1.0:
            cell_styles[(best_pr, 5)] = STYLE_BEST

    gm_idx = len(body)
    gm_v0 = geomean(vs_v0_std)
    gm_prev = geomean(vs_prev_std) if show_prev else None
    body.append([
        "Geomean (9 chuẩn)", MISSING, MISSING, MISSING,
        fmt(gm_v0, suffix="×"),
        *([fmt(gm_prev, suffix="×")] if show_prev else []),
        MISSING,
    ])
    row_styles[gm_idx] = STYLE_SUMMARY
    cell_styles[(gm_idx, 4)] = STYLE_BEST
    if show_prev and gm_prev is not None:
        cell_styles[(gm_idx, 5)] = STYLE_BEST if gm_prev >= 1.0 else STYLE_WARN
    return render_html_table(headers, body, align=align, cell_styles=cell_styles, row_styles=row_styles)


def geomean_summary_table_html(data):
    """Styled HTML Geomean summary table highlighting the best version in every resolution column."""
    versions = data.versions
    avgs = {v: data.averages(v) for v in versions}
    headers = ["Phiên bản", "Small vs V0", "Medium vs V0", "Large vs V0", "GM 9 chuẩn vs V0", "GM vs bản trước"]
    align = ["left", "right", "right", "right", "right", "right"]
    body, numeric_cols = [], {c: [] for c in range(1, 6)}
    cell_styles, row_styles = {}, {}

    for r_idx, v in enumerate(versions):
        row = [v]
        for c_idx, size in enumerate(SIZES, start=1):
            val = 1.0 if v == "V0" else geomean(
                avgs["V0"][(s, size)]["Total_ms"] / avgs[v][(s, size)]["Total_ms"] for s in BENCHMARK_SITES
            )
            row.append(fmt(val, suffix="×"))
            numeric_cols[c_idx].append((r_idx, val))
        if v == "V0":
            row.extend(["1.00×", MISSING])
            numeric_cols[4].append((r_idx, 1.0))
        else:
            gm_all = geomean(
                avgs["V0"][(s, sz)]["Total_ms"] / avgs[v][(s, sz)]["Total_ms"]
                for s in BENCHMARK_SITES for sz in SIZES
            )
            prev = versions[r_idx - 1]
            gm_prev = geomean(
                avgs[prev][(s, sz)]["Total_ms"] / avgs[v][(s, sz)]["Total_ms"]
                for s in BENCHMARK_SITES for sz in SIZES
            )
            row.extend([fmt(gm_all, suffix="×"), fmt(gm_prev, suffix="×")])
            numeric_cols[4].append((r_idx, gm_all))
            numeric_cols[5].append((r_idx, gm_prev))
        body.append(row)

    for c_idx in (1, 2, 3, 4):
        best_r = max(numeric_cols[c_idx], key=lambda item: item[1] or 0.0)[0]
        cell_styles[(best_r, c_idx)] = STYLE_BEST
    if numeric_cols[5]:
        best_jump_r = max(numeric_cols[5], key=lambda item: item[1] or 0.0)[0]
        cell_styles[(best_jump_r, 5)] = STYLE_ACCENT
    best_overall_r = max(numeric_cols[4], key=lambda item: item[1] or 0.0)[0]
    row_styles[best_overall_r] = "background-color:rgba(30, 58, 138, 0.07); font-weight:600;"
    cell_styles[(best_overall_r, 0)] = "font-weight:700;"
    return render_html_table(headers, body, align=align, cell_styles=cell_styles, row_styles=row_styles)


def compact_comparison_table_html(data):
    """Styled HTML V0–V5 comparison table highlighting the fastest Total_ms in every row."""
    versions = data.versions
    avgs = {v: data.averages(v) for v in versions}
    headers = ["Size", "Site", *[f"{v} (ms)" for v in versions], f"{versions[-1]}/V0"]
    align = ["left", "left", *(["right"] * (len(versions) + 1))]
    body, cell_styles, row_styles = [], {}, {}
    peak_ratio = (-1, 0.0)

    for size in SIZES:
        for site in BENCHMARK_SITES:
            r_idx = len(body)
            v0_ms = avgs["V0"][(site, size)]["Total_ms"]
            times = [avgs[v][(site, size)]["Total_ms"] for v in versions]
            last_ratio = v0_ms / times[-1]
            body.append([size, site, *(fmt(t) for t in times), fmt(last_ratio, suffix="×")])
            best_v = min(range(len(times)), key=lambda i: times[i])
            cell_styles[(r_idx, 2 + best_v)] = STYLE_BEST
            if last_ratio > peak_ratio[1]:
                peak_ratio = (r_idx, last_ratio)

        gm_idx = len(body)
        gm_vals = [
            1.0 if v == "V0" else geomean(
                avgs["V0"][(s, size)]["Total_ms"] / avgs[v][(s, size)]["Total_ms"] for s in BENCHMARK_SITES
            )
            for v in versions
        ]
        body.append([f"GM {size}", "vs V0", *(fmt(x, suffix="×") for x in gm_vals), fmt(gm_vals[-1], suffix="×")])
        row_styles[gm_idx] = STYLE_SUMMARY
        best_gm = max(range(len(gm_vals)), key=lambda i: gm_vals[i])
        cell_styles[(gm_idx, 2 + best_gm)] = STYLE_BEST

    overall_idx = len(body)
    overall_vals = [
        1.0 if v == "V0" else geomean(
            avgs["V0"][(s, sz)]["Total_ms"] / avgs[v][(s, sz)]["Total_ms"]
            for s in BENCHMARK_SITES for sz in SIZES
        )
        for v in versions
    ]
    body.append([
        "GM 9 chuẩn", "vs V0",
        *(fmt(x, suffix="×") for x in overall_vals),
        fmt(overall_vals[-1], suffix="×"),
    ])
    row_styles[overall_idx] = STYLE_SUMMARY
    best_all = max(range(len(overall_vals)), key=lambda i: overall_vals[i])
    cell_styles[(overall_idx, 2 + best_all)] = STYLE_BEST
    cell_styles[(overall_idx, len(headers) - 1)] = STYLE_BEST
    if peak_ratio[0] >= 0:
        cell_styles[(peak_ratio[0], len(headers) - 1)] = STYLE_BEST
    return render_html_table(headers, body, align=align, cell_styles=cell_styles, row_styles=row_styles)


def v5_schedule_table_html(rows):
    """Styled HTML live ablation table for V5 Sequential vs V5 Dual."""
    if not rows:
        return "<p><em>Chưa có dữ liệu đối chứng V5 sequential vs dual.</em></p>"
    headers = [
        "Size", "Site", "V5 Seq Avg (ms)", "V5 Dual Avg (ms)", "Dual/Seq",
        "Pre-S4 Seq (ms)", "Pre-S4 Dual (ms)", "Pre-S4 ×",
    ]
    align = ["left", "left", "right", "right", "right", "right", "right", "right"]
    body, cell_styles, row_styles = [], {}, {}
    best_dual = max(range(len(rows)), key=lambda i: rows[i]["dual_vs_seq"])
    best_pre = max(range(len(rows)), key=lambda i: rows[i]["pres4_speedup"])

    for r_idx, r in enumerate(rows):
        body.append([
            r["size"], r["site"],
            fmt(r["total_sequential_avg"]), fmt(r["total_dual_avg"]),
            fmt(r["dual_vs_seq"], suffix="×"),
            fmt(r["pres4_sequential_avg"]), fmt(r["pres4_dual_avg"]),
            fmt(r["pres4_speedup"], suffix="×"),
        ])
        if r["dual_vs_seq"] < 1.0:
            cell_styles[(r_idx, 4)] = STYLE_WARN
        elif r_idx == best_dual:
            cell_styles[(r_idx, 4)] = STYLE_BEST
        if r_idx == best_pre:
            cell_styles[(r_idx, 7)] = STYLE_BEST
        elif r["pres4_speedup"] >= 1.25:
            cell_styles[(r_idx, 7)] = STYLE_ACCENT

    gm_idx = len(body)
    gm_dual = geomean(r["dual_vs_seq"] for r in rows)
    gm_pre = geomean(r["pres4_speedup"] for r in rows)
    body.append([
        "GM 9 chuẩn", MISSING, MISSING, MISSING,
        fmt(gm_dual, suffix="×"),
        MISSING, MISSING,
        fmt(gm_pre, suffix="×"),
    ])
    row_styles[gm_idx] = STYLE_SUMMARY
    cell_styles[(gm_idx, 4)] = STYLE_ACCENT if gm_dual >= 1.0 else STYLE_WARN
    cell_styles[(gm_idx, 7)] = STYLE_BEST
    return render_html_table(headers, body, align=align, cell_styles=cell_styles, row_styles=row_styles)


def failure_table_html(data):
    """Styled HTML failure table highlighting error codes."""
    if not data.failures:
        return "<p>Không có cấu hình nào thất bại.</p>"
    headers = ["Version", "Site", "Size", "Exit code", "Error"]
    align = ["left", "left", "left", "right", "left"]
    body = [
        [row["version"], row["site"], row["size"], fmt(row["exit_code"], 0), row["error"]]
        for row in data.failures
    ]
    cell_styles = {(r_idx, 4): STYLE_FAIL for r_idx in range(len(body))}
    return render_html_table(headers, body, align=align, cell_styles=cell_styles)


def verify_live_parity_html(data):
    """Styled HTML table summarizing live panorama parity against V0."""
    from PIL import Image
    import numpy as np

    gpu_versions = [v for v in data.versions if v != "V0"]
    headers = ["Phiên bản", "Cấu hình chuẩn khớp kích thước", "Max RGB delta vs V0 (9 chuẩn)", "Trạng thái challenge"]
    align = ["left", "center", "center", "left"]
    body, cell_styles = [], {}
    for r_idx, v in enumerate(gpu_versions):
        v_num = v[1:]
        same_dims = 0
        max_rgb = 0
        for site in BENCHMARK_SITES:
            for size in SIZES:
                p0 = data.root / "v0" / site / f"{size}_panorama.jpg"
                pv = data.root / f"v{v_num}" / site / f"{size}_panorama.jpg"
                if not (p0.is_file() and pv.is_file()):
                    continue
                with Image.open(p0) as i0, Image.open(pv) as iv:
                    a0 = np.asarray(i0.convert("RGB"), dtype=np.int16)
                    av = np.asarray(iv.convert("RGB"), dtype=np.int16)
                if a0.shape == av.shape:
                    same_dims += 1
                    diff = int(np.max(np.abs(a0 - av)))
                    if diff > max_rgb:
                        max_rgb = diff
        ch_fails = [f"{r['size']}:{r['error']}" for r in data.failures if r["version"] == v and r["site"] == CHALLENGE_SITE]
        ch_ok = [sz for sz in SIZES if (CHALLENGE_SITE, sz) in data.averages(v)]
        ch_summary = ", ".join([*(f"{sz}:Success" for sz in ch_ok), *ch_fails]) or MISSING
        body.append([v, f"{same_dims}/9", f"{max_rgb} mức/kênh", ch_summary])
        cell_styles[(r_idx, 1)] = STYLE_BEST if same_dims == 9 else STYLE_WARN
        cell_styles[(r_idx, 2)] = STYLE_BEST if max_rgb <= 1 else STYLE_WARN
    return render_html_table(headers, body, align=align, cell_styles=cell_styles)


# ---------------------------------------------------------------- publication-grade minimalist charts

STAGE_PALETTE = {
    "H2D": ("#e2e8f0", None),
    "S1": ("#cbd5e1", None),
    "S2": ("#94a3b8", None),
    "S3": ("#e2e8f0", "///"),
    "S4": ("#64748b", None),
    "S5": ("#1e3a8a", None),
    "S6": ("#475569", None),
    "D2H": ("#0f172a", None),
}
SIZE_STYLE = {
    "small": {"color": "#94a3b8", "ls": ":", "marker": "s", "lw": 1.8},
    "medium": {"color": "#475569", "ls": "--", "marker": "^", "lw": 2.0},
    "large": {"color": "#1e3a8a", "ls": "-", "marker": "o", "lw": 2.4},
}
SIZE_DISPLAY = {"small": "Small (720p)", "medium": "Medium (1080p)", "large": "Large (4K)"}


def _style_axis(ax, grid_axis="y"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#cbd5e1")
    ax.spines["bottom"].set_color("#cbd5e1")
    ax.tick_params(colors="#334155", labelsize=9)
    if grid_axis:
        ax.grid(axis=grid_axis, linestyle=":", linewidth=0.65, color="#cbd5e1", alpha=0.8)
        ax.set_axisbelow(True)


def plot_speedup_evolution(data, out_dir):
    """Minimalist two-panel chart: (left) Geomean speedup trajectory V1->V5 across resolutions,
    (right) horizontal dumbbell V1 -> V5 across the 9 standard configurations."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    gpu_versions = [v for v in data.versions if v != "V0"]
    v0_avg = data.averages("V0")
    avgs = {v: data.averages(v) for v in gpu_versions}
    best_v = gpu_versions[-1]

    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(14.4, 4.8), gridspec_kw={"width_ratios": [1.28, 1.05]})
    fig.patch.set_facecolor("white")

    # Left panel: Clean monochrome + 1 ink-blue accent lines across V1 -> V5
    x = np.arange(len(gpu_versions))
    series = {}
    for size in SIZES:
        gms = [
            geomean([v0_avg[(s, size)]["Total_ms"] / avgs[v][(s, size)]["Total_ms"] for s in BENCHMARK_SITES])
            for v in gpu_versions
        ]
        series[size] = gms
        st = SIZE_STYLE[size]
        ax_l.plot(
            x, gms, color=st["color"], linestyle=st["ls"], marker=st["marker"],
            markersize=6.2, linewidth=st["lw"], markeredgecolor="white", markeredgewidth=0.9,
            label=SIZE_DISPLAY[size],
        )

    max_y = max(max(gms) for gms in series.values()) * 1.18
    ax_l.set_ylim(-max_y * 0.06, max_y)
    min_gap = max_y * 0.085
    for xi in range(len(gpu_versions)):
        pts = sorted([(series[sz][xi], sz) for sz in SIZES], key=lambda t: t[0])
        # Compute clean non-overlapping vertical label positions
        targets = []
        for idx_p, (val, sz) in enumerate(pts):
            if idx_p == 0:
                y_lbl = val - max_y * 0.055 if xi > 0 else max(val - max_y * 0.025, -max_y * 0.02)
            elif idx_p == len(pts) - 1:
                y_lbl = val + max_y * 0.055
            else:
                y_lbl = val
            targets.append([y_lbl, val, sz])
        # Enforce strict minimum vertical gap bottom-up
        for k in range(1, len(targets)):
            if targets[k][0] < targets[k - 1][0] + min_gap:
                targets[k][0] = targets[k - 1][0] + min_gap
        for y_lbl, val, sz in targets:
            dx = 14 if (xi == 0 and sz != pts[-1][1]) else 0
            ha = "left" if dx > 0 else "center"
            txt_color = "#1e3a8a" if sz == "large" else ("#334155" if sz == "medium" else "#64748b")
            ax_l.annotate(
                f"{val:.1f}×", (xi, y_lbl), textcoords="offset points", xytext=(dx, 0),
                ha=ha, va="center", fontsize=8.3, fontweight="bold" if sz == "large" else "normal",
                color=txt_color,
                bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.85),
            )

    ax_l.set_xticks(x)
    ax_l.set_xticklabels(gpu_versions, fontweight="bold")
    ax_l.set_xlim(-0.28, len(gpu_versions) - 0.68)
    ax_l.set_ylabel("Geomean speedup so với V0 (×)", fontsize=9.5, color="#1e293b")
    ax_l.set_title("Quỹ đạo Geomean speedup V1 → V5 theo độ phân giải", fontsize=10.2, fontweight="bold", color="#0f172a", pad=10)
    ax_l.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#e2e8f0", fontsize=8.5)
    _style_axis(ax_l, "y")

    # Right panel: Minimalist horizontal Dumbbell V1 -> V5
    ordered = [(sz, s) for sz in ("large", "medium", "small") for s in BENCHMARK_SITES]
    y_pos = np.arange(len(ordered))
    v1_vals = [v0_avg[(s, sz)]["Total_ms"] / avgs["V1"][(s, sz)]["Total_ms"] for sz, s in ordered]
    vn_vals = [v0_avg[(s, sz)]["Total_ms"] / avgs[best_v][(s, sz)]["Total_ms"] for sz, s in ordered]
    max_x = max(vn_vals) * 1.18

    for idx, ((sz, s), v1_val, vn_val) in enumerate(zip(ordered, v1_vals, vn_vals)):
        ax_r.plot([v1_val, vn_val], [idx, idx], color="#cbd5e1", linewidth=2.0, zorder=2)
        ax_r.scatter([v1_val], [idx], color="white", edgecolor="#64748b", s=46, linewidth=1.5, zorder=3,
                     label="V1" if idx == 0 else None)
        dot_clr = "#1e3a8a" if sz == "large" else ("#475569" if sz == "medium" else "#94a3b8")
        ax_r.scatter([vn_val], [idx], color=dot_clr, edgecolor="white", s=60, linewidth=0.9, zorder=4,
                     label=best_v if idx == 0 else None)
        ax_r.text(vn_val + max_x * 0.018, idx, f"{vn_val:.1f}×", va="center", ha="left",
                  fontsize=8.4, fontweight="bold" if sz == "large" else "normal",
                  color="#1e3a8a" if sz == "large" else "#334155")

    for sep in (2.5, 5.5):
        ax_r.axhline(sep, color="#e2e8f0", linestyle="-", linewidth=1.0)
    ax_r.set_yticks(y_pos)
    ax_r.set_yticklabels([f"{s} · {sz}" for sz, s in ordered], fontsize=8.8)
    ax_r.invert_yaxis()
    ax_r.set_xlim(0, max_x)
    ax_r.set_xlabel("Speedup so với V0 (×)", fontsize=9.5, color="#1e293b")
    ax_r.set_title(f"Bước nhảy speedup từ V1 lên {best_v} trên 9 cấu hình chuẩn", fontsize=10.2, fontweight="bold", color="#0f172a", pad=10)
    ax_r.legend(loc="lower right", frameon=True, facecolor="white", edgecolor="#e2e8f0", fontsize=8.5)
    _style_axis(ax_r, "x")

    fig.tight_layout(w_pad=2.4)
    path = out_dir / "speedup_evolution.png"
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def plot_stage_speedup_heatmap(data, out_dir):
    """Three-panel monochrome log-scale heatmap of per-stage Geomean speedup (V1-V5 x S1-S6)."""
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib.colors import LogNorm
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    gpu_versions = [v for v in data.versions if v != "V0"]
    v0_avg = data.averages("V0")

    matrices = []
    all_vals = []
    for size in SIZES:
        mat = np.zeros((len(gpu_versions), len(STAGES)), dtype=float)
        for r_i, v in enumerate(gpu_versions):
            v_avg = data.averages(v)
            for c_i, col in enumerate(BASE_STAGE_COLUMNS):
                ratios = [v0_avg[(s, size)][col] / v_avg[(s, size)][col]
                          for s in BENCHMARK_SITES if v_avg[(s, size)][col] > 0]
                val = geomean(ratios) or 0.05
                mat[r_i, c_i] = val
                all_vals.append(val)
        matrices.append(mat)

    vmin = max(0.05, min(all_vals))
    vmax = max(all_vals)
    norm = LogNorm(vmin=vmin, vmax=vmax)
    cmap = plt.get_cmap("Blues")

    fig, axes = plt.subplots(1, 3, figsize=(14.4, 4.2), sharey=True)
    fig.patch.set_facecolor("white")
    im = None
    for ax, size, mat in zip(axes, SIZES, matrices):
        im = ax.imshow(mat, cmap=cmap, norm=norm, aspect="auto")
        ax.set_xticks(np.arange(len(STAGES)))
        ax.set_xticklabels(STAGES, fontsize=9, fontweight="bold", color="#1e293b")
        ax.set_yticks(np.arange(len(gpu_versions)))
        ax.set_yticklabels(gpu_versions, fontsize=9, fontweight="bold", color="#1e293b")
        ax.set_title(SIZE_DISPLAY[size], fontsize=10, fontweight="bold", color="#0f172a", pad=8)
        ax.set_xticks(np.arange(-0.5, len(STAGES), 1), minor=True)
        ax.set_yticks(np.arange(-0.5, len(gpu_versions), 1), minor=True)
        ax.set_xlim(-0.5, len(STAGES) - 0.5)
        ax.set_ylim(len(gpu_versions) - 0.5, -0.5)
        ax.grid(which="minor", color="white", linestyle="-", linewidth=2.0)
        ax.tick_params(which="minor", bottom=False, left=False)
        for spine in ax.spines.values():
            spine.set_visible(False)

        for r_i in range(len(gpu_versions)):
            for c_i in range(len(STAGES)):
                val = mat[r_i, c_i]
                rgba = cmap(norm(val))
                luminance = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]
                txt_color = "white" if luminance < 0.50 else "#0f172a"
                label = f"{val:.0f}×" if val >= 100 else (f"{val:.1f}×" if val >= 10 else f"{val:.2f}×")
                ax.text(c_i, r_i, label, ha="center", va="center", fontsize=8.0, fontweight="bold", color=txt_color)

    fig.subplots_adjust(right=0.91, wspace=0.12)
    cbar_ax = fig.add_axes([0.925, 0.16, 0.014, 0.68])
    cbar = fig.colorbar(im, cax=cbar_ax)
    cbar.set_label("Speedup vs V0 (thang log)", fontsize=9, color="#334155")
    cbar.ax.tick_params(labelsize=8.5, colors="#334155")
    fig.suptitle("Bản đồ nhiệt speedup từng stage S1–S6 qua V1–V5 (Geomean 3 cảnh chuẩn)", fontsize=10.8, fontweight="bold", color="#0f172a", y=1.02)

    path = out_dir / "stage_speedup_heatmap.png"
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def plot_bottleneck_and_v5_breakdown(data, version, out_dir):
    """Minimalist two-panel horizontal stacked chart: (left) 100% bottleneck shift V0->V5 at large,
    (right) per-stage + H2D/D2H ms breakdown of `version` across all 9 standard configs."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    comp_cols = ["H2D_ms", *BASE_STAGE_COLUMNS, "D2H_ms"]
    comp_labels = ["H2D", *STAGES, "D2H"]
    comp_styles = [STAGE_PALETTE[k] for k in comp_labels]

    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(14.4, 5.0), gridspec_kw={"width_ratios": [1.05, 1.2]})
    fig.patch.set_facecolor("white")

    # Left panel: 100% horizontal stacked bar of bottleneck shift at large (mean over 3 sites)
    versions = data.versions
    y_v = np.arange(len(versions))
    left_acc = np.zeros(len(versions))
    for col, lbl, (clr, hatch) in zip(comp_cols, comp_labels, comp_styles):
        shares = []
        for v in versions:
            v_avg = data.averages(v)
            vals_all = []
            for s in BENCHMARK_SITES:
                row = v_avg[(s, "large")]
                denom = sum((row[c] or 0.0) for c in comp_cols)
                vals_all.append(100.0 * (row[col] or 0.0) / denom if denom > 0 else 0.0)
            shares.append(sum(vals_all) / len(vals_all))
        shares = np.array(shares)
        ax_l.barh(
            y_v, shares, left=left_acc, height=0.58, color=clr, hatch=hatch,
            edgecolor="white", linewidth=0.8, label=lbl,
        )
        for idx, sh in enumerate(shares):
            if sh >= 9.5:
                dark = lbl in ("S4", "S5", "S6", "D2H")
                ax_l.text(
                    left_acc[idx] + sh / 2.0, idx, f"{lbl}\n{sh:.0f}%",
                    ha="center", va="center", fontsize=7.6, fontweight="bold",
                    color="white" if dark else "#0f172a",
                )
        left_acc += shares

    ax_l.set_yticks(y_v)
    ax_l.set_yticklabels(versions, fontweight="bold", fontsize=9.2)
    ax_l.invert_yaxis()
    ax_l.set_xlim(0, 100)
    ax_l.set_xlabel("Tỷ trọng thành phần trên ảnh Large (%)", fontsize=9.2, color="#1e293b")
    ax_l.set_title("Dịch chuyển điểm nghẽn từ V0 → V5 (trung bình 3 cảnh Large)", fontsize=10.0, fontweight="bold", color="#0f172a", pad=10)
    _style_axis(ax_l, "x")

    # Right panel: Horizontal stacked ms breakdown of `version` across 9 standard configs
    avgs = data.averages(version)
    ordered = [(sz, s) for sz in ("large", "medium", "small") for s in BENCHMARK_SITES]
    y_c = np.arange(len(ordered))
    left_ms = np.zeros(len(ordered))
    for col, lbl, (clr, hatch) in zip(comp_cols, comp_labels, comp_styles):
        vals = np.array([(avgs[(s, sz)][col] or 0.0) for sz, s in ordered], dtype=float)
        ax_r.barh(y_c, vals, left=left_ms, height=0.58, color=clr, hatch=hatch, edgecolor="white", linewidth=0.7)
        left_ms += vals

    totals = np.array([avgs[(s, sz)]["Total_ms"] for sz, s in ordered], dtype=float)
    ax_r.scatter(totals, y_c, color="white", edgecolor="#0f172a", marker="D", s=38, linewidth=1.4, zorder=5, label="Total_ms thực đo")
    max_x = max(float(np.max(left_ms)), float(np.max(totals))) * 1.18
    for idx, (end_bar, tot) in enumerate(zip(left_ms, totals)):
        ax_r.text(max(end_bar, tot) + max_x * 0.016, idx, f"{tot:.1f} ms", va="center", ha="left",
                  fontsize=8.2, fontweight="bold", color="#0f172a")

    for sep in (2.5, 5.5):
        ax_r.axhline(sep, color="#e2e8f0", linestyle="-", linewidth=1.0)
    ax_r.set_yticks(y_c)
    ax_r.set_yticklabels([f"{s} · {sz}" for sz, s in ordered], fontsize=8.8)
    ax_r.invert_yaxis()
    ax_r.set_xlim(0, max_x)
    ax_r.set_xlabel("Thời gian thành phần (ms)", fontsize=9.2, color="#1e293b")
    ax_r.set_title(f"Phân rã thời gian từng stage + H2D/D2H của {version}", fontsize=10.0, fontweight="bold", color="#0f172a", pad=10)
    _style_axis(ax_r, "x")

    h_l, l_l = ax_l.get_legend_handles_labels()
    h_r, l_r = ax_r.get_legend_handles_labels()
    fig.legend(h_l + h_r, l_l + l_r, loc="upper center", bbox_to_anchor=(0.5, 1.03), ncol=9, frameon=False, fontsize=8.5)
    if version == "V5":
        fig.text(
            0.5, -0.02,
            "Lưu ý: Ở V5, H2D và S1–S3 cộng tổng thời lượng của hai CUDA stream chạy chồng lấn nên tổng thanh có thể vượt mốc Total_ms thực đo (◇).",
            ha="center", fontsize=8.3, color="#475569", style="italic",
        )
    fig.tight_layout(rect=(0, 0.02, 1, 0.94), w_pad=2.2)
    path = out_dir / f"bottleneck_and_breakdown_{version.lower()}.png"
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def plot_v5_ablation(rows, out_dir):
    """Minimalist two-panel chart for live V5 Sequential vs Dual: (left) Pre-S4 latency dumbbell,
    (right) Pre-S4 vs End-to-End speedup bars illustrating Amdahl's bound."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ordered = sorted(rows, key=lambda r: (("large", "medium", "small").index(r["size"]), BENCHMARK_SITES.index(r["site"])))
    y = np.arange(len(ordered))
    labels = [f"{r['site']} · {r['size']}" for r in ordered]

    fig, (ax_l, ax_r) = plt.subplots(1, 2, figsize=(13.8, 4.5), sharey=True, gridspec_kw={"width_ratios": [1.1, 1.0]})
    fig.patch.set_facecolor("white")

    seq_p = [r["pres4_sequential_avg"] for r in ordered]
    dual_p = [r["pres4_dual_avg"] for r in ordered]
    max_p = max(seq_p) * 1.26
    for idx, (sp, dp, r) in enumerate(zip(seq_p, dual_p, ordered)):
        ax_l.plot([dp, sp], [idx, idx], color="#94a3b8", linewidth=2.0, zorder=2)
        ax_l.scatter([sp], [idx], color="white", edgecolor="#64748b", s=50, linewidth=1.5, zorder=3,
                     label="V5 Sequential" if idx == 0 else None)
        ax_l.scatter([dp], [idx], color="#1e3a8a", edgecolor="white", s=62, linewidth=0.9, zorder=4,
                     label="V5 Dual (2 stream)" if idx == 0 else None)
        ax_l.text(sp + max_p * 0.02, idx, f"−{(1 - dp / sp) * 100:.0f}% ({r['pres4_speedup']:.2f}×)",
                  va="center", ha="left", fontsize=8.2, fontweight="bold", color="#334155")

    for sep in (2.5, 5.5):
        ax_l.axhline(sep, color="#e2e8f0", linestyle="-", linewidth=1.0)
        ax_r.axhline(sep, color="#e2e8f0", linestyle="-", linewidth=1.0)
    ax_l.set_yticks(y)
    ax_l.set_yticklabels(labels, fontsize=8.8)
    ax_l.invert_yaxis()
    ax_l.set_xlim(0, max_p)
    ax_l.set_xlabel("Thời gian đoạn Pre-S4 (ms, nhỏ hơn là tốt hơn)", fontsize=9.2, color="#1e293b")
    ax_l.set_title("Hiệu quả hai CUDA stream trên đoạn Pre-S4", fontsize=10.0, fontweight="bold", color="#0f172a", pad=10)
    _style_axis(ax_l, "x")

    pre_sp = [r["pres4_speedup"] for r in ordered]
    e2e_sp = [r["dual_vs_seq"] for r in ordered]
    h = 0.34
    ax_r.axvline(1.0, color="#475569", linestyle="--", linewidth=1.1, zorder=1)
    ax_r.barh(y - h / 2, pre_sp, height=h, color="#94a3b8", edgecolor="white", linewidth=0.6, label="Speedup Pre-S4")
    for idx, es in enumerate(e2e_sp):
        ax_r.barh(
            y[idx] + h / 2, es, height=h,
            color="#1e3a8a" if es >= 1.0 else "#cbd5e1",
            hatch=None if es >= 1.0 else "///",
            edgecolor="white" if es >= 1.0 else "#475569",
            linewidth=0.6,
            label="Speedup toàn pipeline (Dual/Seq)" if idx == 0 else None,
        )
    max_s = max(max(pre_sp), max(e2e_sp)) * 1.16
    for idx, (ps, es) in enumerate(zip(pre_sp, e2e_sp)):
        ax_r.text(ps + 0.015, idx - h / 2, f"{ps:.2f}×", va="center", ha="left", fontsize=7.8, color="#475569", fontweight="bold")
        ax_r.text(es + 0.015, idx + h / 2, f"{es:.2f}×", va="center", ha="left", fontsize=7.8,
                  fontweight="bold", color="#1e3a8a" if es >= 1.0 else "#475569")

    ax_r.set_xlim(0.75, max_s)
    ax_r.set_xlabel("Tỉ số tăng tốc (Dual / Sequential)", fontsize=9.2, color="#1e293b")
    ax_r.set_title("Đối chiếu tăng tốc Pre-S4 với toàn pipeline (định luật Amdahl)", fontsize=10.0, fontweight="bold", color="#0f172a", pad=10)
    _style_axis(ax_r, "x")

    h_l, l_l = ax_l.get_legend_handles_labels()
    h_r, l_r = ax_r.get_legend_handles_labels()
    fig.legend(h_l + h_r, l_l + l_r, loc="upper center", bbox_to_anchor=(0.5, 1.04), ncol=4, frameon=False, fontsize=8.6)
    fig.tight_layout(rect=(0, 0, 1, 0.94), w_pad=2.0)
    path = out_dir / "v5_ablation.png"
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def plot_speedup_trajectory(data, out_dir):
    """Single-panel minimalist line chart: Geomean speedup V1->V5 across Small, Medium, Large."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    gpu_versions = [v for v in data.versions if v != "V0"]
    v0_avg = data.averages("V0")
    avgs = {v: data.averages(v) for v in gpu_versions}

    fig, ax = plt.subplots(figsize=(8.8, 4.5))
    fig.patch.set_facecolor("white")

    x = np.arange(len(gpu_versions))
    series = {}
    for size in SIZES:
        gms = [
            geomean([v0_avg[(s, size)]["Total_ms"] / avgs[v][(s, size)]["Total_ms"] for s in BENCHMARK_SITES])
            for v in gpu_versions
        ]
        series[size] = gms
        st = SIZE_STYLE[size]
        ax.plot(
            x, gms, color=st["color"], linestyle=st["ls"], marker=st["marker"],
            markersize=6.8, linewidth=st["lw"], markeredgecolor="white", markeredgewidth=1.0,
            label=SIZE_DISPLAY[size],
        )

    max_y = max(max(gms) for gms in series.values()) * 1.18
    ax.set_ylim(-max_y * 0.05, max_y)
    min_gap = max_y * 0.10
    for xi in range(len(gpu_versions)):
        pts = sorted([(series[sz][xi], sz) for sz in SIZES], key=lambda t: t[0])
        targets = []
        for idx_p, (val, sz) in enumerate(pts):
            if idx_p == 0:
                y_lbl = val - max_y * 0.06 if xi > 0 else max(val - max_y * 0.02, -max_y * 0.015)
            elif idx_p == len(pts) - 1:
                y_lbl = val + max_y * 0.06
            else:
                y_lbl = val - max_y * 0.055 if (pts[2][0] - val) < min_gap else val + max_y * 0.045
            targets.append([y_lbl, val, sz])
        for k in range(1, len(targets)):
            if targets[k][0] < targets[k - 1][0] + min_gap:
                targets[k][0] = targets[k - 1][0] + min_gap
        for y_lbl, val, sz in targets:
            dx = 14 if (xi == 0 and sz != pts[-1][1]) else 0
            ha = "left" if dx > 0 else "center"
            txt_color = "#1e3a8a" if sz == "large" else ("#334155" if sz == "medium" else "#64748b")
            ax.annotate(
                f"{val:.1f}×", (xi, y_lbl), textcoords="offset points", xytext=(dx, 0),
                ha=ha, va="center", fontsize=8.8, fontweight="bold" if sz == "large" else "normal",
                color=txt_color,
                bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="none", alpha=0.88),
            )

    ax.set_xticks(x)
    ax.set_xticklabels(gpu_versions, fontweight="bold", fontsize=9.5)
    ax.set_xlim(-0.25, len(gpu_versions) - 0.72)
    ax.set_ylabel("Geomean speedup so với V0 (×)", fontsize=9.8, color="#1e293b")
    ax.set_title("Quỹ đạo tăng tốc Geomean từ V1 đến V5 theo độ phân giải", fontsize=10.8, fontweight="bold", color="#0f172a", pad=12)
    ax.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#e2e8f0", fontsize=8.8)
    _style_axis(ax, "y")

    fig.tight_layout()
    path = out_dir / "speedup_trajectory.png"
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def plot_bottleneck_shift(data, out_dir):
    """Single-panel minimalist 100% horizontal stacked bar showing bottleneck shift V0->V5 at Large."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    comp_cols = ["H2D_ms", *BASE_STAGE_COLUMNS, "D2H_ms"]
    comp_labels = ["H2D", *STAGES, "D2H"]
    comp_styles = [STAGE_PALETTE[k] for k in comp_labels]

    versions = data.versions
    y_v = np.arange(len(versions))
    left_acc = np.zeros(len(versions))

    fig, ax = plt.subplots(figsize=(9.2, 4.3))
    fig.patch.set_facecolor("white")

    for col, lbl, (clr, hatch) in zip(comp_cols, comp_labels, comp_styles):
        shares = []
        for v in versions:
            v_avg = data.averages(v)
            vals_all = []
            for s in BENCHMARK_SITES:
                row = v_avg[(s, "large")]
                denom = sum((row[c] or 0.0) for c in comp_cols)
                vals_all.append(100.0 * (row[col] or 0.0) / denom if denom > 0 else 0.0)
            shares.append(sum(vals_all) / len(vals_all))
        shares = np.array(shares)
        ax.barh(
            y_v, shares, left=left_acc, height=0.58, color=clr, hatch=hatch,
            edgecolor="white", linewidth=0.9, label=lbl,
        )
        for idx, sh in enumerate(shares):
            if sh >= 8.0:
                dark = lbl in ("S4", "S5", "S6", "D2H")
                ax.text(
                    left_acc[idx] + sh / 2.0, idx, f"{lbl}\n{sh:.0f}%",
                    ha="center", va="center", fontsize=8.2, fontweight="bold",
                    color="white" if dark else "#0f172a",
                )
        left_acc += shares

    ax.set_yticks(y_v)
    ax.set_yticklabels(versions, fontweight="bold", fontsize=9.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Tỷ trọng thành phần thời gian trên ảnh Large 4K (%)", fontsize=9.6, color="#1e293b")
    ax.set_title("Dịch chuyển điểm nghẽn từ V0 đến V5 (trung bình 3 cảnh Large)", fontsize=10.8, fontweight="bold", color="#0f172a", pad=26)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.11), ncol=8, frameon=False, fontsize=8.6, handlelength=1.4)
    _style_axis(ax, "x")

    fig.tight_layout()
    path = out_dir / "bottleneck_shift.png"
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def plot_best_stage_breakdown(data, version, out_dir):
    """Single-panel sorted horizontal bar chart of mean per-stage + H2D/D2H latency (ms) for `version`
    at Large (4K) and Medium (1080p), avoiding overlapping-bar confusion."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    avgs = data.averages(version)
    components = [
        ("S5", "S5_ms", "S5 · Homography"),
        ("S6", "S6_ms", "S6 · Warp & Blend"),
        ("H2D", "H2D_ms", "H2D · Truyền ảnh"),
        ("S2", "S2_ms", "S2 · Keypoint FAST"),
        ("D2H", "D2H_ms", "D2H · Xuất panorama"),
        ("S1", "S1_ms", "S1 · Tiền xử lý"),
        ("S3", "S3_ms", "S3 · BRIEF descriptor"),
        ("S4", "S4_ms", "S4 · Ghép cặp"),
    ]
    rows = []
    for key, col, label in components:
        large_ms = sum((avgs[(s, "large")][col] or 0.0) for s in BENCHMARK_SITES) / len(BENCHMARK_SITES)
        med_ms = sum((avgs[(s, "medium")][col] or 0.0) for s in BENCHMARK_SITES) / len(BENCHMARK_SITES)
        rows.append((key, label, large_ms, med_ms))
    rows.sort(key=lambda item: item[2], reverse=True)

    y = np.arange(len(rows))
    h = 0.36
    large_vals = [r[2] for r in rows]
    med_vals = [r[3] for r in rows]
    max_x = max(max(large_vals), max(med_vals)) * 1.20

    fig, ax = plt.subplots(figsize=(9.0, 4.6))
    fig.patch.set_facecolor("white")

    ax.barh(y - h / 2, large_vals, height=h, color="#1e3a8a", edgecolor="white", linewidth=0.6, label="Large (4K)")
    ax.barh(y + h / 2, med_vals, height=h, color="#94a3b8", edgecolor="white", linewidth=0.6, label="Medium (1080p)")

    for idx, (lv, mv) in enumerate(zip(large_vals, med_vals)):
        ax.text(lv + max_x * 0.014, idx - h / 2, f"{lv:.2f} ms", va="center", ha="left",
                fontsize=8.3, fontweight="bold", color="#1e3a8a")
        ax.text(mv + max_x * 0.014, idx + h / 2, f"{mv:.2f} ms", va="center", ha="left",
                fontsize=8.1, color="#475569")

    ax.set_yticks(y)
    ax.set_yticklabels([r[1] for r in rows], fontsize=9.0, color="#0f172a")
    ax.invert_yaxis()
    ax.set_xlim(0, max_x)
    ax.set_xlabel("Thời gian trung bình trên 3 cảnh chuẩn (ms)", fontsize=9.6, color="#1e293b")
    ax.set_title(f"Phân rã thời gian từng thành phần của phiên bản nhanh nhất ({version})", fontsize=10.8, fontweight="bold", color="#0f172a", pad=12)
    ax.legend(loc="lower right", frameon=True, facecolor="white", edgecolor="#e2e8f0", fontsize=8.8)
    _style_axis(ax, "x")

    tot_large = sum(avgs[(s, "large")]["Total_ms"] for s in BENCHMARK_SITES) / len(BENCHMARK_SITES)
    tot_med = sum(avgs[(s, "medium")]["Total_ms"] for s in BENCHMARK_SITES) / len(BENCHMARK_SITES)
    note = f"Tổng thời gian thực đo trung bình: Large {tot_large:.1f} ms · Medium {tot_med:.1f} ms"
    if version == "V5":
        note += " (H2D và S1–S3 chạy chồng lấn trên hai CUDA stream)."
    fig.text(0.5, -0.02, note, ha="center", fontsize=8.4, color="#475569", style="italic")

    fig.tight_layout(rect=(0, 0.02, 1, 1))
    path = out_dir / f"best_stage_breakdown_{version.lower()}.png"
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path
