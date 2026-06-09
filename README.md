# Enterprise Intelligent Document Processing (IDP) Engine

A production-grade, asynchronous document processing pipeline built for enterprise environments. Converts unstructured documents (PDFs, scans, invoices) into deterministic, schema-compliant JSON with PII redaction, confidence scoring, and Human-in-the-Loop (HITL) routing.

## Architecture Overview

```
┌─────────────┐     ┌──────────────┐     ┌─────────────┐     ┌─────────────┐
│   Client    │────▶│  FastAPI     │────▶│   Celery    │────▶│  Document   │
│  (Upload)   │     │  /v1/upload  │     │   Worker    │     │   Parser    │
└─────────────┘     └──────────────┘     └─────────────┘     │(OCR/Layout) │
                                                               └──────┬──────┘
                                                                      │
                    ┌─────────────────────────────────────────────────┘
                    ▼
┌─────────────┐     ┌──────────────┐     ┌─────────────┐     ┌─────────────┐
│  PostgreSQL │◀────│  Confidence  │◀────│  Instructor  │◀────│   Presidio  │
│  (JSONB)    │     │   Scoring    │     │  + Pydantic  │     │  (PII Redact)│
└─────────────┘     └──────────────┘     └─────────────┘     └─────────────┘
       │
       ▼
┌─────────────┐
│   HITL      │
│   Queue     │
└─────────────┘
```

## Tech Stack

- **Backend**: Python 3.11+, FastAPI, Celery, Redis
- **AI / LLM**: `instructor`, Pydantic, OpenAI/Anthropic
- **OCR / CV**: PyMuPDF, Tesseract OCR, Hugging Face Transformers (LayoutLMv3)
- **Security**: Microsoft Presidio (PII detection & anonymization)
- **Database**: PostgreSQL (JSONB for extracted payloads)
- **Infrastructure**: Docker, Docker Compose

## GitHub Codespaces Setup

1. **Create Codespace** from this repo.
2. **Set environment variables**:
   ```bash
   cp .env.example .env
   # Edit .env and add your OPENAI_API_KEY or ANTHROPIC_API_KEY
   ```
3. **Start services**:
   ```bash
   make up
   ```
   This builds images and starts PostgreSQL, Redis, API, and Worker containers.
4. **Initialize database** (first run only):
   ```bash
   make init
   ```
5. **Access API**: Once running, click the forwarded port `8000` in Codespaces. Swagger UI is at `/docs`.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/v1/documents/upload` | Upload document (multipart). Returns `202 Accepted` + `task_id`. |
| GET | `/v1/documents/status/{id}` | Poll processing status and extraction result. |
| GET | `/v1/human-review/queue` | List extractions flagged for human review. |
| POST | `/v1/human-review/{id}/resolve` | Submit corrected JSON after human review. |
| GET | `/health` | Health check. |

## Core Workflow

1. **Async Ingestion**: FastAPI accepts upload, returns `202`, and offloads to Celery.
2. **Document Parsing**: PyMuPDF extracts native PDF text; Tesseract OCR handles scans; LayoutLMv3 (optional) provides spatial bounding boxes.
3. **PII Redaction**: Microsoft Presidio detects and replaces PII with deterministic placeholders (e.g., `<PHONE_NUMBER>`) before any LLM call.
4. **Deterministic Extraction**: The `instructor` library wraps the LLM with strict Pydantic schemas. If schema validation fails, an explicit **validate-repair-retry** loop feeds the error back to the LLM.
5. **Confidence Scoring**: Per-field and overall confidence scores are computed via token logprobs (when available) and **source-grounded verification** (fuzzy matching against OCR text).
6. **HITL Routing**: If any field falls below `CONFIDENCE_THRESHOLD` (default 0.85), the extraction is saved with `REQUIRES_REVIEW` status instead of `COMPLETED`.

## Project Structure

```
idp-engine/
├── app/
│   ├── main.py              # FastAPI app & routes
│   ├── config.py            # Pydantic settings
│   ├── database.py          # SQLAlchemy ORM + PostgreSQL
│   ├── celery_app.py        # Celery configuration
│   ├── tasks.py             # Background processing pipeline
│   ├── schemas/
│   │   └── invoice.py       # Pydantic extraction schemas
│   ├── services/
│   │   ├── document_parser.py   # OCR + LayoutLMv3
│   │   ├── pii_redaction.py   # Microsoft Presidio
│   │   ├── extraction.py      # Instructor + LLM + retry loops
│   │   └── confidence.py      # Source-grounded + logprob scoring
│   └── api/
│       └── __init__.py
├── scripts/
│   └── init_db.py
├── tests/
│   └── test_api.py
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── Makefile
└── .env.example
```

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_API_KEY` | Yes* | OpenAI API key |
| `ANTHROPIC_API_KEY` | Yes* | Anthropic API key (fallback) |
| `LLM_MODEL` | No | Model name (default: `gpt-4o`) |
| `CONFIDENCE_THRESHOLD` | No | HITL routing threshold (default: `0.85`) |
| `LAYOUTLMV3_ENABLED` | No | Enable LayoutLMv3 spatial analysis (default: `false`) |

*At least one LLM key is required.

## Testing

```bash
make test
```

## Operations

```bash
# View logs
make logs

# Shell into API container
make shell

# Stop everything
make down
```

## Security & Compliance

- **PII Redaction**: All sensitive data is anonymized with deterministic placeholders before external LLM transmission, satisfying GDPR/HIPAA data-minimization principles.
- **Schema Enforcement**: Pydantic + Instructor ensure downstream databases never receive malformed JSON.
- **Auditability**: Every extraction retains per-field confidence metrics and HITL resolution history in PostgreSQL.
