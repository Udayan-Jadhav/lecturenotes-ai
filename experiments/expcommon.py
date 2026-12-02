"""Small helpers shared by the experiment scripts (standard library only)."""
import http.client
import json
import time
import uuid
from pathlib import Path


def post_file(host, port, path, timeout=1800):
    """Upload one audio file to /transcribe. Returns (response json, wall-clock seconds)."""
    path = Path(path)
    boundary = "----exp" + uuid.uuid4().hex
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="{path.name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
    body = head + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()

    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    start = time.perf_counter()  # the clock covers upload + transcription + reply
    conn.request("POST", "/transcribe", body=body,
                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    resp = conn.getresponse()
    raw = resp.read()
    wall = time.perf_counter() - start
    conn.close()
    if resp.status != 200:
        raise RuntimeError(f"HTTP {resp.status}: {raw[:200]!r}")
    return json.loads(raw), wall


def health_status(host, port, timeout=1.0):
    """HTTP status of GET /health, or None if nothing answers yet."""
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        conn.request("GET", "/health")
        status = conn.getresponse().status
        conn.close()
        return status
    except OSError:
        return None
