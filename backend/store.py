"""Supabase-backed appointment state shared by the API and voice agent."""

from __future__ import annotations

import json
import os
from uuid import uuid4
from datetime import date as Date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from supabase import Client, create_client


DATA_FILE = Path(__file__).parent / "data" / "doctors.json"
SLOT_TIMES = (time(9, 0), time(11, 0), time(14, 0), time(16, 0))
DEFAULT_CLINIC_TIMEZONE = "Asia/Kolkata"
SPECIALITY_ALIASES = {
    "dermatologist": "dermatology",
    "derm": "dermatology",
    "cardiologist": "cardiology",
    "orthopedist": "orthopedics",
    "orthopaedist": "orthopedics",
    "orthopedic": "orthopedics",
    "orthopaedic": "orthopedics",
    "orthopaedics": "orthopedics",
    "pediatrician": "pediatrics",
    "paediatrician": "pediatrics",
    "paediatrics": "pediatrics",
    "gp": "general medicine",
    "general practitioner": "general medicine",
    "general practice": "general medicine",
    "family doctor": "general medicine",
    "family medicine": "general medicine",
    "primary care": "general medicine",
}


class BookingError(ValueError):
    """Base class for expected booking failures."""


class SlotUnavailableError(BookingError):
    """Raised when a requested slot does not exist or is already booked."""


class AppointmentNotFoundError(BookingError):
    """Raised when a caller has no active appointment to cancel."""


class IdempotencyKeyReuseError(BookingError):
    """Raised when one request key is reused for different write arguments."""


class RescheduleUnavailableError(BookingError):
    """Raised when the requested replacement slot is unavailable."""


def normalize_phone(phone: str) -> str:
    """Keep digits only so common spoken/formatted number variants compare."""
    normalized = "".join(character for character in phone if character.isdigit())
    if not normalized:
        raise ValueError("Phone number must contain at least one digit.")
    return normalized


def normalize_speciality(speciality: str | None) -> str | None:
    """Map common spoken doctor titles and variants to clinic specialties."""
    if not speciality:
        return None
    normalized = " ".join(speciality.casefold().replace("-", " ").split())
    return SPECIALITY_ALIASES.get(normalized, normalized)


def clinic_now() -> datetime:
    """Use the clinic's timezone, not the deployment host's UTC date."""
    timezone_name = os.getenv("CLINIC_TIMEZONE", DEFAULT_CLINIC_TIMEZONE).strip()
    return datetime.now(ZoneInfo(timezone_name))


def _slot_is_future(slot: dict, now: datetime) -> bool:
    slot_date = Date.fromisoformat(str(slot["slot_date"]))
    if slot_date > now.date():
        return True
    if slot_date < now.date():
        return False
    slot_time = time.fromisoformat(str(slot["slot_time"]))
    return slot_time > now.time().replace(tzinfo=None)


