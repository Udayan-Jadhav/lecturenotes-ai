# LectureNotes AI

Upload a lecture recording and get a transcript, a short summary and key points.
CS-552 Intro to Cloud Computing, Binghamton University.

Team: Yash Varpe (transcriber, VM), Udayan Jadhav (web app, poster), Ketan Mahajan (summarizer, compose, repo).

## Services
| Service | Port | What it does |
|---|---|---|
| web | 8501 | Streamlit upload page |
| transcriber | 8001 | Whisper (faster-whisper) speech-to-text |
| summarizer | 8002 | Gemini summary and key points |

## Running it (each person, on the shared VM)
```bash
cd ~/lecturenotes-ai
cp .env.example .env          # then put the real GEMINI_API_KEY and GEMINI_MODEL in .env
WEB_PORT=8501 docker compose -p yash up --build     # Yash
WEB_PORT=8502 docker compose -p udayan up --build   # Udayan
WEB_PORT=8503 docker compose -p ketan up --build    # Ketan
```

Open the app from your laptop with an SSH tunnel (use your own port):
```bash
gcloud compute ssh lecturenotes-vm --zone=us-east1-b -- -L 8501:localhost:8501
```
Then open http://localhost:8501

Never commit `.env` or API keys.
