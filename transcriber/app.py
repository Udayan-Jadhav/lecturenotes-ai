import os
import shutil
import tempfile
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, UploadFile
from faster_whisper import WhisperModel

MODEL_SIZE = os.getenv("WHISPER_MODEL", "base")
model = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global model
    # int8 on CPU keeps memory and time reasonable on the VM
    model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
    yield


app = FastAPI(title="LectureNotes AI - transcriber", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL_SIZE, "loaded": model is not None}


@app.post("/transcribe")
def transcribe(file: UploadFile = File(...)):
    """Audio file in, {"text": ...} out."""
    suffix = os.path.splitext(file.filename or "")[1] or ".audio"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        path = tmp.name
    try:
        segments, info = model.transcribe(path)
        # segments is a generator: the real work happens while we loop over it
        text = " ".join(s.text.strip() for s in segments)
    finally:
        os.remove(path)
    return {"text": text, "language": info.language, "duration_seconds": info.duration}
