"""LectureNotes AI web app: upload audio -> transcript -> summary and key points."""
import os
import time

import requests
import streamlit as st

TRANSCRIBER_URL = os.getenv("TRANSCRIBER_URL", "http://transcriber:8001")
SUMMARIZER_URL = os.getenv("SUMMARIZER_URL", "http://summarizer:8002")
MOCK = os.getenv("MOCK", "0") == "1"  # MOCK=1 returns fake results, for testing alone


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


st.title("LectureNotes AI")
st.write("Upload a lecture recording to get a transcript, a summary and key points.")
if MOCK:
    st.warning("Mock mode: the results below are fake test data.")

audio = st.file_uploader("Lecture recording", type=["mp3", "wav", "m4a"])

if audio and st.button("Process"):
    t = run_step("Transcriber", "Transcribing... (this can take a few minutes)",
                 transcribe, audio)

    # Show the transcript right away, so it stays on screen if summarizing fails
    st.subheader("Transcript")
    with st.container(height=250):
        st.text(t["text"])
    st.caption(f"Audio length: {t['audio_seconds']:.0f} s · "
               f"Transcription took {t['processing_seconds']:.1f} s")

    s = run_step("Summarizer", "Summarizing...", summarize, t["text"])

    st.subheader("Summary")
    st.write(s["summary"])

    st.subheader("Key points")
    for point in s["key_points"]:
        st.markdown(f"- {point}")

    st.caption(f"Summary took {s['processing_seconds']:.1f} s")
