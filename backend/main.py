"""FastAPI endpoints for clinic data and browser voice sessions."""

import os
import json
import asyncio
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pipecat.transports.smallwebrtc.request_handler import (
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

load_dotenv(Path(__file__).parent / ".env")

from bot import run_bot
from events import EventBroker
from store import BookingStore

small_webrtc_handler = SmallWebRTCRequestHandler()
event_broker = EventBroker()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize persistent storage and release WebRTC connections."""
    await asyncio.to_thread(booking_store.initialize)
    yield
    await small_webrtc_handler.close()


app = FastAPI(title="Voice Clinic API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# One store instance is shared by API routes and, later, voice tool handlers.
booking_store = BookingStore()


@app.get("/health")
async def health() -> dict[str, str]:
    """Return a simple status response for local development checks."""
    return {"status": "ok"}


@app.post("/api/offer")
async def offer(
    request: SmallWebRTCRequest,
    background_tasks: BackgroundTasks,
):
    """Accept a browser WebRTC offer and start a Pipecat worker."""
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "").strip()
    if (
        not os.getenv("ELEVENLABS_API_KEY")
        or not os.getenv("GOOGLE_API_KEY")
        or not voice_id
        or voice_id.startswith("your-")
    ):
        raise HTTPException(
            status_code=503,
            detail=(
                "Configure ELEVENLABS_API_KEY, GOOGLE_API_KEY, and an eligible "
                "ELEVENLABS_VOICE_ID in backend/.env. Free-tier API calls cannot "
                "use Voice Library voices."
            ),
        )

    async def start_bot(connection) -> None:
        background_tasks.add_task(run_bot, connection, booking_store, event_broker)

    return await small_webrtc_handler.handle_web_request(
        request=request,
        webrtc_connection_callback=start_bot,
    )


@app.patch("/api/offer")
async def patch_offer(request: SmallWebRTCPatchRequest) -> dict[str, str]:
    """Apply ICE candidate updates from the browser client."""
    await small_webrtc_handler.handle_patch_request(request)
    return {"status": "success"}


@app.get("/api/doctors")
async def list_doctors() -> list[dict]:
    """List doctors and their slots for the dashboard."""
    return await asyncio.to_thread(booking_store.list_doctors)


@app.get("/api/availability")
async def get_availability(
    doctor: str | None = None,
    speciality: str | None = None,
    slot_date: date | None = Query(default=None, alias="date"),
) -> list[dict]:
    """Return open slots, optionally filtered by doctor, speciality, or date."""
    return await asyncio.to_thread(
        booking_store.get_availability, doctor=doctor, speciality=speciality, date=slot_date
    )


@app.get("/api/appointments")
async def list_appointments() -> list[dict]:
    """List booked and cancelled appointments."""
    return await asyncio.to_thread(booking_store.list_appointments)


@app.get("/api/events")
async def stream_events() -> StreamingResponse:
    """Stream booking and cancellation events to dashboard clients."""
    async def event_stream():
        async for event in event_broker.subscribe():
            if event is None:
                yield ": keep-alive\n\n"
                continue
            data = json.dumps(event["data"], separators=(",", ":"))
            yield f"event: {event['type']}\ndata: {data}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.exception_handler(ValueError)
async def invalid_request_handler(_request: Request, exc: ValueError) -> JSONResponse:
    """Translate invalid store inputs to a readable client error."""
    return JSONResponse(status_code=400, content={"detail": str(exc)})
