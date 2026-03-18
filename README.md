# FreightIntel AI - FMCSA Carrier Scraper

A full-stack application for scraping FMCSA carrier data with a **persistent backend** that continues running tasks even when you close your browser.

## Architecture

- **Frontend**: Vite + React + TypeScript (same UI as original)
- **Backend**: FastAPI (Python) with background task manager
- **Database**: Supabase PostgreSQL (existing)
- **Scraping**: httpx + BeautifulSoup4 (headless, async)

## Quick Start (Local Development)

### 1. Backend

```bash
cd backend
cp .env.example .env   # Edit with your Supabase credentials
pip install poetry
poetry install
poetry run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Backend runs at: http://localhost:8000

### 2. Frontend

```bash
cd frontend
npm install
# Edit .env to set VITE_BACKEND_URL=http://localhost:8000
npm run dev
```

Frontend runs at: http://localhost:5173

## Deploy Backend to Railway (Recommended - Free Tier)

1. Push this repo to GitHub
2. Go to [railway.app](https://railway.app) and create a new project
3. Select "Deploy from GitHub repo" and pick the `backend` folder
4. Add environment variables in Railway dashboard:
   - `SUPABASE_URL` = your Supabase URL
   - `SUPABASE_SECRET_KEY` = your Supabase service role key
   - `PORT` = 8000
5. Railway will auto-detect the Dockerfile and deploy
6. Copy the Railway public URL (e.g., `https://your-app.up.railway.app`)

### Update Frontend for Production

After deploying the backend:

```bash
cd frontend
# Edit .env: VITE_BACKEND_URL=https://your-app.up.railway.app
npm run build
# Deploy the dist/ folder to Vercel/Netlify/etc.
```

## Deploy Backend with Docker (Any Platform)

```bash
cd backend
docker build -t fmcsa-backend .
docker run -p 8000:8000 --env-file .env fmcsa-backend
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check |
| GET | `/api/proxy?url=...` | FMCSA proxy |
| POST | `/api/fmcsa-register` | FMCSA register scrape |
| GET | `/api/scrape/carrier/{mc}` | Single carrier scrape |
| GET | `/api/scrape/safety/{dot}` | Safety data |
| GET | `/api/scrape/insurance/{dot}` | Insurance data |
| POST | `/api/tasks/scraper/start` | Start scraper task |
| POST | `/api/tasks/scraper/stop` | Stop scraper task |
| GET | `/api/tasks/scraper/status?task_id=...` | Task status |
| GET | `/api/tasks/scraper/data?task_id=...` | Full scraped data |
| POST | `/api/tasks/insurance/start` | Start insurance task |
| POST | `/api/tasks/insurance/stop` | Stop insurance task |
| GET | `/api/tasks/insurance/status?task_id=...` | Insurance task status |
| GET | `/api/tasks/active?task_type=...` | Get active/recent task |
| GET | `/api/tasks` | List all tasks |

## Key Features

- **Persistent Tasks**: Scraping continues on the server even if you close the browser
- **Task Reconnection**: Refreshing the page auto-reconnects to running tasks
- **Background Processing**: Async concurrent scraping with real-time progress
- **CSV Export**: Download all scraped data as CSV
- **Insurance Enrichment**: Bulk insurance data extraction for carriers
