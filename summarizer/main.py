import json
import os
import time

from fastapi import FastAPI, HTTPException
from google import genai
from google.genai import types
from pydantic import BaseModel

# Key and model come from .env (never hard-code the key)
MODEL = os.environ["GEMINI_MODEL"]
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

PROMPT = """You are summarizing a university lecture transcript.
Return JSON with exactly two fields:
- "summary": a short paragraph of 3 to 5 sentences
- "key_points": a list of 5 to 8 short key points

Transcript:
{text}
"""

app = FastAPI()


class SummarizeRequest(BaseModel):
    text: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/summarize")
def summarize(req: SummarizeRequest):
    # 400 if the transcript is empty
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Transcript text is empty")

    start = time.time()
    try:
        # Ask Gemini for JSON output
        response = client.models.generate_content(
            model=MODEL,
            contents=PROMPT.format(text=req.text),
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        data = json.loads(response.text)
    except Exception as e:
        # 502 if Gemini fails
        raise HTTPException(status_code=502, detail=f"Gemini call failed: {e}")

    return {
        "summary": data.get("summary", ""),
        "key_points": data.get("key_points", []),
        "processing_seconds": round(time.time() - start, 1),
        "model": MODEL,
    }
