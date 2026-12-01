"""FastAPI endpoints for clinic data and browser voice sessions."""

import os
import json
import asyncio
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import aiohttp
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from loguru import logger
from pipecat.transports.daily.utils import (
    DailyMeetingTokenParams,
    DailyMeetingTokenProperties,
    DailyRESTHelper,
    DailyRoomParams,
    DailyRoomProperties,
)

load_dotenv(Path(__file__).parent / ".env")

from bot import run_bot
from events import EventBroker
from store import BookingStore

event_broker = EventBroker()
bot_tasks: set[asyncio.Task] = set()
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


async def _run_daily_bot(room_url: str, bot_token: str) -> None:
    """Run a bot in a Daily room, then remove the temporary room."""
    daily_api_key = os.getenv("DAILY_API_KEY", "").strip()
    try:
        await run_bot(room_url, bot_token, booking_store, event_broker)
    except Exception:
        logger.exception("Daily voice worker failed")
    finally:
        try:
            async with aiohttp.ClientSession() as session:
                helper = DailyRESTHelper(
                    daily_api_key=daily_api_key,
                    aiohttp_session=session,
                )
                await helper.delete_room_by_url(room_url)
        except Exception:
            logger.exception("Could not remove temporary Daily room")


@app.post("/api/start")
async def start_call() -> dict[str, str]:
    """Create a private Daily room and start its server-side clinic bot."""
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "").strip()
    if (
        not os.getenv("ELEVENLABS_API_KEY")
        or not os.getenv("GOOGLE_API_KEY")
        or not os.getenv("DAILY_API_KEY")
        or not voice_id
        or voice_id.startswith("your-")
    ):
        raise HTTPException(
            status_code=503,
            detail=(
                "Configure DAILY_API_KEY, ELEVENLABS_API_KEY, GOOGLE_API_KEY, and "
                "an eligible ELEVENLABS_VOICE_ID on the backend."
            ),
        )

    room_url: str | None = None
    try:
        async with aiohttp.ClientSession() as session:
            helper = DailyRESTHelper(
                daily_api_key=os.environ["DAILY_API_KEY"].strip(),
                aiohttp_session=session,
            )
            room = await helper.create_room(DailyRoomParams(
                privacy="private",
                properties=DailyRoomProperties(
                    exp=int(time.time()) + 3600,
                    max_participants=2,
                    enable_prejoin_ui=False,
                    eject_at_room_exp=True,
                ),
            ))
            room_url = room.url

            def token_params(
                user_name: str,
                start_audio_off: bool,
            ) -> DailyMeetingTokenParams:
                return DailyMeetingTokenParams(
                    properties=DailyMeetingTokenProperties(
                        user_name=user_name,
                        start_audio_off=start_audio_off,
                        start_video_off=True,
                        eject_at_token_exp=True,
                    )
                )

            bot_token = await helper.get_token(
                room.url,
                expiry_time=3600,
                owner=False,
                params=token_params("Kindred Clinic Assistant", False),
            )
            caller_token = await helper.get_token(
                room.url,
                expiry_time=3600,
                owner=False,
                params=token_params("Clinic caller", False),
            )
    except Exception as error:
        logger.exception("Could not create Daily call room")
        if room_url:
            try:
                async with aiohttp.ClientSession() as cleanup_session:
                    cleanup_helper = DailyRESTHelper(
                        daily_api_key=os.environ["DAILY_API_KEY"].strip(),
                        aiohttp_session=cleanup_session,
                    )
                    await cleanup_helper.delete_room_by_url(room_url)
            except Exception:
                logger.exception("Could not remove partially created Daily room")
        raise HTTPException(
            status_code=502,
            detail="Could not start a voice call. Please try again.",
        ) from error

    task = asyncio.create_task(_run_daily_bot(room.url, bot_token))
    bot_tasks.add(task)
    task.add_done_callback(bot_tasks.discard)
    return {"url": room.url, "token": caller_token}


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
