"""
Background task manager for persistent scraping.
Tasks continue running on the server even if the user closes their browser.
"""
import asyncio
import uuid
import os
from datetime import datetime
from typing import Optional
from supabase import create_client, Client

from app.scraper import scrape_carrier, fetch_insurance_data

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_ANON_KEY", "")


def get_supabase() -> Client:
    return create_client(SUPABASE_URL, SUPABASE_KEY)


class TaskManager:
    def __init__(self):
        self.tasks: dict[str, dict] = {}
        self._running_tasks: dict[str, asyncio.Task] = {}

    async def start_scraper_task(self, config: dict) -> str:
        task_id = str(uuid.uuid4())[:8]
        start_point = int(config.get("startPoint", "1580000"))
        record_count = int(config.get("recordCount", 50))
        include_carriers = config.get("includeCarriers", True)
        include_brokers = config.get("includeBrokers", False)
        only_authorized = config.get("onlyAuthorized", True)

        self.tasks[task_id] = {
            "id": task_id,
            "type": "scraper",
            "status": "running",
            "config": config,
            "progress": 0,
            "completed": 0,
            "total": record_count,
            "extracted": 0,
            "dbSaved": 0,
            "failed": 0,
            "logs": [
                f"[{self._now()}] Task {task_id} started",
                f"[{self._now()}] Targeting {record_count} records starting at MC# {start_point}",
                f"[{self._now()}] Filters: carriers={include_carriers}, brokers={include_brokers}, authorized_only={only_authorized}",
            ],
            "scrapedData": [],
            "startedAt": datetime.utcnow().isoformat(),
            "stoppedAt": None,
        }

        loop = asyncio.get_event_loop()
        async_task = loop.create_task(
            self._run_scraper(task_id, start_point, record_count,
                              include_carriers, include_brokers, only_authorized)
        )
        self._running_tasks[task_id] = async_task
        return task_id

    async def start_insurance_task(self, config: dict) -> str:
        task_id = str(uuid.uuid4())[:8]
        dot_numbers = config.get("dotNumbers", [])
        mc_range_start = config.get("rangeStart")
        mc_range_end = config.get("rangeEnd")

        self.tasks[task_id] = {
            "id": task_id,
            "type": "insurance",
            "status": "running",
            "config": config,
            "progress": 0,
            "completed": 0,
            "total": len(dot_numbers),
            "insFound": 0,
            "dbSaved": 0,
            "failed": 0,
            "logs": [
                f"[{self._now()}] \U0001f680 Insurance task {task_id} started",
                f"[{self._now()}] \U0001f50d Targeting {len(dot_numbers)} DOT records",
            ],
            "startedAt": datetime.utcnow().isoformat(),
            "stoppedAt": None,
        }

        loop = asyncio.get_event_loop()
        async_task = loop.create_task(
            self._run_insurance(task_id, dot_numbers)
        )
        self._running_tasks[task_id] = async_task
        return task_id

    def stop_task(self, task_id: str):
        if task_id in self.tasks:
            self.tasks[task_id]["status"] = "stopping"
            self._add_log(task_id, "Stop signal received. Finishing current operation...")
        if task_id in self._running_tasks:
            # Don't cancel - let it check the flag and stop gracefully
            pass

    def get_task_status(self, task_id: str) -> Optional[dict]:
        task = self.tasks.get(task_id)
        if not task:
            return None
        # Return a copy without the full scraped data array to keep response small
        result = {k: v for k, v in task.items() if k != "scrapedData"}
        result["scrapedCount"] = len(task.get("scrapedData", []))
        # Include last 20 scraped items for live table preview
        result["recentData"] = task.get("scrapedData", [])[-20:]
        # Only return last 100 logs to keep response manageable
        result["logs"] = task.get("logs", [])[-100:]
        return result

    def get_task_data(self, task_id: str) -> Optional[list]:
        task = self.tasks.get(task_id)
        if not task:
            return None
        return task.get("scrapedData", [])

    def get_active_task_id(self, task_type: str) -> Optional[str]:
        """Get the most recent running or completed task of given type."""
        candidates = [(tid, t) for tid, t in self.tasks.items() if t.get("type") == task_type]
        if not candidates:
            return None
        # Prefer running tasks, then most recently started
        running = [c for c in candidates if c[1].get("status") == "running"]
        if running:
            return running[-1][0]
        return candidates[-1][0]

    def list_tasks(self) -> list[dict]:
        result = []
        for task_id, task in self.tasks.items():
            result.append({
                "id": task_id,
                "type": task.get("type"),
                "status": task.get("status"),
                "progress": task.get("progress"),
                "startedAt": task.get("startedAt"),
                "stoppedAt": task.get("stoppedAt"),
            })
        return result

    # ─── Internal: Scraper runner ──────────────────────────────────────────────
    async def _run_scraper(self, task_id: str, start: int, total: int,
                           include_carriers: bool, include_brokers: bool,
                           only_authorized: bool):
        task = self.tasks[task_id]
        db = get_supabase()
        completed = 0
        extracted = 0
        db_saved = 0
        failed = 0
        batch_buffer: list[dict] = []
        BATCH_SIZE = 50

        for i in range(total):
            if task["status"] == "stopping":
                break

            mc = str(start + i)
            self._add_log(task_id, f"Scraping MC# {mc} ({i+1}/{total})...")

            try:
                data = await scrape_carrier(mc)
            except Exception as e:
                self._add_log(task_id, f"[Error] MC {mc}: {str(e)[:100]}")
                data = None

            completed += 1

            if data:
                entity_type = (data.get("entityType") or "").upper()
                status_text = (data.get("status") or "").upper()
                is_carrier = "CARRIER" in entity_type
                is_broker = "BROKER" in entity_type

                matches_filter = True
                if not include_carriers and is_carrier and not is_broker:
                    matches_filter = False
                if not include_brokers and is_broker and not is_carrier:
                    matches_filter = False
                if only_authorized:
                    if "NOT AUTHORIZED" in status_text or "AUTHORIZED" not in status_text:
                        matches_filter = False

                if matches_filter:
                    extracted += 1
                    task["scrapedData"].append(data)
                    batch_buffer.append(data)
                    self._add_log(task_id, f"[Success] MC {mc}: {data.get('legalName', 'Unknown')}")

                    # Batch save to Supabase
                    if len(batch_buffer) >= BATCH_SIZE:
                        saved = await self._save_batch_to_supabase(db, batch_buffer)
                        db_saved += saved
                        self._add_log(task_id, f"DB Sync: {saved}/{len(batch_buffer)} records saved")
                        batch_buffer = []
                else:
                    self._add_log(task_id, f"[Filtered] MC {mc}: {data.get('legalName', '')} (didn't match filters)")
            else:
                failed += 1
                self._add_log(task_id, f"[No Data] MC {mc}")

            task["completed"] = completed
            task["extracted"] = extracted
            task["dbSaved"] = db_saved
            task["failed"] = failed
            task["progress"] = round((completed / total) * 100)

        # Final batch save
        if batch_buffer:
            saved = await self._save_batch_to_supabase(db, batch_buffer)
            db_saved += saved
            task["dbSaved"] = db_saved
            self._add_log(task_id, f"Final sync: {saved} records saved")

        task["status"] = "completed" if task["status"] != "stopping" else "stopped"
        task["stoppedAt"] = datetime.utcnow().isoformat()
        self._add_log(task_id, f"Task finished. Extracted: {extracted}, DB saved: {db_saved}, Failed: {failed}")

        if task_id in self._running_tasks:
            del self._running_tasks[task_id]

    # ─── Internal: Insurance runner ────────────────────────────────────────────
    async def _run_insurance(self, task_id: str, dot_numbers: list[str]):
        task = self.tasks[task_id]
        db = get_supabase()
        ins_found = 0
        db_saved_count = 0
        failed_count = 0
        # Rate limiting: 3 requests per second = 333ms per request
        REQUEST_DELAY = 0.333  # seconds

        for i, dot in enumerate(dot_numbers):
            try:
                if task["status"] == "stopping":
                    break

                self._add_log(task_id, f"\u23f3 [INSURANCE] [{i+1}/{len(dot_numbers)}] Querying DOT: {dot}...")

                try:
                    result = await fetch_insurance_data(dot)
                    policies = result.get("policies", [])

                    if policies:
                        ins_found += 1
                        self._add_log(task_id, f"\u2728 Success: {len(policies)} insurance filings for {dot}")

                        # Save to Supabase
                        try:
                            resp = db.table("carriers").update({
                                "insurance_policies": policies,
                                "updated_at": datetime.utcnow().isoformat(),
                            }).eq("dot_number", dot).execute()
                            if resp.data:
                                db_saved_count += 1
                                self._add_log(task_id, f"\u2705 DB Sync: DOT {dot} updated")
                            else:
                                self._add_log(task_id, f"\u26a0\ufe0f DOT {dot} not in carriers table, skipping DB save")
                        except Exception as e:
                            self._add_log(task_id, f"\u274c DB Fail: Could not sync {dot}")
                    else:
                        self._add_log(task_id, f"\u26a0\ufe0f No insurance found for DOT {dot}")
                except Exception as e:
                    failed_count += 1
                    self._add_log(task_id, f"\u274c Fail: Insurance timeout for DOT {dot}")
            except Exception as e:
                # Top-level safety net: never let a single record crash the whole task
                failed_count += 1
                self._add_log(task_id, f"\u274c Unexpected error on DOT {dot}: {str(e)[:80]}")

            task["completed"] = i + 1
            task["insFound"] = ins_found
            task["dbSaved"] = db_saved_count
            task["failed"] = failed_count
            task["progress"] = round(((i + 1) / len(dot_numbers)) * 100) if dot_numbers else 100

            # Throttle to 3 requests per second (333ms per request)
            await asyncio.sleep(REQUEST_DELAY)

        task["status"] = "completed" if task["status"] != "stopping" else "stopped"
        task["stoppedAt"] = datetime.utcnow().isoformat()
        self._add_log(task_id, f"\U0001f389 ENRICHMENT COMPLETE. Database fully synchronized.")

        if task_id in self._running_tasks:
            del self._running_tasks[task_id]

    # ─── Helpers ───────────────────────────────────────────────────────────────
    async def _save_batch_to_supabase(self, db: Client, batch: list[dict]) -> int:
        saved = 0
        for carrier in batch:
            try:
                record = {
                    "mc_number": carrier.get("mcNumber"),
                    "dot_number": carrier.get("dotNumber"),
                    "legal_name": carrier.get("legalName"),
                    "dba_name": carrier.get("dbaName"),
                    "entity_type": carrier.get("entityType"),
                    "status": carrier.get("status"),
                    "email": carrier.get("email"),
                    "phone": carrier.get("phone"),
                    "power_units": carrier.get("powerUnits"),
                    "drivers": carrier.get("drivers"),
                    "non_cmv_units": carrier.get("nonCmvUnits"),
                    "physical_address": carrier.get("physicalAddress"),
                    "mailing_address": carrier.get("mailingAddress"),
                    "date_scraped": carrier.get("dateScraped"),
                    "mcs150_date": carrier.get("mcs150Date"),
                    "mcs150_mileage": carrier.get("mcs150Mileage"),
                    "operation_classification": carrier.get("operationClassification", []),
                    "carrier_operation": carrier.get("carrierOperation", []),
                    "cargo_carried": carrier.get("cargoCarried", []),
                    "out_of_service_date": carrier.get("outOfServiceDate"),
                    "state_carrier_id": carrier.get("stateCarrierId"),
                    "duns_number": carrier.get("dunsNumber"),
                    "safety_rating": carrier.get("safetyRating"),
                    "safety_rating_date": carrier.get("safetyRatingDate"),
                    "basic_scores": carrier.get("basicScores"),
                    "oos_rates": carrier.get("oosRates"),
                    "insurance_policies": carrier.get("insurancePolicies"),
                    "inspections": carrier.get("inspections"),
                    "crashes": carrier.get("crashes"),
                }
                db.table("carriers").upsert(record, on_conflict="mc_number").execute()
                saved += 1
            except Exception as e:
                print(f"Error saving carrier {carrier.get('mcNumber')}: {e}")
        return saved

    def _add_log(self, task_id: str, message: str):
        if task_id in self.tasks:
            self.tasks[task_id]["logs"].append(f"[{self._now()}] {message}")

    def _now(self) -> str:
        return datetime.utcnow().strftime("%H:%M:%S")


# Singleton instance
task_manager = TaskManager()
