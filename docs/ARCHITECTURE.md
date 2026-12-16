# Architecture Overview — DOOM SENTINEL AI

## System Flow
```text
Browser (React + Monaco + TanStack Query)
   │  Bearer JWT + HTTPS/JSON or Multipart FormData
   ▼
FastAPI Gateway (Pydantic Validation + CORS + Rate Limiter)
   ├── /api/auth/*        ──► Argon2id + PyJWT + RevokedToken & ResetToken tables
   ├── /api/analyze*      ──► 4-Layer Hybrid Pipeline + Safe ZIP Extractor + Background Jobs
   ├── /api/bugs/*        ──► Filtered Issues + Issue Resolution tracking
   ├── /api/ai/*          ──► Provider Adapter (Gemini/OpenAI/Anthropic/Ollama/Offline)
   │                            └── Post-Fix Re-Validation (re-runs static checks!)
   ├── /api/security/*    ──► Defensive Security Rules + Bandit (+ Semgrep detection)
   ├── /api/performance/* ──► AST Loop/Cyclomatic Complexity Analyzer
   ├── /api/tests/*       ──► 6-Category Unit Test Generator (pytest/Vitest/JUnit/C++)
   ├── /api/reports/*     ──► ReportLab PDF + JSON Report Builder
   └── /api/dashboard/*   ──► Real SQL Aggregations (Severity, Language, Quality Trend)
```

## Privacy & Non-Execution Guarantee
- Arbitrary user code is **never** `exec()`-ed, `eval()`-ed, or run as a binary on the backend server.
- Compiler integrations (`tsc`, `javac`, `gcc`, `g++`) run strictly in syntax/warning-check mode (`--noEmit`, `-fsyntax-only`, `-Xlint:all`) inside short-lived temporary paths that are deleted in `finally:` blocks.
- Source code persistence is opt-in per user (`User.store_source_code`), defaulting to `false`.
