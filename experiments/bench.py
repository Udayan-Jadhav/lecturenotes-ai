"""Scaling benchmark: sends all clips at the same time (one thread per clip).

Runs INSIDE the Compose network, started by exp3.py, for example:
    docker compose -p exp3 run --rm --no-deps -v ./experiments:/exp:ro -v ./samples:/samples:ro \
        web python /exp/bench.py /samples/clip1.mp3 /samples/clip2.mp3 /samples/clip3.mp3
Prints one line starting with RESULT, with the total time from first request to last response.
"""
import argparse
import json
import threading
import time
from pathlib import Path

from expcommon import post_file


def run_batch(host, port, clips):
    start_now = threading.Event()
    results = [None] * len(clips)

    def worker(i, clip):
        start_now.wait()  # all threads wait here, then send together
        try:
            data, wall = post_file(host, port, clip)
            results[i] = {"clip": Path(clip).name, "ok": True, "wall_s": round(wall, 2),
                          "processing_s": data["processing_seconds"], "audio_s": data["audio_seconds"]}
        except Exception as e:  # keep going so one failure doesn't hide the others
            results[i] = {"clip": Path(clip).name, "ok": False, "error": str(e)}

    threads = [threading.Thread(target=worker, args=(i, c)) for i, c in enumerate(clips)]
    for t in threads:
        t.start()
    first_request = time.perf_counter()
    start_now.set()
    for t in threads:
        t.join()
    total = time.perf_counter() - first_request  # first request sent -> last response received
    return {"total_s": round(total, 2), "all_ok": all(r["ok"] for r in results), "clips": results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--host", default="transcriber")
    ap.add_argument("--port", type=int, default=8001)
    args = ap.parse_args()
    print("RESULT " + json.dumps(run_batch(args.host, args.port, args.clips)), flush=True)


if __name__ == "__main__":
    main()