class BookingStore:
    """Postgres-backed repository; slot updates are atomic database functions."""

    def __init__(self, seed_file: Path = DATA_FILE) -> None:
        with seed_file.open(encoding="utf-8") as source:
            self._doctors = json.load(source)
        self._client: Client | None = None

    def initialize(self) -> None:
        """Connect to Supabase and idempotently seed doctors and rolling slots."""
        url = os.getenv("SUPABASE_URL", "").strip()
        key = os.getenv("SUPABASE_SECRET_KEY", "").strip() or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        if not url or not key:
            raise RuntimeError(
                "Configure SUPABASE_URL and SUPABASE_SECRET_KEY in backend/.env. "
                "Use a backend-only secret/service-role key, never a publishable key."
            )

        self._client = create_client(url, key)
        self._client.table("doctors").upsert(self._doctors, on_conflict="id").execute()

        slots = []
        today = clinic_now().date()
        for day_offset in range(7):
            slot_date = today + timedelta(days=day_offset)
            for doctor in self._doctors:
                for slot_time in SLOT_TIMES:
                    slot_id = f"{doctor['id']}-{slot_date:%Y%m%d}-{slot_time:%H%M}"
                    slots.append({
                        "id": slot_id,
                        "doctor_id": doctor["id"],
                        "slot_date": slot_date.isoformat(),
                        "slot_time": slot_time.strftime("%H:%M:%S"),
                    })
        self._db().table("appointment_slots").upsert(
            slots, on_conflict="id", ignore_duplicates=True
        ).execute()

    def _db(self) -> Client:
        if self._client is None:
            raise RuntimeError("Supabase is not initialized; check backend startup logs.")
        return self._client

    @staticmethod
    def _slot_shape(slot: dict, doctor: dict | None = None) -> dict:
        result = {
            "id": slot["id"],
            "doctor_id": slot["doctor_id"],
            "date": str(slot["slot_date"]),
            "time": str(slot["slot_time"])[:5],
            "booked": slot["booked"],
        }
        if doctor:
            result.update(doctor_name=doctor["name"], speciality=doctor["speciality"])
        return result

    def list_doctors(self) -> list[dict]:
        now = clinic_now()
        doctors = self._db().table("doctors").select("*").order("name").execute().data
        slots = (
            self._db().table("appointment_slots").select("*")
            .gte("slot_date", now.date().isoformat())
            .order("slot_date").order("slot_time").execute().data
        )
        slots_by_doctor: dict[str, list[dict]] = {}
        for slot in slots:
            if not _slot_is_future(slot, now):
                continue
            slots_by_doctor.setdefault(slot["doctor_id"], []).append(self._slot_shape(slot))
        return [{**doctor, "slots": slots_by_doctor.get(doctor["id"], [])} for doctor in doctors]

    def get_availability(
        self,
        doctor: str | None = None,
        date: Date | str | None = None,
        speciality: str | None = None,
    ) -> list[dict]:
        if isinstance(date, str):
            try:
                date = Date.fromisoformat(date)
            except ValueError as error:
                raise ValueError("Date must use YYYY-MM-DD format.") from error

        now = clinic_now()
        if date and date < now.date():
            return []

        doctors = self._db().table("doctors").select("*").execute().data
        doctor_by_id = {item["id"]: item for item in doctors}
        query = (
            self._db().table("appointment_slots").select("*")
            .eq("booked", False)
            .gte("slot_date", now.date().isoformat())
        )
        if date:
            query = query.eq("slot_date", date.isoformat())
        slots = query.order("slot_date").order("slot_time").execute().data
        doctor_query = doctor.strip().casefold() if doctor else None
        speciality_query = normalize_speciality(speciality)
        result = []
        for slot in slots:
            if not _slot_is_future(slot, now):
                continue
            doctor_data = doctor_by_id.get(slot["doctor_id"])
            if not doctor_data:
                continue
            if doctor_query and doctor_query not in doctor_data["name"].casefold():
                continue
            doctor_speciality = normalize_speciality(doctor_data["speciality"])
            if speciality_query and speciality_query not in doctor_speciality:
                continue
            result.append(self._slot_shape(slot, doctor_data))
        return result

    def book(
        self,
        slot_id: str,
        phone: str,
        name: str | None = None,
        *,
        idempotency_key: str | None = None,
    ) -> dict:
        normalized_phone = normalize_phone(phone)
        request_id = self._request_id(idempotency_key)
        try:
            response = self._db().rpc("book_appointment", {
                "p_slot_id": slot_id,
                "p_phone": normalized_phone,
                "p_patient_name": name.strip() if name and name.strip() else None,
                "p_request_id": request_id,
            }).execute()
        except Exception as error:
            if "SLOT_UNAVAILABLE" in str(error):
                raise SlotUnavailableError("That appointment slot is no longer available.") from error
            if "IDEMPOTENCY_KEY_REUSED" in str(error):
                raise IdempotencyKeyReuseError(
                    "That booking request key was already used with different details."
                ) from error
            raise
        return response.data

    def cancel(self, phone: str, *, idempotency_key: str | None = None) -> dict:
        normalized_phone = normalize_phone(phone)
        request_id = self._request_id(idempotency_key)
        try:
            response = self._db().rpc("cancel_appointment", {
                "p_phone": normalized_phone,
                "p_request_id": request_id,
            }).execute()
        except Exception as error:
            if "APPOINTMENT_NOT_FOUND" in str(error):
                raise AppointmentNotFoundError(
                    "No active appointment was found for that phone number."
                ) from error
            if "IDEMPOTENCY_KEY_REUSED" in str(error):
                raise IdempotencyKeyReuseError(
                    "That cancellation request key was already used with different details."
                ) from error
            raise
        return response.data

    def reschedule(
        self,
        phone: str,
        new_slot_id: str,
        *,
        idempotency_key: str | None = None,
    ) -> dict:
        normalized_phone = normalize_phone(phone)
        request_id = self._request_id(idempotency_key)
        try:
            response = self._db().rpc("reschedule_appointment", {
                "p_phone": normalized_phone,
                "p_new_slot_id": new_slot_id,
                "p_request_id": request_id,
            }).execute()
        except Exception as error:
            if "RESCHEDULE_SLOT_UNAVAILABLE" in str(error):
                raise RescheduleUnavailableError(
                    "That replacement appointment slot is no longer available."
                ) from error
            if "APPOINTMENT_NOT_FOUND" in str(error):
                raise AppointmentNotFoundError(
                    "No active appointment was found for that phone number."
                ) from error
            if "IDEMPOTENCY_KEY_REUSED" in str(error):
                raise IdempotencyKeyReuseError(
                    "That rescheduling request key was already used with different details."
                ) from error
            raise
        return response.data

    @staticmethod
    def _request_id(idempotency_key: str | None) -> str:
        """Use a caller-stable key, keeping legacy direct store calls compatible."""
        request_id = idempotency_key.strip() if idempotency_key else uuid4().hex
        if not request_id or len(request_id) > 200:
            raise ValueError("Idempotency key must contain between 1 and 200 characters.")
        return request_id

    def list_appointments(self) -> list[dict]:
        appointments = self._db().table("appointments").select("*").order(
            "created_at", desc=True
        ).execute().data
        if not appointments:
            return []
        slots = self._db().table("appointment_slots").select("*").execute().data
        doctors = self._db().table("doctors").select("*").execute().data
        slot_by_id = {slot["id"]: slot for slot in slots}
        doctor_by_id = {doctor["id"]: doctor for doctor in doctors}
        result = []
        for appointment in appointments:
            slot = slot_by_id.get(appointment["slot_id"])
            doctor = doctor_by_id.get(slot["doctor_id"]) if slot else None
            result.append({
                **appointment,
                "doctor_id": slot["doctor_id"] if slot else None,
                "doctor_name": doctor["name"] if doctor else "Unknown doctor",
                "date": str(slot["slot_date"]) if slot else None,
                "time": str(slot["slot_time"])[:5] if slot else None,
            })
        return result
