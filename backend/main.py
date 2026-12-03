"""FastAPI endpoints for clinic data and browser voice sessions."""

import os
import json
import asyncio
from uuid import UUID, uuid4
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import aiohttp
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from loguru import logger
from pipecat.transports.smallwebrtc.connection import IceServer, SmallWebRTCConnection
from pipecat.transports.smallwebrtc.request_handler import (
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

load_dotenv(Path(__file__).parent / ".env")

from bot import run_bot
from events import EventBroker
from store import BookingStore

event_broker = EventBroker()
bot_tasks: set[asyncio.Task] = set()
active_sessions: dict[str, SmallWebRTCRequestHandler] = {}
cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize storage and stop active voice workers at shutdown."""
    await asyncio.to_thread(booking_store.initialize)
    yield
    for handler in tuple(active_sessions.values()):
        await handler.close()
    active_sessions.clear()
    for task in tuple(bot_tasks):
        task.cancel()
    if bot_tasks:
        await asyncio.gather(*bot_tasks, return_exceptions=True)


app = FastAPI(title="Voice Clinic API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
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


async def _ice_server_configs() -> list[dict]:
    """Get public STUN plus optional short-lived TURN credentials."""
    servers = [{"urls": "stun:stun.l.google.com:19302"}]
    credentials_url = os.getenv("METERED_TURN_CREDENTIALS_URL", "").strip()
    configured_servers = os.getenv("PIPECAT_ICE_SERVERS", "").strip()

    if credentials_url:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(credentials_url) as response:
                response.raise_for_status()
                turn_servers = await response.json()
        if not isinstance(turn_servers, list) or not turn_servers:
            raise ValueError("TURN credentials endpoint returned no ICE servers")
        servers.extend(turn_servers)
    elif configured_servers:
        parsed = json.loads(configured_servers)
        if not isinstance(parsed, list):
            raise ValueError("PIPECAT_ICE_SERVERS must be a JSON array")
        servers.extend(parsed)

    # aiortc currently uses the first TURN URL it recognizes. Put TURN-over-TLS
    # first so Render can use outbound TCP/443 if its outbound UDP path is blocked.
    def turn_priority(server: dict) -> tuple[int, str]:
        urls = server.get("urls", [])
        if isinstance(urls, str):
            urls = [urls]
        ranked = sorted(
            urls,
            key=lambda url: (
                0 if url.startswith("turns:") else
                1 if "transport=tcp" in url else
                2 if url.startswith("turn:") else 3,
                url,
            ),
        )
        server["urls"] = ranked if isinstance(server.get("urls"), list) else ranked[0]
        first_url = ranked[0]
        priority = (
            0 if first_url.startswith("turns:") else
            1 if "transport=tcp" in first_url else
            2 if first_url.startswith("turn:") else 3
        )
        return (priority, first_url)

    servers.sort(key=turn_priority)
    has_turn = any(
        str(url).startswith(("turn:", "turns:"))
        for server in servers
        for url in (
            server.get("urls", [])
            if isinstance(server.get("urls"), list)
            else [server.get("urls", "")]
        )
    )
    turn_required = os.getenv("REQUIRE_TURN", "false").casefold() == "true"
    if turn_required and not has_turn:
        raise ValueError("REQUIRE_TURN is enabled but no TURN server is configured")
    if (credentials_url or configured_servers) and not has_turn:
        raise ValueError("TURN configuration does not contain a TURN URL")

    return servers


@app.post("/api/start")
async def start_call() -> dict:
    """Create a SmallWebRTC session; the bot starts when its offer arrives."""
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
                "ELEVENLABS_VOICE_ID on the backend."
            ),
        )

    try:
        ice_config = await _ice_server_configs()
        handler = SmallWebRTCRequestHandler(
            ice_servers=[IceServer(**server) for server in ice_config]
        )
    except Exception as error:
        # Metered's credentials endpoint includes its API key in the URL; keep
        # exception details out of logs so a failed request cannot expose it.
        logger.error("Could not configure SmallWebRTC ICE servers ({})", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail="Voice connection setup failed. Check the TURN configuration and try again.",
        ) from error

    session_id = str(uuid4())
    await asyncio.to_thread(booking_store.start_call, session_id)
    active_sessions[session_id] = handler
    return {"sessionId": session_id, "iceConfig": {"iceServers": ice_config}}


@app.post("/api/sessions/{session_id}/api/offer")
async def handle_webrtc_offer(
    session_id: str,
    offer: SmallWebRTCRequest,
) -> dict:
    """Negotiate a browser offer and launch a Pipecat worker for that peer."""
    handler = active_sessions.get(session_id)
    if handler is None:
        raise HTTPException(status_code=404, detail="Voice session expired. Start a new call.")

    async def start_pipeline(connection: SmallWebRTCConnection) -> None:
        task = asyncio.create_task(_run_webrtc_bot(connection, session_id))
        bot_tasks.add(task)
        task.add_done_callback(bot_tasks.discard)

    try:
        answer = await handler.handle_web_request(offer, start_pipeline)
        return answer or {"status": "accepted"}
    except Exception as error:
        logger.exception("SmallWebRTC offer negotiation failed")
        raise HTTPException(status_code=500, detail="WebRTC negotiation failed") from error


async def _run_webrtc_bot(connection: SmallWebRTCConnection, session_id: str) -> None:
    """Run one bot and release its session handler when the peer disconnects."""
    status = "completed"
    end_reason = "call_ended"
    try:
        await run_bot(connection, booking_store, event_broker, session_id)
    except Exception:
        status = "failed"
        end_reason = "voice_worker_error"
        logger.exception("SmallWebRTC voice worker failed")
    finally:
        try:
            await asyncio.to_thread(
                booking_store.finish_call,
                session_id,
                status=status,
                end_reason=end_reason,
            )
            if status == "failed":
                call_record = await asyncio.to_thread(booking_store.get_call, session_id)
                if call_record and (call_record.get("summary") or {}).get("analysis_status") == "pending":
                    await asyncio.to_thread(
                        booking_store.save_call_summary,
                        session_id,
                        {
                            "intent": None,
                            "outcome": "none",
                            "summary": "Summary unavailable.",
                            "issues": [],
                            "analysis_status": "failed",
                        },
                    )
        except Exception as error:
            logger.error("Could not persist call completion ({})", type(error).__name__)
        handler = active_sessions.pop(session_id, None)
        if handler:
            await handler.close()


@app.patch("/api/sessions/{session_id}/api/offer")
async def handle_webrtc_candidates(
    session_id: str,
    patch: SmallWebRTCPatchRequest,
) -> dict[str, str]:
    """Apply trickled ICE candidates to the session's peer connection."""
    handler = active_sessions.get(session_id)
    if handler is None:
        raise HTTPException(status_code=404, detail="Voice session expired. Start a new call.")
    await handler.handle_patch_request(patch)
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
    location_id: str | None = None,
    appointment_type_id: str | None = None,
) -> list[dict]:
    """Return open slots, optionally filtered by doctor, speciality, or date."""
    return await asyncio.to_thread(
        booking_store.get_availability,
        doctor=doctor,
        speciality=speciality,
        date=slot_date,
        location_id=location_id,
        appointment_type_id=appointment_type_id,
    )


