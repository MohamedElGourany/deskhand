"""The HTTP API, and the web app when it has been built."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from statistics import median
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .agent import Agent
from .llm import Model
from .models import Approval, Article, NewRequest, Rejection, Status
from .models import Request as HelpRequest
from .store import Conflict, NotFound, Store
from .worker import Worker


def create_app(store: Store, model: Model, token: str | None = None, web: Path | None = None) -> FastAPI:
    worker = Worker(store, Agent(store, model))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        worker.start()
        yield
        worker.stop()

    app = FastAPI(title="Deskhand", lifespan=lifespan)

    @app.exception_handler(NotFound)
    async def not_found(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse({"detail": "Not found"}, status_code=404)

    @app.exception_handler(Conflict)
    async def conflict(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=409)

    def staff_only(authorization: Annotated[str, Header()] = "") -> None:
        if token and not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "Sign in with the staff token")

    # Anyone may send a request. Reading and deciding is for staff.
    @app.post("/api/requests", status_code=201)
    def send(new: NewRequest) -> dict[str, str]:
        request = store.add(new)
        worker.wake()
        return {"id": request.id}

    staff = APIRouter(prefix="/api", dependencies=[Depends(staff_only)])

    @staff.get("/requests")
    def requests() -> list[HelpRequest]:
        return store.requests()

    @staff.get("/requests/{request_id}")
    def request(request_id: str) -> HelpRequest:
        return store.get(request_id)

    @staff.post("/requests/{request_id}/approve")
    def approve(request_id: str, approval: Approval) -> HelpRequest:
        return store.approve(request_id, approval)

    @staff.post("/requests/{request_id}/reject")
    def reject(request_id: str, rejection: Rejection) -> HelpRequest:
        return store.reject(request_id, rejection)

    @staff.post("/requests/{request_id}/retry")
    def retry(request_id: str, version: int) -> HelpRequest:
        request = store.retry(request_id, version)
        worker.wake()
        return request

    @staff.get("/articles/{article_id}")
    def article(article_id: str) -> Article:
        return store.article(article_id)

    @staff.get("/summary")
    def summary() -> dict[str, Any]:
        everything = store.requests(limit=10_000)
        approved = [r.decision or {} for r in everything if r.status == Status.APPROVED]
        times = [r.run.seconds for r in everything if r.run]
        return {
            "model": model.name,
            "approved": len(approved),
            "approved_unchanged": sum(not d.get("edited") for d in approved),
            "median_seconds": median(times) if times else None,
        }

    app.include_router(staff)

    @app.middleware("http")
    async def headers(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/docs"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
            )
        return response

    if web and web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True))
    return app
