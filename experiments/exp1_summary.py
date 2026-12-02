"""Reads the raw Experiment 1 results and prints every run plus the markdown table.

    python3 experiments/exp1_summary.py
Only numbers found in experiments/exp1_plain.jsonl and exp1_docker.jsonl are used.
A cell stays empty when its mode has no runs yet.
"""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(path):
    return [json.loads(line) for line in open(path)] if path.exists() else []


def mean(rows, key):
    values = [r[key] for r in rows if r[key] is not None]
    return sum(values) / len(values) if values else None


def diff(plain, docker, unit):
    if plain is None or docker is None:
        return ""
    delta = docker - plain
    pct = f" ({delta / plain * 100:+.1f}%)" if plain else ""
    return f"{delta:+.1f} {unit}{pct}"


def cell(value, digits=1):
    return "" if value is None else f"{value:.{digits}f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, default=HERE)
    args = ap.parse_args()
    runs = {m: load(args.dir / f"exp1_{m}.jsonl") for m in ("plain", "docker")}

    print("Every run (raw):")
    print("| Mode | Run | Startup (s) | Processing (s) | Wall-clock (s) | Peak memory (MiB) | Avg CPU (%) | Peak CPU (%) |")
    print("|---|---|---|---|---|---|---|---|")
    for mode, rows in runs.items():
        for r in rows:
            print(f"| {mode} | {r['run']} | {r['startup_s']} | {r['processing_s']} | {r['wall_s']} | "
                  f"{r['peak_mem_mib']} | {r['avg_cpu_pct']} | {r['peak_cpu_pct']} |")

    clips = {r["clip"] for rows in runs.values() for r in rows}
    if len(clips) > 1:
        print(f"\nWARNING: more than one clip in the results: {clips}")
    for mode, rows in runs.items():
        if 0 < len(rows) < 3:
            print(f"WARNING: only {len(rows)} {mode} run(s); the plan asks for 3.")

    p, d = runs["plain"], runs["docker"]
    clip = (sorted(clips)[0] if clips else "clip").rsplit(".", 1)[0]
    print(f"\nAverages of {len(p)} plain and {len(d)} docker run(s):\n")
    print("| Measure | Plain Python on VM | Docker container | Difference |")
    print("|---|---|---|---|")
    for label, key, unit, digits in [
        ("Startup until ready (s)", "startup_s", "s", 1),
        (f"Transcribe {clip} (s)", "processing_s", "s", 1),
        ("Memory while transcribing (MB)", "peak_mem_mib", "MB", 0),
        ("CPU while transcribing (%)", "avg_cpu_pct", "%", 0),
    ]:
        a, b = mean(p, key), mean(d, key)
        print(f"| {label} | {cell(a, digits)} | {cell(b, digits)} | {diff(a, b, unit)} |")
    print("\nMemory = peak over the run (MiB). CPU = average over the transcription; 100% = one CPU core.")
    print("Plain memory is the process's resident memory (psutil); Docker memory is what `docker stats` reports.")


if __name__ == "__main__":
    main()
