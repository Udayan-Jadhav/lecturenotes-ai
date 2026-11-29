import os
import tempfile
import threading
import time

from fastapi import FastAPI, File, HTTPException, UploadFile
from faster_whisper import WhisperModel

MODEL_NAME = os.getenv("WHISPER_MODEL", "base")
LANGUAGE = os.getenv("WHISPER_LANGUAGE", "en") or None  # "en" avoids wrong language detection

# Load the model once when the container starts, not on every request.
model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8")

# Only one transcription at a time per container,
# so in the scaling experiment "3 containers" really means "3 jobs at once".
lock = threading.Lock()

app = FastAPI()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/transcribe")
def transcribe(file: UploadFile = File(...)):
    # Save the upload to a temporary file so Whisper can read it.
    suffix = os.path.splitext(file.filename or "")[1] or ".mp3"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(file.file.read())
        path = tmp.name

    start = time.time()
    try:
        with lock:
            segments, info = model.transcribe(path, language=LANGUAGE)
            segment_list = [
                {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
                for s in segments  # transcription actually runs while looping
            ]
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not transcribe: {e}")
    finally:
        os.remove(path)

    return {
        "text": " ".join(s["text"] for s in segment_list),
        "segments": segment_list,
        "audio_seconds": round(info.duration, 1),
        "processing_seconds": round(time.time() - start, 1),
        "model": MODEL_NAME,
    }
