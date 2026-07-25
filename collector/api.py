from contextlib import asynccontextmanager

import asyncio

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .config import settings
from .service import TimingService

service = TimingService(settings)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await service.start()
    yield
    await service.stop()


app = FastAPI(title="Apex Live Local API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    connection = service.normalizer.state["connection"]["status"]
    feed_health = service.diagnostics_summary()["health"]
    return {
        "ok": connection != "source_unavailable" and feed_health != "critical",
        "connection": connection,
        "feed_health": feed_health,
        "report": str(service.diagnostics.report_path.resolve()),
    }


@app.get("/state")
async def state(delay: float = Query(default=0, ge=0, le=300)):
    return service.state(delay)


@app.get("/diagnostics/report")
async def diagnostics_report():
    return service.write_diagnostic_report()


@app.get("/diagnostics/download")
async def diagnostics_download():
    service.write_diagnostic_report()
    return FileResponse(
        service.diagnostics.report_path,
        media_type="application/json",
        filename="apex-live-diagnostic-report.json",
    )


@app.websocket("/ws")
async def websocket_feed(websocket: WebSocket):
    await websocket.accept()
    queue = service.subscribe()
    delay = 0.0
    try:
        await websocket.send_json(service.state(delay))
        while True:
            update_task = asyncio.create_task(queue.get())
            command_task = asyncio.create_task(websocket.receive_json())
            done, pending = await asyncio.wait(
                {update_task, command_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            if command_task in done:
                command = command_task.result()
                requested = command.get("delay", delay) if isinstance(command, dict) else delay
                delay = min(300.0, max(0.0, float(requested)))
            await websocket.send_json(service.state(delay))
    except WebSocketDisconnect:
        pass
    finally:
        service.unsubscribe(queue)
