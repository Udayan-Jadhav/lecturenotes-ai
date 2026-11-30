"""LectureNotes AI web app: upload audio -> transcript -> summary and key points."""
import html
import os
import time
from pathlib import Path

import requests
import streamlit as st

TRANSCRIBER_URL = os.getenv("TRANSCRIBER_URL", "http://transcriber:8001")
SUMMARIZER_URL = os.getenv("SUMMARIZER_URL", "http://summarizer:8002")
MOCK = os.getenv("MOCK", "0") == "1"  # MOCK=1 returns fake results, for testing alone
CSS = (Path(__file__).parent / "style.css").read_text()

# Fixed page header (never put uploaded or service text into this HTML)
HEADER = """
<div class="hero">
  <h1>🎓 LectureNotes AI</h1>
  <p>Upload a lecture recording to get a transcript, a summary and key points.</p>
  <div class="steps"><span>1 · Upload</span><span>2 · Transcribe with Whisper</span><span>3 · Summarize with Gemini</span></div>
</div>
"""


def post(url, **kwargs):
    """POST to a service and return its JSON; raise an error that includes the reason."""
    r = requests.post(url, **kwargs)
    if not r.ok:
        try:
            detail = r.json()["detail"]  # FastAPI puts the reason here
        except (ValueError, KeyError, TypeError):
            detail = r.text
        raise requests.HTTPError(f"HTTP {r.status_code}: {detail}")
    return r.json()


def transcribe(audio_file):
    if MOCK:
        time.sleep(2)
        return {"text": "Today we talked about virtual machines and containers.",
                "segments": [], "audio_seconds": 60.0, "processing_seconds": 2.0, "model": "mock"}
    return post(f"{TRANSCRIBER_URL}/transcribe",
                files={"file": (audio_file.name, audio_file.getvalue())},
                timeout=1800)  # transcription can take minutes


def summarize(text):
    if MOCK:
        time.sleep(1)
        return {"summary": "The lecture compared virtual machines and containers.",
                "key_points": ["VMs have their own OS", "Containers share the host OS"],
                "processing_seconds": 1.0, "model": "mock"}
    return post(f"{SUMMARIZER_URL}/summarize", json={"text": text}, timeout=120)


def run_step(service, message, func, arg):
    """Run one step with a spinner; on failure, say which service broke and stop."""
    try:
        with st.spinner(message):
            return func(arg)
    except requests.ConnectionError:
        st.error(f"{service}: could not reach the service. Is its container running?")
    except requests.Timeout:
        st.error(f"{service}: took too long to answer.")
    except requests.RequestException as e:
        st.error(f"{service} failed. {e}")
    st.stop()


def is_up(url):
    """True if the service answers GET /health (None in mock mode: no status light)."""
    if MOCK:
        return None
    try:
        return requests.get(f"{url}/health", timeout=2).ok
    except requests.RequestException:
        return False


def node(icon, name, detail, up=None):
    """One box in the sidebar diagram; up=None means no status light."""
    light = "" if up is None else (
        f'<span class="light {"on" if up else "off"}">● {"online" if up else "offline"}</span>')
    return f'<div class="node"><b>{icon} {name}</b>{light}<small>{detail}</small></div>'


def sidebar():
    arrow = '<div class="arrow">↓</div>'
    st.html('<div class="side-title">How it works</div><div class="vm">'
            '<div class="vm-label">One Google Cloud VM · Docker Compose</div>'
            + node("🖥️", "Web app", "Streamlit · coordinates the steps") + arrow
            + node("🎙️", "Transcriber", "Whisper · audio to text", is_up(TRANSCRIBER_URL)) + arrow
            + node("🧠", "Summarizer", "FastAPI · calls Gemini", is_up(SUMMARIZER_URL))
            + '</div>' + arrow
            + node("✨", "Gemini API", "Google-managed (PaaS)"))


st.set_page_config(page_title="LectureNotes AI", page_icon="🎓")
st.html(f"<style>{CSS}</style>")
st.markdown(HEADER, unsafe_allow_html=True)
with st.sidebar:
    sidebar()
if MOCK:
    st.warning("Mock mode: the results below are fake test data.")

audio = st.file_uploader("Lecture recording", type=["mp3", "wav", "m4a"])

if audio and st.button("✨ Process lecture", type="primary", width="stretch"):
    t = run_step("Transcriber", "Transcribing... (this can take a few minutes)",
                 transcribe, audio)

    left, right = st.columns(2)
    left.metric("Audio length", f"{t['audio_seconds']:.0f} s")
    right.metric("Transcription time", f"{t['processing_seconds']:.1f} s")
    summary_tab, points_tab, transcript_tab = st.tabs(
        ["📌 Summary", "🔑 Key points", "📝 Transcript"])

    # Fill the transcript first, so it is there even if summarizing fails
    with transcript_tab:
        with st.container(height=320, key="transcript"):
            st.text(t["text"])

    s = run_step("Summarizer", "Summarizing... (the transcript tab is ready)",
                 summarize, t["text"])

    with summary_tab:
        with st.container(key="summary"):
            st.write(s["summary"])
        st.metric("Summary time", f"{s['processing_seconds']:.1f} s")

    with points_tab:
        # escape() stops service text being treated as HTML
        st.html("".join(
            f'<div class="point c{i % 4}"><span>{i + 1}</span><div>{html.escape(str(p))}</div></div>'
            for i, p in enumerate(s["key_points"])))
