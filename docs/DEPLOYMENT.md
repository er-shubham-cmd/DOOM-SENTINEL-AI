# Deployment Guide — DOOM SENTINEL AI

## Production Architecture
- **Frontend**: Static React + Vite bundle deployed on **Vercel** (`frontend/vercel.json`)
- **Backend**: FastAPI + Uvicorn web service deployed on **Render** (`render.yaml`)
- **Database**: Managed **PostgreSQL** (`DATABASE_URL=postgresql+psycopg://...`)

---

## 1. Environment Variables

### Backend (Render)
| Variable | Required | Description |
| --- | --- | --- |
| `APP_ENV` | Yes | Set to `production` |
| `DEBUG` | Yes | Set to `false` (hides dev password-reset token previews) |
| `JWT_SECRET_KEY` | Yes | Strong 64-char random secret |
| `DATABASE_URL` | Yes | PostgreSQL SQLAlchemy URI (`postgresql+psycopg://user:pass@host:5432/dbname`) |
| `CORS_ORIGINS` | Yes | Exact Vercel origin(s), e.g. `https://ai-code-guardian.vercel.app` |
| `AI_PROVIDER` | No | `auto`, `gemini`, `openai`, `anthropic`, `ollama`, or `offline` |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | No | Server-side only; never expose with `VITE_` prefix |

### Frontend (Vercel)
| Variable | Required | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | Yes | Backend API base URL, e.g. `https://ai-code-guardian-api.onrender.com/api` |

---

## 2. Database Migrations (Alembic)
Before starting the production server or during Render's `buildCommand`:
```bash
cd backend
pip install -r requirements.txt
alembic upgrade head
```
*Note: Render's managed PostgreSQL connection strings sometimes start with `postgres://` or `postgresql://`. Use `postgresql+psycopg://` for SQLAlchemy 2 + `psycopg` v3.*

---

## 3. Hosting Limitations & Resource Requirements
- **Free Tier Constraints**: Free web tiers (e.g., Render Free 512 MB RAM) cannot host large GPU transformer models locally. Therefore, DOOM SENTINEL AI intentionally runs CPU-friendly **Scikit-learn TF-IDF + structural risk classification** alongside external LLM APIs (`Gemini`, `OpenAI`, `Anthropic`).
- **Compiler Availability in Containers**: Standard Python Render containers include `ruff`, `pylint`, `bandit`, and `ast` out of the box, while `javac`, `gcc`, or `tsc` require custom Docker images or buildpacks. When external compilers are absent, DOOM SENTINEL AI automatically runs its built-in structural, pattern, and defensive security analyzers and discloses tool availability honestly via `/api/capabilities`.
- **Cold Starts & Timeouts**: Free-tier instances spin down after inactivity; first request may take 20–40 seconds. Large multi-file projects should use `async_mode=true` on `/api/analyze/project`.

---

## 4. Troubleshooting
- **CORS Errors in Browser**: Ensure `CORS_ORIGINS` on Render matches your exact Vercel HTTPS domain without a trailing slash.
- **401 Unauthorized after Redeploy**: Verify `JWT_SECRET_KEY` is persisted as an environment variable rather than regenerated per boot.
- **PostgreSQL Connection Refused**: Check `?sslmode=require` on external managed Postgres URLs if required by the provider.
