"""In-memory appointment state shared by the API and voice agent."""

from __future__ import annotations

import json
from datetime import date as Date, datetime, time, timedelta, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4


DATA_FILE = Path(__file__).parent / "data" / "doctors.json"
SLOT_TIMES = (time(9, 0), time(11, 0), time(14, 0), time(16, 0))


class BookingError(ValueError):
    """Base class for expected booking failures."""


class SlotUnavailableError(BookingError):
    """Raised when a requested slot does not exist or is already booked."""


class AppointmentNotFoundError(BookingError):
    """Raised when a caller has no active appointment to cancel."""


def normalize_phone(phone: str) -> str:
    """Keep digits only so common spoken/formatted number variants compare."""
    normalized = "".join(character for character in phone if character.isdigit())
    if not normalized:
        raise ValueError("Phone number must contain at least one digit.")
    return normalized


class BookingStore:
    """Small process-local store; state resets when the backend restarts."""

    def __init__(self, seed_file: Path = DATA_FILE) -> None:
        with seed_file.open(encoding="utf-8") as source:
            self._doctors = json.load(source)
        self._doctor_by_id = {doctor["id"]: doctor for doctor in self._doctors}
        self._slots = self._make_slots()
        self._appointments: dict[str, dict] = {}
        self._lock = RLock()

    def _make_slots(self) -> dict[str, dict]:
        """Generate slots for the next seven days so seed data stays current."""
        slots: dict[str, dict] = {}
        today = Date.today()
        for day_offset in range(7):
            slot_date = today + timedelta(days=day_offset)
            for doctor in self._doctors:
                for slot_time in SLOT_TIMES:
                    slot_id = f"{doctor['id']}-{slot_date:%Y%m%d}-{slot_time:%H%M}"
                    slots[slot_id] = {
                        "id": slot_id,
                        "doctor_id": doctor["id"],
                        "date": slot_date.isoformat(),
                        "time": slot_time.strftime("%H:%M"),
                        "booked": False,
                    }
        return slots

    def list_doctors(self) -> list[dict]:
        """Return each doctor with their slots, including booked state."""
        with self._lock:
            result = []
            for doctor in self._doctors:
                slots = [
                    dict(slot)
                    for slot in self._slots.values()
                    if slot["doctor_id"] == doctor["id"]
                ]
                result.append({**doctor, "slots": slots})
            return result

    def get_availability(
        self,
        doctor: str | None = None,
        date: Date | str | None = None,
        speciality: str | None = None,
    ) -> list[dict]:
        """Return open slots filtered case-insensitively by doctor/speciality."""
        if isinstance(date, str):
            try:
                date = Date.fromisoformat(date)
            except ValueError as error:
                raise ValueError("Date must use YYYY-MM-DD format.") from error

        doctor_query = doctor.strip().casefold() if doctor else None
        speciality_query = speciality.strip().casefold() if speciality else None
        with self._lock:
            result = []
            for slot in self._slots.values():
                if slot["booked"] or (date and slot["date"] != date.isoformat()):
                    continue
                slot_doctor = self._doctor_by_id[slot["doctor_id"]]
                if doctor_query and doctor_query not in slot_doctor["name"].casefold():
                    continue
                if speciality_query and speciality_query not in slot_doctor["speciality"].casefold():
                    continue
                result.append({**slot, "doctor_name": slot_doctor["name"], "speciality": slot_doctor["speciality"]})
            return result

    def book(self, slot_id: str, phone: str, name: str | None = None) -> dict:
        """Book an open slot, rejecting duplicate bookings atomically."""
        normalized_phone = normalize_phone(phone)
        with self._lock:
            slot = self._slots.get(slot_id)
            if slot is None or slot["booked"]:
                raise SlotUnavailableError("That appointment slot is no longer available.")

            slot["booked"] = True
            appointment = {
                "id": str(uuid4()),
                "doctor_id": slot["doctor_id"],
                "doctor_name": self._doctor_by_id[slot["doctor_id"]]["name"],
                "slot_id": slot_id,
                "date": slot["date"],
                "time": slot["time"],
                "phone": normalized_phone,
                "patient_name": name.strip() if name and name.strip() else None,
                "status": "booked",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            self._appointments[appointment["id"]] = appointment
            return dict(appointment)

    def cancel(self, phone: str) -> dict:
        """Cancel the caller's most recently created active appointment."""
        normalized_phone = normalize_phone(phone)
        with self._lock:
            active = [
                appointment
                for appointment in self._appointments.values()
                if appointment["phone"] == normalized_phone and appointment["status"] == "booked"
            ]
            if not active:
                raise AppointmentNotFoundError("No active appointment was found for that phone number.")

            appointment = max(active, key=lambda item: item["created_at"])
            appointment["status"] = "cancelled"
            self._slots[appointment["slot_id"]]["booked"] = False
            return dict(appointment)

    def list_appointments(self) -> list[dict]:
        """Return appointments in creation order, newest first."""
        with self._lock:
            return [
                dict(appointment)
                for appointment in sorted(
                    self._appointments.values(),
                    key=lambda item: item["created_at"],
                    reverse=True,
                )
            ]
