import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from agents.llm_client import StructuredLLMClient
from api.routes.debug_tasks import router as debug_tasks_router
from api.routes.task_events import router as task_events_router
from database.session import SessionLocal, engine, init_harness_db
from harness.runtime import AgentHarness
from harness.task_manager import TaskManager
from harness.worker import HarnessWorker
from observability.events import EventBus
from sandbox.interface import SandboxInterface


def create_app(
    *,
    session_factory=None,
    target_engine=None,
    llm_client: StructuredLLMClient | None = None,
    sandbox: SandboxInterface | None = None,
    recovery_mode: str = "fail",
) -> FastAPI:
    sf = session_factory or SessionLocal
    eng = target_engine or engine
    event_bus = EventBus()
    task_manager = TaskManager(sf, event_bus)
    harness = AgentHarness(
        session_factory=sf,
        task_manager=task_manager,
        event_bus=event_bus,
        llm_client=llm_client,
        sandbox=sandbox,
    )
    worker = HarnessWorker(task_manager, harness.run)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_harness_db(eng)
        await worker.start(recovery_mode=recovery_mode)
        try:
            yield
        finally:
            await worker.stop()

    app = FastAPI(title="Debug Agent Harness API", version="2.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.session_factory = sf
    app.state.event_bus = event_bus
    app.state.task_manager = task_manager
    app.state.harness = harness
    app.state.worker = worker

    app.include_router(debug_tasks_router)
    app.include_router(task_events_router)

    @app.get("/", response_class=HTMLResponse)
    async def serve_ui():
        ui_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "ui", "index.html"))
        with open(ui_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())

    @app.get("/api/health")
    async def health():
        return {"ok": True, "version": "2.0.0"}

    return app


app = create_app()
