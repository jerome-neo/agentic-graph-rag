# Simple Agentic Graph RAG using FalkorDB

This repository contains a small end-to-end knowledge-graph stack:

- **FalkorDB** as the graph datastore
- **FastAPI** backend for ingestion, schema inspection, and graph search
- **Streamlit** frontend for file upload, chat, and graph visualization
- **Agent Model** OpenAI or local ollama models

The application accepts common structured and unstructured file types, extracts text and row data, stores it as a simple graph model, and exposes a conversational query interface.

<img src="docs/img/graph-rag.png" alt="Architecture Diagram" style="display: block; margin: 0 auto; width: 60%;">

## Supported uploads

`csv`, `json`, `pdf`, `epub`, `azw3`, `docx`, `pptx`, `xlsx`, `md`, `html`, `xml`

* The frontend portion for uploading these files have been comment out for now, but the backend ingestion (naive version) and graph storage still works.

## Run with Docker Compose
You may want to edit the docker-compose file to adjust the API configuration and keys.
1. Make sure Docker is installed and running.
2. Start the full stack:

```bash
docker compose up --build
```

3. Open the apps:
   - Frontend: http://localhost:8501
   - Backend API: http://localhost:8000
   - FalkorDB Redis: localhost:6380
   - FalkorDB web UI: http://localhost:3001

## Local development

If you want to run the Python apps directly:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload --port 8000
streamlit run frontend/app.py
```