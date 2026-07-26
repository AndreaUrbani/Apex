from contextlib import asynccontextmanager

import asyncio
import sqlite3

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .config import settings
from .history_db import Formula1HistoryDatabase
from .service import TimingService

service = TimingService(settings)
history_database = Formula1HistoryDatabase(
    settings.history_database_path,
    start_year=settings.history_database_start_year,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await service.start()
    history_database.initialize()
    history_sync_task = (
        asyncio.create_task(
            asyncio.to_thread(history_database.sync),
            name="f1-history-database-sync",
        )
        if settings.enable_history_database
        else None
    )
    yield
    await service.stop()
    if history_sync_task:
        await asyncio.gather(history_sync_task, return_exceptions=True)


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
    database_status = history_database.status()["status"]
    return {
        "ok": connection != "source_unavailable" and feed_health != "critical",
        "connection": connection,
        "feed_health": feed_health,
        "history_database": database_status,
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


@app.get("/statistics/database")
async def statistics_database():
    return history_database.status()


@app.get("/statistics/current-circuit")
async def statistics_current_circuit(
    since: int = Query(default=2000, ge=1950, le=2100),
):
    circuit_name = service.state()["session"].get("circuit_name")
    try:
        return await asyncio.to_thread(
            history_database.current_circuit_statistics,
            circuit_name,
            since=since,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(
            status_code=503,
            detail=f"Historical database unavailable: {error}",
        ) from error


@app.get("/statistics/circuit/{circuit_reference}")
async def statistics_circuit(
    circuit_reference: str,
    since: int = Query(default=2000, ge=1950, le=2100),
):
    try:
        return await asyncio.to_thread(
            history_database.circuit_statistics,
            circuit_reference,
            since=since,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(
            status_code=503,
            detail=f"Historical database unavailable: {error}",
        ) from error


@app.get("/statistics/driver/{driver_reference}")
async def statistics_driver(
    driver_reference: str,
    since: int = Query(default=2000, ge=1950, le=2100),
):
    try:
        return await asyncio.to_thread(
            history_database.driver_statistics,
            driver_reference,
            since=since,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(
            status_code=503,
            detail=f"Historical database unavailable: {error}",
        ) from error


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
