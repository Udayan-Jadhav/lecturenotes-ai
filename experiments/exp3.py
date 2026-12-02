"""Experiment 3: do more transcriber containers finish a batch faster?

Run from the repo folder on the VM (where .env exists), with the clips in samples/:
    python3 experiments/exp3.py run samples/clip1.mp3 samples/clip2.mp3 samples/clip3.mp3
    python3 experiments/exp3.py summary

For N = 1, 2, 3 it starts N transcribers (docker compose project "exp3"), waits until all
are ready, then runs bench.py inside the Compose network: one untimed warm-up batch, then
the timed batches. It watches docker stats during each batch and counts the requests each
container served. Raw results go to experiments/exp3_results.jsonl.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = "exp3"


def sh(*cmd, check=True):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=check)


def compose(*args, check=True):
    return sh("docker", "compose", "-p", PROJECT, *args, check=check)


def container_ids():
    return compose("ps", "-q", "transcriber").stdout.split()


def logs(cid):
    out = sh("docker", "logs", cid, check=False)
    return out.stdout + out.stderr  # uvicorn writes its log to stderr


def wait_until_ready(ids, timeout=300):
    """Uvicorn prints 'Application startup complete' once the model is loaded."""
    start = time.time()
    while time.time() - start < timeout:
        if all("Application startup complete" in logs(c) for c in ids):
            return
        time.sleep(1)
    sys.exit("Timed out waiting for the transcribers to start.")


def count_requests(cid):
    return sum('"POST /transcribe' in line for line in logs(cid).splitlines())


class CpuWatcher(threading.Thread):
    """Samples the total CPU % of all transcriber containers (100 = one CPU core)."""

    def __init__(self, ids):
        super().__init__(daemon=True)
        self.ids, self.totals = ids, []
        self.stopping = threading.Event()

    def run(self):
        while not self.stopping.is_set():
            out = sh("docker", "stats", "--no-stream", "--format", "{{.CPUPerc}}",
                     *self.ids, check=False).stdout.split()
            if out:
                self.totals.append(sum(float(x.strip("%")) for x in out))


def run_bench(clips):
    """One batch, inside the Compose network. Returns bench.py's RESULT as a dict."""
    out = compose("run", "--rm", "--no-deps",
                  "-v", f"{ROOT / 'experiments'}:/exp:ro", "-v", f"{ROOT / 'samples'}:/samples:ro",
                  "web", "python", "/exp/bench.py", *[f"/samples/{c.name}" for c in clips])
    for line in out.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[7:])
    sys.exit(f"bench.py printed no RESULT line:\n{out.stdout}\n{out.stderr}")


def run_all(args):
    clips = [Path(c).resolve() for c in args.clips]
    for c in clips:
        if c.parent != (ROOT / "samples").resolve() or not c.is_file():
            sys.exit(f"Clips must exist inside samples/: {c}")
    names = sh("docker", "ps", "--format", "{{.Names}}").stdout.split()
    others = [n for n in names if "transcriber" in n and not n.startswith(PROJECT + "-")]
    if others:
        sys.exit(f"Other transcriber containers are running: {others}. Stop them first.")

    out_file = args.out_dir / "exp3_results.jsonl"
    try:
        for n in args.counts:
            compose("up", "-d", "--build", "--scale", f"transcriber={n}", "transcriber")
            ids = container_ids()
            if len(ids) != n:
                sys.exit(f"Expected {n} containers, found {len(ids)}.")
            wait_until_ready(ids)
            print(f"\n=== N = {n} transcriber container(s) ready ===")
            for i in range(args.warmup + args.runs):
                warmup = i < args.warmup
                before = [count_requests(c) for c in ids]
                watcher = CpuWatcher(ids)
                watcher.start()
                try:
                    result = run_bench(clips)
                finally:
                    watcher.stopping.set()
                    watcher.join(timeout=15)
                served = [count_requests(c) - b for c, b in zip(ids, before)]
                record = {"n": n, "run": None if warmup else i - args.warmup + 1, "warmup": warmup,
                          **result, "requests_per_container": served,
                          "cpu_total_avg_pct": round(sum(watcher.totals) / len(watcher.totals), 1) if watcher.totals else None,
                          "cpu_total_peak_pct": max(watcher.totals, default=None),
                          "cpu_samples": len(watcher.totals), "vm_cpus": os.cpu_count()}
                print(("WARM-UP " if warmup else f"RUN {record['run']}/{args.runs} ") + json.dumps(record))
                with open(out_file, "a") as f:
                    f.write(json.dumps(record) + "\n")
            compose("down")
    finally:
        compose("down", check=False)  # always clean up
    print(f"\nRaw results saved in {out_file}")


def summary(args):
    rows = [json.loads(line) for line in open(args.out_dir / "exp3_results.jsonl")]
    timed = [r for r in rows if not r["warmup"]]
    failed = [r for r in timed if not r["all_ok"]]
    print("Every timed run (raw):")
    print("| N | Run | Total (s) | All ok | Requests per container | Avg CPU total (%) | Peak CPU total (%) |")
    print("|---|---|---|---|---|---|---|")
    for r in timed:
        print(f"| {r['n']} | {r['run']} | {r['total_s']} | {r['all_ok']} | {r['requests_per_container']} | "
              f"{r['cpu_total_avg_pct']} | {r['cpu_total_peak_pct']} |")
    if failed:
        print(f"\nWARNING: {len(failed)} run(s) had failed requests and are left out of the averages.")
    good = [r for r in timed if r["all_ok"]]

    def avg(n, key):
        values = [r[key] for r in good if r["n"] == n and r[key] is not None]
        return sum(values) / len(values) if values else None

    base = avg(1, "total_s")
    cpus = timed[0]["vm_cpus"] if timed else "?"
    print("\n| Transcriber containers | Total time for batch (s) | Speedup vs 1 | Avg CPU use |")
    print("|---|---|---|---|")
    for n in sorted({r["n"] for r in good}):
        t, cpu = avg(n, "total_s"), avg(n, "cpu_total_avg_pct")
        speedup = "1.0×" if n == 1 else (f"{base / t:.2f}×" if base and t else "")
        print(f"| {n} | {t:.1f} | {speedup} | {'' if cpu is None else f'{cpu:.0f}%'} |")
    print(f"\nAvg CPU use = total over all transcriber containers during the batch; 100% = one core, "
          f"the VM has {cpus} CPUs. Averages use {len(good)} timed run(s); warm-up batches are excluded.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "experiments")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("clips", nargs="+")
    r.add_argument("--runs", type=int, default=3)
    r.add_argument("--warmup", type=int, default=1)
    r.add_argument("--counts", type=int, nargs="+", default=[1, 2, 3])
    sub.add_parser("summary")
    args = ap.parse_args()
    run_all(args) if args.cmd == "run" else summary(args)


if __name__ == "__main__":
    main()
