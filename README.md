# OutreachHub

> **About:** OutreachHub is an end-to-end, human-in-the-loop job search and outreach platform. Upload your resume once, automatically discover and score matching engineering roles across public ATS boards, company career pages, and remote job feeds, tailor your resume to any job description using the Google XYZ formula, and review/send personalized outreach one by one.

---

## Key Features

- **Local Auth with Sign In / Sign Up (`/login`)**: Switch between Sign In and Sign Up, with session cookies and scoped Bearer API tokens for the browser extension.
- **Resume Parsing & Auto-Sync (`/profile`)**: Upload a `.pdf`, `.txt`, or `.md` resume to extract skills and bio, and automatically sync search keywords across all collectors.
- **Multi-Source Job Discovery & `Run all` (`/sources`)**:
  - **One-Click `Run all`**: Run every enabled source at once (`POST /api/sources/run-all`) with isolated per-source error handling, deduplication, and scoring.
  - **Company Careers (ATS)**: Concurrent scanning across 210+ companies on **Greenhouse**, **Lever**, **Ashby**, **SmartRecruiters**, **Workable**, and **Amazon Jobs** (supporting India & Worldwide/Work-from-Anywhere roles).
  - **Company Career Search (`search_dork`)**: Searches across 250+ company career portals (including Workday, Eightfold, Oracle Cloud, and custom career sites) using **Serper.dev**, **Tavily**, **Brave Search**, or **SerpAPI**.
  - **LinkedIn & Naukri Search (`linkedin`, `naukri`)**: Public search-indexed LinkedIn jobs/hiring posts and Naukri listings focused on 39 enterprise companies (PayPal, Goldman Sachs, JPMorgan, Morgan Stanley, Ericsson, Cisco, Nvidia, etc.) plus broad India/Remote queries.
  - **Remote & Tech Boards**: Hacker News (`Who is hiring`), RemoteOK, We Work Remotely, Remotive, Himalayas, Jobicy, Arbeitnow, GitHub, Working Nomads, YC, Reddit, Lobsters, and DEV.
  - **Eligibility Filters**: Built-in filters for recency, India/worldwide remote eligibility (rejecting US/EU/UK-only locks), 0–1 YOE entry-level focus (excluding `2+` YOE and senior/lead titles, including `Associate Software Engineer` and `Trainee` roles), student-only exclusions, and aggregator domain blocking.
- **Resume-Matched Scoring, Manual Import & Tailor Resume to JD (`/leads`)**:
  - Scores every collected role against your uploaded resume skills and experience bracket, and supports bulk CSV / raw-text lead import.
  - **Tailor** button on every job runs a 4-part ATS & Interview analysis (Recruiter Match Score + Top 5 Missing Keywords + Google XYZ Rewrite + ATS Audit + 3 Hardest Technical Q&As) using **Gemini**, **Groq**, **OpenAI**, or **Anthropic** (with a deterministic fallback).
- **Review Queue & Gmail OAuth (`/review`, `/settings`)**:
  - Approve, edit, skip, regenerate, or opt-out drafts one by one (`A`, `E`, `S`, `R`, `N`) with warm-up limits, send windows, and suppression list enforcement.
- **Tracker, Analytics & In-App Manual (`/tracker`, `/analytics`, `/help`)**:
  - 7-stage Kanban board (`Drafted` → `Sent` → `Replied` → `Call` → `Trial Task` → `Won` → `Closed`) with Gmail reply detection, live dashboard stats, source/channel analytics, and searchable manual.
- **Browser Extension (`extension/`, Manifest V3)**:
  - Assisted manual mode for Chrome/Brave across LinkedIn, Naukri, X, and Wellfound: token-authenticated page capture (`Send Page to OutreachHub`), 20-second human pacing, 24-hour warning pauses, and draft filling you send yourself.

---

## Tech Stack

- **Backend**: FastAPI, SQLAlchemy, Alembic, SQLite (Postgres-ready), APScheduler, `httpx`, `pypdf`
- **Frontend**: Next.js 16 (App Router, Turbopack), React 19, TypeScript, Tailwind CSS, Radix UI, TanStack Table
- **Extension**: Chrome / Brave Manifest V3 (`extension/`)

---

## Quick Start (Local, No Docker)

### 1. Environment Variables

```bash
cp .env.example .env
```

Edit `.env` and set `APP_SECRET` (any long random string):

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 2. Backend (Python 3.11+)

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

- API docs: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/api/health`

### 3. Frontend (Node 20+)

```bash
cd frontend
npm install
npm run dev
```

- App: `http://localhost:3000` (create your local login on first visit)
- If your backend runs on a different port (e.g., `8001`), set `NEXT_PUBLIC_API_URL=http://localhost:8001` in `frontend/.env.local`.

### 4. Quick Start (Docker)

```bash
cp .env.example .env   # edit APP_SECRET and optional API keys
docker compose up --build
```

---

## Optional API Keys (All in `.env`)

| Key | Purpose | Free Tier |
| --- | --- | --- |
| `APP_SECRET` | Session cookie signing (**required**) | Local random string |
| `GEMINI_API_KEY` | Resume tailoring, scoring, drafting | Free tier (Google AI Studio) |
| `GROQ_API_KEY` | Alternative fast LLM provider | Free tier (Groq Console) |
| `ANTHROPIC_API_KEY` | Claude LLM provider | Pay-as-you-go |
| `SERPER_API_KEY` | Google Search across company career sites | 2,500 free queries (no card) |
| `TAVILY_API_KEY` | Alternative search API | 1,000 free/month (no card) |
| `BRAVE_API_KEY` / `SERPAPI_KEY` | Alternative search-dork providers | Optional |
| `GOOGLE_OAUTH_CLIENT_ID` / `_SECRET` | Gmail OAuth send & reply detection | Free (Google Cloud Desktop App) |

Everything else (ATS boards, remote job feeds, resume parsing, heuristic scoring, Kanban tracker) works **without API keys**.

---

## Browser Extension Setup (Chrome / Brave)

1. Open `chrome://extensions` (or `brave://extensions`).
2. Enable **Developer mode**.
3. Click **Load unpacked** and select the `extension/` folder.
4. Open the extension popup, set your **API URL** (e.g. `http://localhost:8000`), paste an API token (`POST /api/tokens`), and click **Save & Test Connection**.

---

## Tests & Build

```bash
cd backend && python -m pytest        # Backend API, collectors, scoring, auth tests
cd frontend && npm run build          # TypeScript check + Next.js production build
```

---

## Compliance & Safety

- **Human-in-the-loop**: Every outreach message is reviewed and approved by you before sending.
- **No automated scraping behind logins**: LinkedIn, X, and Wellfound are never scraped or automated; the browser extension only reads the visible page you opened yourself.
- **Privacy**: `.env`, `.env.local`, and local SQLite databases (`backend/data/`) are gitignored so your credentials and personal data are never committed.

---

## Repository Layout

```text
backend/         FastAPI app, SQLAlchemy models, Alembic migrations, collectors, tests
frontend/        Next.js web application (Dashboard, Profile, Sources, Leads, Review, Tracker, Analytics, Settings, Help)
extension/       Manifest V3 browser extension (assisted manual mode)
config/          YAML collector configuration (sources.yaml)
USER_MANUAL.md   Full user manual (also rendered in-app at /help)
docker-compose.yml
```
