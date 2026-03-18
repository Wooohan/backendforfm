from fastapi import FastAPI, Request, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, JSONResponse
import httpx
import os
from dotenv import load_dotenv

load_dotenv()

from app.scraper import scrape_carrier, fetch_safety_data, fetch_insurance_data
from app.task_manager import task_manager
from app.fmcsa_register import scrape_fmcsa_register

app = FastAPI()

# Disable CORS. Do not remove this for full-stack development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

ALLOWED_DOMAINS = [
    "safer.fmcsa.dot.gov",
    "ai.fmcsa.dot.gov",
    "searchcarriers.com",
    "li-public.fmcsa.dot.gov",
]

# ─── Health ────────────────────────────────────────────────────────────────────
@app.get("/healthz")
async def healthz():
    return {"status": "ok"}

@app.get("/health")
async def health():
    return {"status": "ok", "message": "FMCSA Scraper Backend is running"}

# ─── Proxy (replaces Vercel /api/proxy) ────────────────────────────────────────
@app.get("/api/proxy")
async def proxy(url: str = Query(...)):
    is_allowed = any(domain in url for domain in ALLOWED_DOMAINS)
    if not is_allowed:
        return JSONResponse(status_code=403, content={"error": "Domain not allowed"})
    try:
        # Use JSON-appropriate headers for searchcarriers.com (insurance API)
        if "searchcarriers.com" in url:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-US,en;q=0.5",
                "Referer": "https://searchcarriers.com/",
                "Origin": "https://searchcarriers.com",
            }
        else:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
            }
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)
        content_type = resp.headers.get("content-type", "text/html; charset=utf-8")
        return PlainTextResponse(content=resp.text, status_code=resp.status_code, headers={
            "Content-Type": content_type,
            "Access-Control-Allow-Origin": "*",
        })
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

# ─── FMCSA Register ───────────────────────────────────────────────────────────
@app.post("/api/fmcsa-register")
async def fmcsa_register(request: Request):
    body = await request.json()
    date_str = body.get("date", None)
    result = await scrape_fmcsa_register(date_str)
    if result.get("success"):
        return result
    return JSONResponse(status_code=500 if "error" in result else 400, content=result)

# ─── Single carrier scrape ────────────────────────────────────────────────────
@app.get("/api/scrape/carrier/{mc_number}")
async def scrape_single_carrier(mc_number: str):
    data = await scrape_carrier(mc_number)
    if data:
        return data
    return JSONResponse(status_code=404, content={"error": "No data found"})

# ─── Safety data ──────────────────────────────────────────────────────────────
@app.get("/api/scrape/safety/{dot_number}")
async def scrape_safety(dot_number: str):
    data = await fetch_safety_data(dot_number)
    return data

# ─── Insurance data ───────────────────────────────────────────────────────────
@app.get("/api/scrape/insurance/{dot_number}")
async def scrape_insurance(dot_number: str):
    data = await fetch_insurance_data(dot_number)
    return data

# ─── Background Task Endpoints ────────────────────────────────────────────────
@app.post("/api/tasks/scraper/start")
async def start_scraper_task(request: Request):
    body = await request.json()
    config = body.get("config", {})
    task_id = await task_manager.start_scraper_task(config)
    return {"task_id": task_id, "status": "started"}

@app.post("/api/tasks/scraper/stop")
async def stop_scraper_task(request: Request):
    body = await request.json()
    task_id = body.get("task_id")
    if not task_id:
        return JSONResponse(status_code=400, content={"error": "task_id required"})
    task_manager.stop_task(task_id)
    return {"task_id": task_id, "status": "stopping"}

@app.get("/api/tasks/scraper/status")
async def get_scraper_status(task_id: str = Query(...)):
    status = task_manager.get_task_status(task_id)
    if not status:
        return JSONResponse(status_code=404, content={"error": "Task not found"})
    return status

@app.post("/api/tasks/insurance/start")
async def start_insurance_task(request: Request):
    body = await request.json()
    config = body.get("config", {})
    task_id = await task_manager.start_insurance_task(config)
    return {"task_id": task_id, "status": "started"}

@app.post("/api/tasks/insurance/stop")
async def stop_insurance_task(request: Request):
    body = await request.json()
    task_id = body.get("task_id")
    if not task_id:
        return JSONResponse(status_code=400, content={"error": "task_id required"})
    task_manager.stop_task(task_id)
    return {"task_id": task_id, "status": "stopping"}

@app.get("/api/tasks/insurance/status")
async def get_insurance_status(task_id: str = Query(...)):
    status = task_manager.get_task_status(task_id)
    if not status:
        return JSONResponse(status_code=404, content={"error": "Task not found"})
    return status

@app.get("/api/tasks/scraper/data")
async def get_scraper_data(task_id: str = Query(...)):
    data = task_manager.get_task_data(task_id)
    if data is None:
        return JSONResponse(status_code=404, content={"error": "Task not found"})
    return data

@app.get("/api/tasks/active")
async def get_active_task(task_type: str = Query("scraper")):
    task_id = task_manager.get_active_task_id(task_type)
    if not task_id:
        return {"task_id": None}
    status = task_manager.get_task_status(task_id)
    return {"task_id": task_id, "task": status}

@app.get("/api/tasks")
async def list_tasks():
    return task_manager.list_tasks()
