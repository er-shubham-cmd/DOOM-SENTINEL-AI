# DOOM SENTINEL AI

> **"Detect. Analyze. Repair. Verify."**

DOOM SENTINEL AI is an autonomous repository auditing and verified patch generation platform that detects software bugs, investigates root causes, generates code fixes, executes automated tests, and verifies patch reliability.

---

## Core Architecture

### 4-Layer Hybrid Code Analysis Engine
1. **Layer 1 — Static & Compiler Diagnostics**
   - **Python**: `ast` parser + `ruff` + `pylint` + `bandit`
   - **JavaScript / TypeScript**: Structural delimiter/pattern analyzer + `eslint` & `tsc` (`frontend/node_modules/.bin`)
   - **Java**: Structural/JDBC/NPE analyzer + `javac -Xlint:all` (when JDK installed)
   - **C / C++**: Memory safety & UB pattern analyzer + `gcc`/`g++`/`clang` `-fsyntax-only` (when installed)
   - **Go**: Structural/resource-leak/`defer`-in-loop/TLS/error-handling analyzer + `go vet` (when Go installed)
   - **PHP**: Structural/SQLi/RCE/`unserialize`/XSS/type-juggling analyzer + `php -l` (when PHP installed)
   *(Every language stays functional via built-in AST/structural/pattern analyzers even when external compilers are unavailable.)*
2. **Layer 2 — Defensive Security & Pattern Rules**
   - Detects hardcoded credentials, SQL injection risks, command injection, insecure deserialization, weak cryptography (`MD5`, `SHA-1`, `ECB`), TLS verification bypass (`verify=False`), path traversal, infinite loops, unreachable code, and unused variables.
3. **Layer 3 — Local ML Risk Classifier + Provider-Independent AI Adapter**
   - **Local ML (No GPU required)**: `Scikit-learn` TF-IDF + structural risk classifier (`ml_risk_scorer.py`) produces defect risk probability (`0–100%`) and explainable structural signals on CPU.
   - **Provider-Independent LLM Adapter**: Supports `Gemini`, `OpenAI`, `Anthropic`, `Groq`, `Ollama`, or `Offline` deterministic mode via backend-only environment configuration.
4. **Layer 4 — Repository Intelligence, Sandboxed Verification & Coordinated Patch Sets**
   - Cross-file AST dependency graph, broken symbol/import & circular dependency detection (`repo_intelligence.py`).
   - Safe public GitHub HTTPS ingestion (`POST /api/analyze/git`) with SSRF protection, shallow `--depth 1` cloning, disabled hooks/submodules, and commit SHA pinning.
   - Isolated sandbox execution (`sandbox_runner.py`) for bug reproduction and pre/post-patch `pytest` regression testing (allowlisted environment, path-traversal prevention, timeout enforcement, optional hardened Docker mode).
   - Coordinated multi-file `PatchSet` generation, combined verification, approval-gated atomic apply, and complete rollback (`patch_set_service.py`).

---

## Project Structure

```text
ai-code-guardian/
├── backend/
│   ├── alembic/                  # Database migrations
│   ├── app/
│   │   ├── ai/                   # Provider-independent LLM adapters & explanation/fix services
│   │   ├── analyzers/            # Python, JS/TS, Java, C/C++, ML classifier, 4-layer pipeline
│   │   ├── api/                  # Modular FastAPI endpoints
│   │   ├── core/                 # Settings, Argon2id hashing, JWT revocation, rate limiting
│   │   ├── database/             # SQLAlchemy engine & session management
│   │   ├── models/               # User, Analysis, Issue, CodeVersion, Report, RevokedToken
│   │   ├── schemas/              # Pydantic request/response schemas
│   │   ├── security/             # Defensive security scanner & Zip-Slip safe archive extractor
│   │   └── services/             # Performance, Test Gen, Report (PDF/JSON), Dashboard, Jobs
│   ├── tests/                    # Automated Pytest suite
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/           # Monaco Editor, FileUploadZone, DiffComparisonPane, UI primitives
│   │   ├── hooks/                # Auth & active workspace state
│   │   ├── layouts/              # 11-module responsive developer dashboard sidebar
│   │   ├── pages/                # Landing, Auth, Overview, Analyzer, Bugs, Security, Perf, Fixer, Tests, Compare, History, Reports, Settings
│   │   ├── services/             # Typed REST API client
│   │   └── test/                 # Vitest + React Testing Library suite
│   ├── package.json
│   └── vercel.json
├── docs/
│   ├── ARCHITECTURE.md
│   └── DEPLOYMENT.md
├── scripts/
│   ├── setup.ps1
│   └── dev.ps1
├── .env.example
├── render.yaml
└── README.md
```

---

## Local Development Setup

### Prerequisites
- **Python 3.12** (dedicated virtual environment at `backend\.venv`)
- **Node.js LTS** & **npm**
- *(Optional)* `javac`, `gcc`/`g++`/`clang` for live compiler diagnostics

### 1. Configure Environment
Copy `.env.example` to `.env` at the repository root (or `backend/.env`):
```powershell
Copy-Item .env.example .env
```
Set a strong `JWT_SECRET_KEY`. Optionally add `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GROQ_API_KEY`, or configure `OLLAMA_BASE_URL` on the backend. Static analysis + Scikit-learn ML scoring work with **no API key**.

### 2. Backend Setup (Python 3.12 `.venv`)
```powershell
cd backend
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
API docs are available at `http://localhost:8000/docs`.

### 3. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## Running Automated Tests

### Backend (`pytest`)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend (`vitest` + TypeScript build)
```powershell
cd frontend
npm test
npm run build
```

---

## Security & Safety Guarantees
- Uploaded source files and ZIP archives are **never executed** on the main backend server.
- Source file uploads validate extensions, file sizes (512 KB/file, 5 MB ZIP), UTF-8 text encoding, and reject binary null bytes.
- ZIP uploads reject path traversal (`..`, absolute paths, drive letters), symlinks, and oversized decompression payloads.
- Passwords are hashed using **Argon2id**; logout revokes JWT IDs server-side.
- Source code persistence in History is **opt-in** (`store_source_code`, disabled by default).
- All AI provider API keys stay strictly on the backend.