@app.get("/api/appointments")
async def list_appointments() -> list[dict]:
    """List booked and cancelled appointments."""
    return await asyncio.to_thread(booking_store.list_appointments)


@app.post("/api/appointments/{appointment_id}/complete")
async def complete_appointment(appointment_id: UUID) -> dict:
    appointment = await asyncio.to_thread(
        booking_store.complete, str(appointment_id)
    )
    await event_broker.publish("appointment_completed", appointment)
    return appointment


@app.get("/api/locations")
async def list_locations() -> list[dict]:
    return await asyncio.to_thread(booking_store.list_locations)


@app.get("/api/specialties")
async def list_specialties() -> list[dict]:
    return await asyncio.to_thread(booking_store.list_specialties)


@app.get("/api/appointment-types")
async def list_appointment_types() -> list[dict]:
    return await asyncio.to_thread(booking_store.list_appointment_types)


@app.get("/api/calls")
async def list_calls(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[dict]:
    return await asyncio.to_thread(booking_store.list_calls, limit, offset)


@app.get("/api/calls/{call_id}")
async def get_call(call_id: str) -> dict:
    call = await asyncio.to_thread(booking_store.get_call, call_id)
    if call is None:
        raise HTTPException(status_code=404, detail="Call not found.")
    return call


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
