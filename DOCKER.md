# Docker Deployment Guide — Enterprise IT Support Agentic RAG Copilot

This document provides complete, step-by-step instructions for building, configuring, and running the **Enterprise IT Support Agentic RAG Copilot** using Docker.

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Project Overview](#2-project-overview)
3. [Environment Configuration](#3-environment-configuration)
4. [Building the Docker Image](#4-building-the-docker-image)
5. [Running the Container](#5-running-the-container)
6. [Ingesting the Sample Knowledge Base](#6-ingesting-the-sample-knowledge-base)
7. [Verifying the Deployment](#7-verifying-the-deployment)
8. [Docker Compose (Optional)](#8-docker-compose-optional)
9. [Production Deployment Considerations](#9-production-deployment-considerations)
10. [Common Issues and Troubleshooting](#10-common-issues-and-troubleshooting)
11. [Stopping and Cleaning Up](#11-stopping-and-cleaning-up)
12. [Architecture Reference](#12-architecture-reference)

---

## 1. Prerequisites

Before proceeding, ensure the following software is installed on your machine:

| Requirement | Minimum Version | Verify Command |
|---|---|---|
| **Docker Engine** | 20.10+ | `docker --version` |
| **Docker Compose** *(optional)* | 2.0+ | `docker compose version` |
| **Git** | 2.30+ | `git --version` |

### Required API Keys

This application depends on several external services. You must obtain API keys before running the container:

| Service | Purpose | Sign-Up URL |
|---|---|---|
| **Groq** | LLM for routing, grading, rewriting, and answer generation | [https://console.groq.com](https://console.groq.com) |
| **OpenAI** | Embeddings and fallback LLM | [https://platform.openai.com](https://platform.openai.com) |
| **Tavily** | Web search fallback when private KB evidence is weak | [https://tavily.com](https://tavily.com) |
| **Pinecone** | Managed vector database for the private knowledge base | [https://www.pinecone.io](https://www.pinecone.io) |

> [!IMPORTANT]
> All four API keys (`GROQ_API_KEY`, `OPENAI_API_KEY`, `TAVILY_API_KEY`, `PINECONE_API_KEY`) are **required** for the application to function correctly. The container will start without them, but all LLM and retrieval operations will fail at runtime.

---

## 2. Project Overview

The Dockerfile uses a **single-stage build** based on `python:3.11-slim`:

```text
python:3.11-slim base image
        ↓
Set working directory to /app
        ↓
Set environment variables (no .pyc, unbuffered output, PORT=8080)
        ↓
Copy and install Python dependencies
        ↓
Copy application source code
        ↓
Expose port 8080
        ↓
Launch Uvicorn (FastAPI) server on 0.0.0.0:8080
```

### Dockerfile Reference

```dockerfile
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=8080

COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8080

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
```

### .dockerignore

The following files and directories are excluded from the Docker build context to reduce image size and prevent secrets from leaking into the image:

```text
.env
.git
.gitignore
.vscode
__pycache__
*.pyc
*.pyo
*.pyd
venv
.venv
env
.pytest_cache
tests
*.log
```

> [!CAUTION]
> The `.env` file is excluded from the Docker image by `.dockerignore`. This is intentional — API keys and secrets must **never** be baked into a Docker image. Instead, pass them at runtime using `--env-file` or `-e` flags (see [Section 5](#5-running-the-container)).

---

## 3. Environment Configuration

### Step 3.1 — Create the `.env` file

In the **project root directory**, create a file named `.env` with the following content:

```env
# ─── LLM API Keys ───────────────────────────────────────────
GROQ_API_KEY=your_groq_api_key_here
OPENAI_API_KEY=your_openai_api_key_here

# ─── External Search ────────────────────────────────────────
TAVILY_API_KEY=your_tavily_api_key_here

# ─── Vector Database (Pinecone) ─────────────────────────────
PINECONE_API_KEY=your_pinecone_api_key_here
PINECONE_INDEX_NAME=fde-it-support-rag
PINECONE_NAMESPACE=company-it-kb

# ─── LLM Models ─────────────────────────────────────────────
GROQ_MODEL=openai/gpt-oss-20b
EMBEDDING_MODEL=all-MiniLM-L6-v2

# ─── Security ───────────────────────────────────────────────
ADMIN_API_KEY=replace_with_a_random_secret

# ─── Application Settings ───────────────────────────────────
APP_ENV=production
```

Replace every `your_..._here` placeholder with your actual API key.

### Step 3.2 — Environment Variable Reference

| Variable | Required | Default | Description |
|---|---|---|---|
| `GROQ_API_KEY` | ✅ Yes | — | Groq Cloud API key for the main LLM |
| `OPENAI_API_KEY` | ✅ Yes | — | OpenAI API key for embeddings / fallback |
| `TAVILY_API_KEY` | ✅ Yes | — | Tavily API key for web search fallback |
| `PINECONE_API_KEY` | ✅ Yes | — | Pinecone API key for the vector database |
| `PINECONE_INDEX_NAME` | Optional | `fde-it-support-rag` | Name of the Pinecone index |
| `PINECONE_NAMESPACE` | Optional | `company-it-kb` | Namespace inside the Pinecone index |
| `GROQ_MODEL` | Optional | `openai/gpt-oss-20b` | Groq model identifier |
| `EMBEDDING_MODEL` | Optional | `all-MiniLM-L6-v2` | HuggingFace embedding model name |
| `ADMIN_API_KEY` | Yes | — | Secret for `X-Admin-Key` access to `/api/ingest` and all `/api/tickets` endpoints |
| `APP_ENV` | Optional | `development` | Set to `production` in deployed environments |
| `PORT` | Optional | `8080` | Port the Uvicorn server listens on inside the container |

> [!WARNING]
> `ADMIN_API_KEY` has no insecure default. Protected endpoints return an error until you configure a unique random value. Generate one with:
>
> ```bash
> python -c "import secrets; print(secrets.token_urlsafe(32))"
> ```
>
> Store the generated value in `.env`. Send it in the `X-Admin-Key` header when calling `/api/ingest` or any `/api/tickets` endpoint. The LangGraph agent creates escalation tickets through the internal ticket service and does not need the key in the browser.

---

## 4. Building the Docker Image

### Step 4.1 — Clone the repository (if not already cloned)

```bash
git clone https://github.com/<your-org>/Enterprise-IT-Support-Agentic-RAG-Copilot.git
cd Enterprise-IT-Support-Agentic-RAG-Copilot
```

### Step 4.2 — Build the image

```bash
docker build -t it-support-copilot:latest .
```

**What happens during the build:**

1. Docker pulls the `python:3.11-slim` base image (~150 MB).
2. `requirements.txt` is copied and all Python packages are installed (this layer is cached on subsequent builds unless `requirements.txt` changes).
3. The full application source (`app/`, `static/`, `templates/`, `data/`, etc.) is copied into the image.
4. Port `8080` is documented as the exposed port.

**Expected output (final lines):**

```text
 => [5/5] COPY . .
 => exporting to image
 => => writing image sha256:...
 => => naming to docker.io/library/it-support-copilot:latest
```

### Step 4.3 — Verify the image was created

```bash
docker images it-support-copilot
```

Expected output:

```text
REPOSITORY           TAG       IMAGE ID       CREATED          SIZE
it-support-copilot   latest    <hash>         <seconds> ago    ~1.5 GB
```

> [!NOTE]
> The image size is approximately 1.5 GB because it includes PyTorch and HuggingFace Sentence Transformers for local embedding generation. This is expected.

---

## 5. Running the Container

### Option A — Run with `--env-file` (Recommended)

This method reads all environment variables from your `.env` file:

```bash
docker run -p 8000:8000 --env-file .env it-support-copilot:latest
```

**Flag breakdown:**

| Flag | Purpose |
|---|---|
| `-d` | Run the container in detached (background) mode |
| `--name it-copilot` | Assign a human-readable name to the container |
| `--env-file .env` | Inject environment variables from the `.env` file |
| `-p 8080:8080` | Map host port `8080` → container port `8080` |

### Option B — Run with inline environment variables

If you prefer to pass secrets individually (useful in CI/CD pipelines):

```bash
docker run -d \
  --name it-copilot \
  -e GROQ_API_KEY="gsk_..." \
  -e OPENAI_API_KEY="sk-..." \
  -e TAVILY_API_KEY="tvly-..." \
  -e PINECONE_API_KEY="pcsk_..." \
  -e PINECONE_INDEX_NAME="fde-it-support-rag" \
  -e ADMIN_API_KEY="your-secure-admin-key" \
  -e APP_ENV="production" \
  -p 8080:8080 \
  it-support-copilot:latest
```

### Option C — Run on a custom port

To run the application on a different host port (e.g., `3000`):

```bash
docker run -d \
  --name it-copilot \
  --env-file .env \
  -p 3000:8080 \
  it-support-copilot:latest
```

The application will then be accessible at `http://localhost:3000`.

### Verify the container is running

```bash
docker ps
```

Expected output:

```text
CONTAINER ID   IMAGE                       STATUS         PORTS                    NAMES
<hash>         it-support-copilot:latest   Up X seconds   0.0.0.0:8080->8080/tcp   it-copilot
```

### View container logs

```bash
docker logs it-copilot
```

You should see Uvicorn startup output:

```text
INFO:     Started server process [1]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8080 (Press CTRL+C to quit)
```

To follow logs in real-time:

```bash
docker logs -f it-copilot
```

---

## 6. Ingesting the Sample Knowledge Base

The project includes sample IT knowledge base documents in `data/sample_kb/`. These must be ingested into Pinecone **before** the RAG workflow can retrieve private knowledge.

### Option A — Run ingestion inside the running container

```bash
docker exec it-copilot python ingest_sample_kb.py
```

Expected output:

```text
Indexed 2 files -> <N> chunks -> <N> Pinecone vectors
```

### Option B — Run ingestion as a one-off container

```bash
docker run --rm \
  --env-file .env \
  it-support-copilot:latest \
  python ingest_sample_kb.py
```

> [!NOTE]
> The ingestion step only needs to be run **once** (or whenever the sample knowledge base documents in `data/sample_kb/` are updated). The vectors are stored persistently in Pinecone — they survive container restarts.

---

## 7. Verifying the Deployment

### Step 7.1 — Health check

```bash
curl http://localhost:8080/api/health
```

Expected response:

```json
{
  "status": "ok",
  "service": "Enterprise IT Support Agentic RAG Copilot"
}
```

### Step 7.2 — Test the chat endpoint

```bash
curl -X POST http://localhost:8080/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "How do I connect to the company VPN from home?"}'
```

Expected response (abbreviated):

```json
{
  "answer": "...",
  "source_used": "private_kb",
  "trace": ["Router → KB", "Private KB retrieval → 4 chunks", "..."],
  "citations": []
}
```

### Step 7.3 — Open the Web UI

Open your browser and navigate to:

```text
http://localhost:8080
```

You should see the **Enterprise IT Support Agentic RAG Copilot** web interface with a chat input field and a sidebar for document upload.

### Step 7.4 — API documentation (Swagger UI)

FastAPI automatically generates interactive API documentation:

```text
http://localhost:8080/docs
```

---

## 8. Docker Compose (Optional)

For a more streamlined workflow, create a `docker-compose.yml` file in the project root:

```yaml
version: "3.9"

services:
  it-copilot:
    build:
      context: .
      dockerfile: Dockerfile
    container_name: it-copilot
    env_file:
      - .env
    ports:
      - "8080:8080"
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8080/api/health"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 40s
    volumes:
      - copilot-data:/app/data
      - copilot-uploads:/app/uploads

volumes:
  copilot-data:
    driver: local
  copilot-uploads:
    driver: local
```

### Docker Compose Commands

| Action | Command |
|---|---|
| **Build and start** | `docker compose up -d --build` |
| **View logs** | `docker compose logs -f` |
| **Stop** | `docker compose down` |
| **Stop and remove volumes** | `docker compose down -v` |
| **Rebuild after code changes** | `docker compose up -d --build` |
| **Run ingestion** | `docker compose exec it-copilot python ingest_sample_kb.py` |

---

## 9. Production Deployment Considerations

### 9.1 Security Checklist

- [ ] Set `APP_ENV=production` in the environment.
- [ ] Change `ADMIN_API_KEY` to a strong, randomly generated secret (minimum 32 characters).
- [ ] Do **not** commit `.env` to version control — it is already listed in `.gitignore`.
- [ ] Use Docker secrets or a vault service (e.g., AWS Secrets Manager, HashiCorp Vault) for API keys in cloud deployments.
- [ ] Run the container as a non-root user by adding to the Dockerfile:
  ```dockerfile
  RUN adduser --disabled-password --gecos "" appuser
  USER appuser
  ```

### 9.2 Resource Recommendations

| Resource | Minimum | Recommended |
|---|---|---|
| **CPU** | 2 vCPUs | 4 vCPUs |
| **Memory** | 2 GB | 4 GB |
| **Disk** | 5 GB | 10 GB |

> [!TIP]
> The HuggingFace `all-MiniLM-L6-v2` embedding model is loaded into memory at startup. Allocate at least 2 GB of RAM to the container to avoid OOM (Out of Memory) errors.

### 9.3 Running Behind a Reverse Proxy

If deploying behind Nginx or another reverse proxy, configure it to forward to the container port:

```nginx
server {
    listen 443 ssl;
    server_name copilot.yourcompany.com;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### 9.4 Cloud Deployment

The Docker image is compatible with major cloud container services:

| Platform | Service |
|---|---|
| **AWS** | ECS (Fargate), App Runner, EKS |
| **Google Cloud** | Cloud Run, GKE |
| **Azure** | Container Apps, AKS |
| **Railway / Render** | Direct Dockerfile deployment |

For **Google Cloud Run** as an example:

```bash
# Tag and push to Google Artifact Registry
docker tag it-support-copilot:latest gcr.io/<PROJECT_ID>/it-support-copilot:latest
docker push gcr.io/<PROJECT_ID>/it-support-copilot:latest

# Deploy to Cloud Run
gcloud run deploy it-support-copilot \
  --image gcr.io/<PROJECT_ID>/it-support-copilot:latest \
  --port 8080 \
  --set-env-vars "GROQ_API_KEY=...,OPENAI_API_KEY=...,TAVILY_API_KEY=...,PINECONE_API_KEY=..." \
  --allow-unauthenticated
```

---

## 10. Common Issues and Troubleshooting

### Container exits immediately

**Check logs:**

```bash
docker logs it-copilot
```

| Symptom | Likely Cause | Fix |
|---|---|---|
| `ModuleNotFoundError` | Dependency not in `requirements.txt` | Rebuild the image after updating `requirements.txt` |
| `KeyError: 'GROQ_API_KEY'` or empty key error | Missing environment variable | Ensure `.env` file is passed with `--env-file .env` |
| `Connection refused` on Pinecone | Invalid `PINECONE_API_KEY` or index does not exist | Verify the key and ensure the index `fde-it-support-rag` exists in your Pinecone console |
| `OOMKilled` | Insufficient memory | Increase container memory to at least 2 GB (`docker run -m 2g ...`) |

### Port already in use

```text
Error: Bind for 0.0.0.0:8080 failed: port is already allocated
```

**Fix:** Use a different host port:

```bash
docker run -d --name it-copilot --env-file .env -p 9090:8080 it-support-copilot:latest
```

### Cannot connect to the web UI

1. Verify the container is running: `docker ps`
2. Check that the port mapping is correct: the host port (left of `:`) is the port you open in the browser.
3. If running inside a VM or remote server, ensure the firewall allows inbound traffic on the mapped port.

### Rebuilding after code changes

```bash
docker stop it-copilot
docker rm it-copilot
docker build -t it-support-copilot:latest .
docker run -d --name it-copilot --env-file .env -p 8080:8080 it-support-copilot:latest
```

Or with Docker Compose:

```bash
docker compose up -d --build
```

---

## 11. Stopping and Cleaning Up

### Stop the container

```bash
docker stop it-copilot
```

### Remove the container

```bash
docker rm it-copilot
```

### Remove the Docker image

```bash
docker rmi it-support-copilot:latest
```

### Full cleanup (remove all stopped containers, unused images, networks)

```bash
docker system prune -a
```

> [!CAUTION]
> `docker system prune -a` removes **all** unused images and stopped containers across your system, not just those related to this project. Use with care.

---

## 12. Architecture Reference

The following diagram shows how the Docker container fits into the overall system:

```text
┌──────────────────────────────────────────────────────────────────┐
│                      Docker Container                            │
│                                                                  │
│   ┌───────────────────────────────────────────────────────────┐  │
│   │                    Uvicorn (Port 8080)                     │  │
│   │                                                           │  │
│   │   ┌──────────┐   ┌──────────┐   ┌──────────────────────┐ │  │
│   │   │ FastAPI  │──▶│ LangGraph│──▶│ Agentic RAG Workflow │ │  │
│   │   │  Routes  │   │  Engine  │   │  (Route/Grade/Retry) │ │  │
│   │   └──────────┘   └──────────┘   └──────────┬───────────┘ │  │
│   │                                            │              │  │
│   │                              ┌─────────────┴────────┐     │  │
│   │                              │                      │     │  │
│   │                              ▼                      ▼     │  │
│   │                     ┌──────────────┐      ┌────────────┐  │  │
│   │                     │   Pinecone   │      │   Tavily   │  │  │
│   │                     │  (Private KB)│      │ (Web Search│  │  │
│   │                     │  [External]  │      │ [External] │  │  │
│   │                     └──────────────┘      └────────────┘  │  │
│   │                              │                      │     │  │
│   │                              └──────────┬───────────┘     │  │
│   │                                         ▼                 │  │
│   │                                ┌──────────────┐           │  │
│   │                                │   Groq LLM   │           │  │
│   │                                │  [External]   │           │  │
│   │                                └──────────────┘           │  │
│   └───────────────────────────────────────────────────────────┘  │
│                                                                  │
│   ┌─────────────┐  ┌──────────┐  ┌────────────┐  ┌───────────┐  │
│   │ /app/data/  │  │ /app/    │  │ /app/      │  │ /app/     │  │
│   │  audit.db   │  │ uploads/ │  │ static/    │  │ templates/│  │
│   │  sample_kb/ │  │          │  │ css/ js/   │  │ index.html│  │
│   └─────────────┘  └──────────┘  └────────────┘  └───────────┘  │
└──────────────────────────────────────────────────────────────────┘
         ▲
         │  Host port mapping (-p 8080:8080)
         ▼
   ┌──────────────┐
   │  Browser /   │
   │  API Client  │
   └──────────────┘
```

---

## Quick Start Summary

```bash
# 1. Clone the repository
git clone https://github.com/<your-org>/Enterprise-IT-Support-Agentic-RAG-Copilot.git
cd Enterprise-IT-Support-Agentic-RAG-Copilot

# 2. Create .env file with your API keys
cp .env.example .env
# Edit .env and fill in your actual API keys

# 3. Build the Docker image
docker build -t it-support-copilot:latest .

# 4. Run the container
docker run -d --name it-copilot --env-file .env -p 8080:8080 it-support-copilot:latest

# 5. Ingest sample knowledge base
docker exec it-copilot python ingest_sample_kb.py

# 6. Open in browser
# → http://localhost:8080
```

---

*This document was prepared for the Enterprise IT Support Agentic RAG Copilot project deployment.*
