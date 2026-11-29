"""FastAPI application for the local invoice dashboard."""
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ingest.web.finance import expense_report
from ingest.web.gpu import read_gpu
from ingest.web.reports import list_reports, read_report
from ingest.web.store import Job, JobStore
from ingest.web.worker import Worker

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 52,428,800 bytes


class QueueUpdate(BaseModel):
    paused: bool


class ApprovalUpdate(BaseModel):
    approval_status: Literal["pending", "approved", "rejected"]


def _detect_suffix(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return ".pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    return None


def _clean_filename(raw_name: str | None, suffix: str) -> str:
    if not raw_name:
        return f"invoice{suffix}"
    parts = [p for p in re.split(r"[/\\]", raw_name) if p and p not in (".", "..")]
    cleaned = parts[-1].strip() if parts else ""
    return cleaned or f"invoice{suffix}"


def _serialize_job(job: Job, queue_positions: dict[str, int]) -> dict:
    elapsed: int | None = None
    if job.started_at is not None:
        end = time.time() if job.state == "running" else (job.finished_at or time.time())
        elapsed = max(0, int(round(end - job.started_at)))
    return {
        "id": job.id,
        "name": job.name,
        "state": job.state,
        "stage": job.stage,
        "questions": job.questions,
        "elapsed_seconds": elapsed,
        "queue_position": queue_positions.get(job.id) if job.state == "queued" else None,
        "status": job.status,
        "to_check": job.to_check,
        "model_error": job.model_error,
        "error": job.error,
        "approval_status": job.approval_status,
    }


def _page_count(store: JobStore, job_id: str) -> int:
    pages_dir = store.folder(job_id) / "pages"
    if not pages_dir.is_dir():
        return 0
    return sum(1 for p in pages_dir.glob("*.png") if p.stem.isdigit())


def create_app(
    store: JobStore,
    worker: Worker,
    reports: Path,
    port: int,
    site: Path,
    dev_origin: str | None = None,
    gpu: Callable[[], dict | None] = read_gpu,
) -> FastAPI:
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    allowed_hosts = {
        "127.0.0.1",
        "localhost",
        f"127.0.0.1:{port}",
        f"localhost:{port}",
    }
    allowed_origins = {
        f"http://127.0.0.1:{port}",
        f"http://localhost:{port}",
    }
    if dev_origin:
        allowed_origins.add(dev_origin.rstrip("/"))

    @app.middleware("http")
    async def localhost_safety(request: Request, call_next):
        host = (request.headers.get("host") or "").strip().lower()
        if host not in allowed_hosts:
            return JSONResponse(status_code=403, content={"detail": "Foreign host refused"})
        if request.method in ("POST", "PUT", "DELETE", "PATCH"):
            origin = request.headers.get("origin")
            if origin is not None and origin.rstrip("/") not in allowed_origins:
                return JSONResponse(status_code=403, content={"detail": "Foreign origin refused"})
        return await call_next(request)

    def _state_payload() -> dict:
        paused = store.paused
        any_running = any(j.state == "running" for j in store.list())
        return {
            "paused": paused,
            "pausing": bool(paused and any_running),
            "model": worker.model_state,
            "gpu": gpu(),
            "vision_model": "not used yet",
        }

    @app.post("/api/jobs")
    async def upload_job(file: UploadFile = File(...)):
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="File exceeds the 50 MB limit")
            chunks.append(chunk)
        data = b"".join(chunks)
        suffix = _detect_suffix(data)
        if suffix is None:
            raise HTTPException(
                status_code=400,
                detail="Only PDF, PNG and JPEG files are supported (judged by file content)",
            )
        name = _clean_filename(file.filename, suffix)
        job = store.add(name, suffix, data)
        worker.wake()
        return _serialize_job(job, store.queue_positions())

    @app.get("/api/jobs")
    def get_jobs():
        positions = store.queue_positions()
        return [_serialize_job(job, positions) for job in store.list()]

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        payload = _serialize_job(job, store.queue_positions())
        payload["pages"] = _page_count(store, job_id)
        payload["view"] = store.view(job_id)
        return payload

    @app.get("/api/jobs/{job_id}/pages/{page_name}")
    def get_job_page(job_id: str, page_name: str):
        if store.get(job_id) is None:
            raise HTTPException(status_code=404, detail="Job not found")
        match = re.fullmatch(r"([1-9]\d*)\.png", page_name)
        if not match:
            raise HTTPException(status_code=404, detail="Page not found")
        page_path = store.folder(job_id) / "pages" / page_name
        if not page_path.is_file():
            raise HTTPException(status_code=404, detail="Page not found")
        return FileResponse(page_path, media_type="image/png")

    @app.delete("/api/jobs/{job_id}")
    def delete_job(job_id: str):
        if store.get(job_id) is None:
            raise HTTPException(status_code=404, detail="Job not found")
        try:
            deleted = store.delete(job_id)
        except OSError as exc:
            raise HTTPException(
                status_code=500, detail=f"Could not remove job files: {exc}"
            ) from exc
        if not deleted:
            raise HTTPException(status_code=409, detail="Running job cannot be deleted")
        return {"deleted": True}

    @app.post("/api/jobs/{job_id}/retry")
    def retry_job(job_id: str):
        if store.get(job_id) is None:
            raise HTTPException(status_code=404, detail="Job not found")
        if not store.retry(job_id):
            raise HTTPException(status_code=409, detail="Job cannot be retried")
        worker.wake()
        updated = store.get(job_id)
        return _serialize_job(updated, store.queue_positions())

    @app.patch("/api/jobs/{job_id}/approval")
    def set_approval(job_id: str, body: ApprovalUpdate):
        updated = store.set_approval(job_id, body.approval_status)
        if updated is None:
            if store.get(job_id) is None:
                raise HTTPException(status_code=404, detail="Job not found")
            raise HTTPException(
                status_code=409, detail="Only a finished invoice can be approved or rejected"
            )
        return _serialize_job(updated, store.queue_positions())

    @app.get("/api/finance/expenses")
    def get_expenses():
        return expense_report(store)

    @app.get("/api/state")
    def get_state():
        return _state_payload()

    @app.put("/api/queue")
    def update_queue(body: QueueUpdate):
        store.paused = body.paused
        any_running = any(j.state == "running" for j in store.list())
        if body.paused and not any_running:
            worker._unload_model()
        worker.wake()
        return _state_payload()

    @app.get("/api/reports")
    def get_reports():
        return list_reports(reports)

    @app.get("/api/reports/{name:path}")
    def get_report(name: str):
        try:
            return read_report(reports, name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Report not found") from exc

    if site.is_dir() and (site / "index.html").is_file():
        app.mount("/", StaticFiles(directory=site, html=True), name="site")
    else:
        @app.get("/")
        def missing_site():
            return HTMLResponse(
                "<h1>Dashboard frontend is not built</h1>"
                "<p>Build it first with: <code>cd web && npm install && npm run build</code></p>",
                status_code=200,
            )

    return app
