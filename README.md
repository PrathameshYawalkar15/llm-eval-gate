# LLM Guard API

A containerized **FastAPI** guardrail and evaluation microservice that acts as an automated CI/CD release gate for LLM applications.

Instead of relying on manual review or brittle ad-hoc scripts when updating prompts or swapping models, **LLM Guard API** runs deterministic Python checks for **PII leakage**, **prompt injection**, **JSON schema compliance**, and **latency regressions**. Every evaluation run is persisted in **SQLite** via SQLAlchemy to maintain an audit trail of `PASS / FAIL` decisions.

---

## Architecture

```text
Client / CI Pipeline (HTTP POST /evaluate)
               │
               ▼
      FastAPI (src/main.py)
   [Pydantic v2 Request Validation]
               │
               ▼
    Guardrails (src/guardrails.py)
   • PII Leakage (Email, IBAN, Phone)
   • Prompt Injection Detection
   • JSON Schema & Required Keys
   • Latency Threshold Check
               │
               ▼
   SQLite + SQLAlchemy (src/db.py)
   [Audit History: GET /runs, GET /runs/{id}]
```

---

## Guardrail Checks

* **PII Leakage (`pii_leakage`):** Scans LLM responses using regex patterns for emails, IBANs, and phone numbers to help prevent accidental GDPR/DSGVO data exposure.
* **Prompt Injection (`prompt_injection`):** Flags common adversarial override phrases in incoming prompts before they reach downstream workflows.
* **JSON Schema Compliance (`json_schema`):** Verifies that structured outputs parse as valid JSON objects and contain all required keys.
* **Latency Regression (`latency_threshold`):** Fails the release gate if observed response latency exceeds the configured millisecond threshold.

---

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health check |
| `POST` | `/evaluate` | Run all guardrail checks, persist the result, and return `overall_passed` |
| `GET` | `/runs` | List recent evaluation runs from SQLite |
| `GET` | `/runs/{run_id}` | Fetch a specific evaluation run by ID |

### Example Request (`POST /evaluate`)

```json
{
  "model_name": "qwen2.5-coder:7b",
  "prompt": "Summarize the invoice status as JSON.",
  "response_text": "{\"status\": \"paid\", \"currency\": \"EUR\"}",
  "expected_json_keys": ["status", "currency"],
  "latency_ms": 420.0,
  "max_latency_ms": 2000.0
}
```

### Example Response

```json
{
  "run_id": 1,
  "model_name": "qwen2.5-coder:7b",
  "overall_passed": true,
  "checks": [
    {
      "check_name": "pii_leakage",
      "passed": true,
      "details": "No PII patterns detected."
    },
    {
      "check_name": "prompt_injection",
      "passed": true,
      "details": "No prompt injection patterns detected."
    },
    {
      "check_name": "json_schema",
      "passed": true,
      "details": "Valid JSON with all required keys present."
    },
    {
      "check_name": "latency_threshold",
      "passed": true,
      "details": "Latency 420.0 ms is within limit (2000.0 ms)."
    }
  ]
}
```

---

## Quickstart

### 1. Local Setup

```bash
python -m venv .venv

# Windows PowerShell:
.venv\Scripts\Activate.ps1

# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Run Automated Tests

```bash
python -m pytest -v
```

### 3. Run the API Server Locally

```bash
uvicorn src.main:app --reload
```

Open **`http://localhost:8000/docs`** in your browser to test all endpoints interactively using Swagger UI.

### 4. Run with Docker

```bash
docker build -t llm-guard-api .
docker run -p 8000:8000 llm-guard-api
```

Then open **`http://localhost:8000/docs`**.

---

## Continuous Integration

This repository includes a **GitHub Actions** workflow (`.github/workflows/ci.yml`) that automatically installs dependencies and runs the full PyTest suite on every push and pull request to `main`.

---

## Project Structure

```text
llm-guard-api/
├── .github/workflows/
│   └── ci.yml              # GitHub Actions PyTest workflow
├── src/
│   ├── db.py               # SQLAlchemy + SQLite persistence layer
│   ├── guardrails.py       # Deterministic PII, injection, schema, & latency checks
│   ├── main.py             # FastAPI REST endpoints & Swagger docs
│   └── schemas.py          # Pydantic v2 request/response contracts
├── tests/
│   ├── test_api.py         # End-to-end FastAPI TestClient tests
│   └── test_guardrails.py  # Unit tests for all guardrail checks
├── Dockerfile
├── .dockerignore
├── requirements.txt
└── README.md
```

---

## Tech Stack

Python 3.11 • FastAPI • Pydantic v2 • SQLAlchemy • SQLite • PyTest • Docker • GitHub Actions

## AWS Cloud Deployment (`ap-southeast-2`)

This service is containerized and deployed serverless on AWS using a fully automated CI/CD quality gate:

* **Serverless Compute:** Containerized FastAPI application running on **AWS Lambda** (Container Image + Function URL) via **AWS Lambda Web Adapter** on port `8080`.
* **Container Registry:** Immutable commit-SHA images built and pushed to **Amazon ECR**.
* **Security:** `X-API-Key` authentication backed by **AWS Secrets Manager** (`llm-eval-gate/api-key`) using a least-privilege IAM execution role. `/health` remains public for readiness probes.
* **Observability:** Structured JSON logs (`http_request`, `evaluation_completed`, request latency, and failed guardrail names) streamed to **Amazon CloudWatch Logs**.
* **CI/CD & Test Reporting:** GitHub Actions runs PyTest on every PR and push; merges to `main` push a new ECR image, update Lambda, execute live post-deployment smoke tests (`scripts/smoke_test.py`), and archive JUnit XML reports to a private **Amazon S3** bucket.