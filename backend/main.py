"""FastAPI endpoints for clinic data and the future voice call UI."""

from datetime import date

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from store import BookingStore

app = FastAPI(title="Voice Clinic API")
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


@app.get("/api/doctors")
async def list_doctors() -> list[dict]:
    """List doctors and their slots for the dashboard."""
    return booking_store.list_doctors()


@app.get("/api/availability")
async def get_availability(
    doctor: str | None = None,
    speciality: str | None = None,
    slot_date: date | None = Query(default=None, alias="date"),
) -> list[dict]:
    """Return open slots, optionally filtered by doctor, speciality, or date."""
    return booking_store.get_availability(
        doctor=doctor,
        speciality=speciality,
        date=slot_date,
    )


@app.get("/api/appointments")
async def list_appointments() -> list[dict]:
    """List booked and cancelled appointments."""
    return booking_store.list_appointments()


@app.exception_handler(ValueError)
async def invalid_request_handler(_request: Request, exc: ValueError) -> JSONResponse:
    """Translate invalid store inputs to a readable client error."""
    return JSONResponse(status_code=400, content={"detail": str(exc)})
