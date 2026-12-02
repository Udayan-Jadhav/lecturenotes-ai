"""Experiment 1: transcriber as plain Python vs in a Docker container.

Run it with the venv's python (needs the transcriber requirements + psutil):
    ~/exp1-venv/bin/python experiments/exp1.py plain  samples/clip1.mp3
    ~/exp1-venv/bin/python experiments/exp1.py docker samples/clip1.mp3

Each run starts a fresh transcriber, waits for /health, transcribes the clip, and stops it.
One warm-up start comes first (not counted) so the model is already downloaded and cached.
Raw results are printed and appended to experiments/exp1_<mode>.jsonl.
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

from expcommon import health_status, post_file

HOST, PORT = "127.0.0.1", 8001
ROOT = Path(__file__).resolve().parent.parent
NAME = "exp1-transcriber"  # container name, image name and cache volume all use this
MIB = 1024 * 1024


def port_is_open():
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, PORT)) == 0


def docker(*args, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


def check_nothing_else_running():
    """Only one transcriber at a time, so the runs don't compete for CPU or port 8001."""
    if port_is_open():
        sys.exit(f"Port {PORT} is already in use. Stop whatever is using it first.")
    try:
        names = docker("ps", "--format", "{{.Names}}").stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return  # no docker available: nothing to check
    others = [n for n in names if "transcriber" in n and n != NAME]
    if others:
        sys.exit(f"Other transcriber containers are running: {others}. Stop them first.")


# ---------- starting and stopping ----------

def start(mode, model):
    """Start one transcriber. Returns the process (plain) or None (docker)."""
    if mode == "plain":
        env = dict(os.environ, WHISPER_MODEL=model)
        log = open(ROOT / "experiments" / "exp1_server.log", "a")
        return subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", HOST,
             "--port", str(PORT), "--workers", "1"],  # same command as the Dockerfile
            cwd=ROOT / "transcriber", env=env, stdout=log, stderr=log)
    docker("run", "-d", "--rm", "--name", NAME, "-p", f"{HOST}:{PORT}:{PORT}",
           "-e", f"WHISPER_MODEL={model}", "-v", f"{NAME}:/root/.cache", NAME)
    return None


def stop(mode, proc):
    if mode == "plain" and proc:
        proc.terminate()
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            proc.kill()
    elif mode == "docker":
        docker("stop", "-t", "10", NAME, check=False)
    for _ in range(300):  # wait until port 8001 is free again
        if not port_is_open():
            return
        time.sleep(0.1)
    sys.exit("Port 8001 did not free up after stopping the transcriber.")


def wait_until_ready(proc, timeout=300):
    """Seconds until GET /health answers 200 (the model is loaded before that)."""
    start = time.perf_counter()
    while time.perf_counter() - start < timeout:
        if proc is not None and proc.poll() is not None:
            sys.exit("The transcriber exited early. See experiments/exp1_server.log.")
        if health_status(HOST, PORT) == 200:
            return time.perf_counter() - start
        time.sleep(0.05)
    sys.exit("Timed out waiting for /health.")


# ---------- memory and CPU sampling ----------

def to_mib(text):
    """'345.6MiB' or '1.2GiB' (from docker stats) -> MiB."""
    units = {"B": 1 / MIB, "KIB": 1 / 1024, "KB": 1000 / MIB, "MIB": 1, "MB": 1e6 / MIB,
             "GIB": 1024, "GB": 1e9 / MIB}
    number = text.rstrip("BbIiKkMmGg")
    return float(number) * units[text[len(number):].upper()]


def parse_docker_stats(line):
    """'345.6MiB / 15.6GiB|398.1%' -> (memory MiB, cpu %)."""
    mem, cpu = line.strip().split("|")
    return to_mib(mem.split("/")[0].strip()), float(cpu.strip().rstrip("%"))


class Sampler(threading.Thread):
    """Every ~0.5 s (docker: about once a second) records (seconds, memory MiB, CPU %).
    CPU % works like top: 100 = one full CPU core."""

    def __init__(self, mode, proc):
        super().__init__(daemon=True)
        self.mode, self.proc = mode, proc
        self.samples = []
        self.stopping = threading.Event()

    def run(self):
        start = time.perf_counter()
        ps = psutil.Process(self.proc.pid) if self.mode == "plain" else None
        if ps:
            ps.cpu_percent(None)  # first call only sets the baseline
        while not self.stopping.wait(0.5 if ps else 0):
            if ps:
                mem, cpu = ps.memory_info().rss / MIB, ps.cpu_percent(None)
            else:  # this call takes about a second by itself
                out = docker("stats", "--no-stream", "--format",
                             "{{.MemUsage}}|{{.CPUPerc}}", NAME, check=False).stdout
                if "|" not in out:
                    continue
                mem, cpu = parse_docker_stats(out)
            self.samples.append((round(time.perf_counter() - start, 1), round(mem, 1), cpu))


# ---------- one measured run ----------

def one_run(mode, clip, model):
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    proc = start(mode, model)
    try:
        startup = wait_until_ready(proc)
        sampler = Sampler(mode, proc)
        sampler.start()
        try:
            result, wall = post_file(HOST, PORT, clip)
        finally:
            sampler.stopping.set()
            sampler.join(timeout=10)
    finally:
        stop(mode, proc)
    cpus = [s[2] for s in sampler.samples]
    return {
        "mode": mode, "clip": clip.name, "clip_bytes": clip.stat().st_size, "model": result["model"],
        "startup_s": round(startup, 2), "processing_s": result["processing_seconds"],
        "wall_s": round(wall, 2), "audio_s": result["audio_seconds"],
        "peak_mem_mib": max((s[1] for s in sampler.samples), default=None),
        "avg_cpu_pct": round(sum(cpus) / len(cpus), 1) if cpus else None,
        "peak_cpu_pct": max(cpus, default=None), "n_samples": len(cpus),
        "samples": sampler.samples, "load_avg_at_start": psutil.getloadavg()[0],
        "started_at": started_at,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("mode", choices=["plain", "docker"])
    ap.add_argument("clip", type=Path)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--model", default="base")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "experiments")
    args = ap.parse_args()
    if not args.clip.is_file():
        sys.exit(f"Clip not found: {args.clip}")

    check_nothing_else_running()
    if args.mode == "docker":
        docker("rm", "-f", NAME, check=False)  # remove a leftover container of ours
        print("Building the image (not timed)...")
        docker("build", "-t", NAME, str(ROOT / "transcriber"))
    print(f"CPUs: {psutil.cpu_count()}  load average now: {psutil.getloadavg()[0]:.2f}")

    # Warm-up: downloads and caches the model. Not counted.
    proc = start(args.mode, args.model)
    try:
        print(f"warm-up start took {wait_until_ready(proc):.1f} s (not counted)")
    finally:
        stop(args.mode, proc)

    out_file = args.out_dir / f"exp1_{args.mode}.jsonl"
    for i in range(1, args.runs + 1):
        record = one_run(args.mode, args.clip, args.model)
        record["run"] = i
        shown = {k: v for k, v in record.items() if k != "samples"}
        print(f"RUN {i}/{args.runs}: {json.dumps(shown)}")
        print(f"   wall-clock {record['wall_s']} s vs server processing {record['processing_s']} s "
              f"(difference {record['wall_s'] - record['processing_s']:.1f} s = upload + overhead)")
        with open(out_file, "a") as f:
            f.write(json.dumps(record) + "\n")
    print(f"Raw results saved in {out_file}")


if __name__ == "__main__":
    main()
