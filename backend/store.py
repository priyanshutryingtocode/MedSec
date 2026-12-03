"""Supabase-backed appointment state shared by the API and voice agent."""

from __future__ import annotations

import json
import os
from uuid import uuid4
from datetime import date as Date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from supabase import Client, create_client


DATA_FILE = Path(__file__).parent / "data" / "doctors.json"
DEFAULT_SLOT_WINDOWS = ((time(9, 0), time(10, 0)), (time(11, 0), time(12, 0)), (time(14, 0), time(15, 0)), (time(16, 0), time(17, 0)))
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
    "general physician": "general medicine",
    "general doctor": "general medicine",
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


class AppointmentNotCompletableError(BookingError):
    """Raised when an appointment is not eligible to be marked complete."""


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

        specialties = {
            normalize_speciality(doctor["speciality"]): doctor["speciality"].strip().title()
            for doctor in self._doctors
        }
        self._db().table("specialties").upsert(
            [{"id": code.replace(" ", "-"), "name": name} for code, name in specialties.items()],
            on_conflict="id",
        ).execute()
        self._db().table("doctor_specialties").upsert(
            [
                {
                    "doctor_id": doctor["id"],
                    "specialty_id": normalize_speciality(doctor["speciality"]).replace(" ", "-"),
                }
                for doctor in self._doctors
            ],
            on_conflict="doctor_id,specialty_id",
        ).execute()
        self._db().table("doctor_locations").upsert(
            [
                {"doctor_id": doctor["id"], "location_id": "kindred-main", "is_primary": True}
                for doctor in self._doctors
            ],
            on_conflict="doctor_id,location_id",
        ).execute()

        self._ensure_default_availability_rules()
        self._materialize_slots(days=7)

    def _ensure_default_availability_rules(self) -> None:
        """Seed weekday schedule windows for demo doctors without configured rules."""
        rows = self._db().table("availability_rules").select("doctor_id").eq(
            "active", True
        ).execute().data
        configured_doctors = {row["doctor_id"] for row in rows}
        missing_doctors = [
            doctor for doctor in self._doctors if doctor["id"] not in configured_doctors
        ]
        if not missing_doctors:
            return

        today = clinic_now().date().isoformat()
        defaults = [
            {
                "doctor_id": doctor["id"],
                "location_id": "kindred-main",
                "appointment_type_id": "standard-visit",
                "day_of_week": day_of_week,
                "starts_at": starts_at.strftime("%H:%M:%S"),
                "ends_at": ends_at.strftime("%H:%M:%S"),
                "slot_interval_minutes": 120,
                "valid_from": today,
            }
            for doctor in missing_doctors
            for day_of_week in range(1, 6)
            for starts_at, ends_at in DEFAULT_SLOT_WINDOWS
        ]
        self._db().table("availability_rules").insert(defaults).execute()

    def _materialize_slots(self, days: int) -> None:
        """Create concrete, lockable slot rows from active rules and exceptions."""
        today = clinic_now().date()
        through = today + timedelta(days=days)
        rules = self._db().table("availability_rules").select("*").eq(
            "active", True
        ).lte("valid_from", through.isoformat()).execute().data
        types = self._db().table("appointment_types").select(
            "id,duration_minutes"
        ).eq("active", True).execute().data
        duration_by_type = {row["id"]: int(row["duration_minutes"]) for row in types}
        exceptions = self._db().table("availability_exceptions").select("*").gte(
            "exception_date", today.isoformat()
        ).lte("exception_date", through.isoformat()).execute().data
        exceptions_by_date: dict[str, list[dict]] = {}
        for exception in exceptions:
            exceptions_by_date.setdefault(exception["exception_date"], []).append(exception)

        slots_by_id = {}
        doctor_locations = self._db().table("doctor_locations").select(
            "doctor_id,location_id"
        ).execute().data
        for day_offset in range(days + 1):
            slot_date = today + timedelta(days=day_offset)
            # PostgreSQL DOW uses Sunday=0; Python weekday uses Monday=0.
            day_of_week = (slot_date.weekday() + 1) % 7
            day_exceptions = exceptions_by_date.get(slot_date.isoformat(), [])
            for rule in rules:
                if int(rule["day_of_week"]) != day_of_week:
                    continue
                if rule["valid_until"] and rule["valid_until"] < slot_date.isoformat():
                    continue
                duration = duration_by_type.get(rule["appointment_type_id"])
                if not duration:
                    continue
                start = time.fromisoformat(str(rule["starts_at"]))
                end = time.fromisoformat(str(rule["ends_at"]))
                interval = timedelta(minutes=int(rule["slot_interval_minutes"]))
                duration_delta = timedelta(minutes=duration)
                candidate = datetime.combine(slot_date, start)
                end_at = datetime.combine(slot_date, end)
                while candidate + duration_delta <= end_at:
                    slot_time = candidate.time()
                    is_closed = any(
                        exception["is_closed"]
                        and (exception["doctor_id"] is None or exception["doctor_id"] == rule["doctor_id"])
                        and (exception["location_id"] is None or exception["location_id"] == rule["location_id"])
                        and (
                            exception["starts_at"] is None
                            or (
                                candidate < datetime.combine(slot_date, time.fromisoformat(str(exception["ends_at"])))
                                and candidate + duration_delta > datetime.combine(slot_date, time.fromisoformat(str(exception["starts_at"])))
                            )
                        )
                        for exception in day_exceptions
                    )
                    if not is_closed:
                        slot_id = f"{rule['doctor_id']}-{slot_date:%Y%m%d}-{slot_time:%H%M}"
                        slots_by_id[slot_id] = {
                            "id": slot_id,
                            "doctor_id": rule["doctor_id"],
                            "location_id": rule["location_id"],
                            "appointment_type_id": rule["appointment_type_id"],
                            "slot_date": slot_date.isoformat(),
                            "slot_time": slot_time.strftime("%H:%M:%S"),
                        }
                    candidate += interval
            # A non-closed exception adds a one-off open window. The slot type
            # defaults to the standard visit because exceptions are schedule
            # adjustments, not appointment-type definitions.
            for exception in day_exceptions:
                if exception["is_closed"] or exception["starts_at"] is None:
                    continue
                exception_location = exception["location_id"] or "kindred-main"
                duration = duration_by_type.get("standard-visit")
                if not duration:
                    continue
                doctor_ids = (
                    [exception["doctor_id"]]
                    if exception["doctor_id"]
                    else [
                        row["doctor_id"] for row in doctor_locations
                        if row["location_id"] == exception_location
                    ]
                )
                start = datetime.combine(
                    slot_date, time.fromisoformat(str(exception["starts_at"]))
                )
                end = datetime.combine(
                    slot_date, time.fromisoformat(str(exception["ends_at"]))
                )
                duration_delta = timedelta(minutes=duration)
                candidate = start
                while candidate + duration_delta <= end:
                    slot_time = candidate.time()
                    for doctor_id in doctor_ids:
                        blocked = any(
                            closure["is_closed"]
                            and (closure["doctor_id"] is None or closure["doctor_id"] == doctor_id)
                            and (closure["location_id"] is None or closure["location_id"] == exception_location)
                            and (
                                closure["starts_at"] is None
                                or (
                                    candidate < datetime.combine(slot_date, time.fromisoformat(str(closure["ends_at"])))
                                    and candidate + duration_delta > datetime.combine(slot_date, time.fromisoformat(str(closure["starts_at"])))
                                )
                            )
                            for closure in day_exceptions
                        )
                        if not blocked:
                            slot_id = f"{doctor_id}-{slot_date:%Y%m%d}-{slot_time:%H%M}"
                            slots_by_id[slot_id] = {
                                "id": slot_id,
                                "doctor_id": doctor_id,
                                "location_id": exception_location,
                                "appointment_type_id": "standard-visit",
                                "slot_date": slot_date.isoformat(),
                                "slot_time": slot_time.strftime("%H:%M:%S"),
                            }
                    candidate += duration_delta
        if slots_by_id:
            self._db().table("appointment_slots").upsert(
                list(slots_by_id.values()), on_conflict="id", ignore_duplicates=True
            ).execute()

    def _schedule_data(self, start: Date, end: Date) -> tuple[list[dict], list[dict], dict[str, int]]:
        rules = self._db().table("availability_rules").select("*").eq(
            "active", True
        ).lte("valid_from", end.isoformat()).execute().data
        exceptions = self._db().table("availability_exceptions").select("*").gte(
            "exception_date", start.isoformat()
        ).lte("exception_date", end.isoformat()).execute().data
        types = self._db().table("appointment_types").select(
            "id,duration_minutes"
        ).eq("active", True).execute().data
        return rules, exceptions, {row["id"]: int(row["duration_minutes"]) for row in types}

    @staticmethod
    def _slot_matches_schedule(
        slot: dict,
        rules: list[dict],
        exceptions: list[dict],
        duration_by_type: dict[str, int],
    ) -> bool:
        slot_date = Date.fromisoformat(str(slot["slot_date"]))
        slot_time = time.fromisoformat(str(slot["slot_time"]))
        slot_datetime = datetime.combine(slot_date, slot_time)
        duration = duration_by_type.get(slot.get("appointment_type_id", "standard-visit"))
        if not duration:
            return False
        day_of_week = (slot_date.weekday() + 1) % 7
        scheduled = any(
            rule["doctor_id"] == slot["doctor_id"]
            and rule["location_id"] == slot.get("location_id", "kindred-main")
            and rule["appointment_type_id"] == slot.get("appointment_type_id", "standard-visit")
            and int(rule["day_of_week"]) == day_of_week
            and rule["valid_from"] <= slot_date.isoformat()
            and (rule["valid_until"] is None or rule["valid_until"] >= slot_date.isoformat())
            and time.fromisoformat(str(rule["starts_at"])) <= slot_time
            and slot_datetime + timedelta(minutes=duration)
                <= datetime.combine(slot_date, time.fromisoformat(str(rule["ends_at"])))
            for rule in rules
        )
        if not scheduled:
            scheduled = any(
                not exception["is_closed"]
                and exception["exception_date"] == slot_date.isoformat()
                and (exception["doctor_id"] is None or exception["doctor_id"] == slot["doctor_id"])
                and (exception["location_id"] is None or exception["location_id"] == slot.get("location_id", "kindred-main"))
                and exception["starts_at"] is not None
                and time.fromisoformat(str(exception["starts_at"])) <= slot_time
                and slot_datetime + timedelta(minutes=duration)
                    <= datetime.combine(slot_date, time.fromisoformat(str(exception["ends_at"])))
                for exception in exceptions
            )
            if not scheduled:
                return False
        return not any(
            exception["is_closed"]
            and exception["exception_date"] == slot_date.isoformat()
            and (exception["doctor_id"] is None or exception["doctor_id"] == slot["doctor_id"])
            and (exception["location_id"] is None or exception["location_id"] == slot.get("location_id", "kindred-main"))
            and (
                exception["starts_at"] is None
                or (
                    slot_datetime < datetime.combine(slot_date, time.fromisoformat(str(exception["ends_at"])))
                    and slot_datetime + timedelta(minutes=duration)
                        > datetime.combine(slot_date, time.fromisoformat(str(exception["starts_at"])))
                )
            )
            for exception in exceptions
        )

    def _db(self) -> Client:
        if self._client is None:
            raise RuntimeError("Supabase is not initialized; check backend startup logs.")
        return self._client

    @staticmethod
    def _slot_shape(
        slot: dict,
        doctor: dict | None = None,
        location: dict | None = None,
        appointment_type: dict | None = None,
    ) -> dict:
        result = {
            "id": slot["id"],
            "doctor_id": slot["doctor_id"],
            "date": str(slot["slot_date"]),
            "time": str(slot["slot_time"])[:5],
            "booked": slot["booked"],
            "location_id": slot.get("location_id", "kindred-main"),
            "appointment_type_id": slot.get("appointment_type_id", "standard-visit"),
        }
        if doctor:
            result.update(doctor_name=doctor["name"], speciality=doctor["speciality"])
        if location:
            result["location"] = {
                "id": location["id"],
                "name": location["name"],
                "timezone": location["timezone"],
            }
        if appointment_type:
            result["appointment_type"] = appointment_type["name"]
            result["duration_minutes"] = appointment_type["duration_minutes"]
        return result

    def list_doctors(self) -> list[dict]:
        now = clinic_now()
        doctors = self._db().table("doctors").select("*").order("name").execute().data
        doctor_specialties = self._db().table("doctor_specialties").select(
            "doctor_id,specialty_id"
        ).execute().data
        specialty_rows = self._db().table("specialties").select("id,name").execute().data
        specialty_names = {row["id"]: row["name"] for row in specialty_rows}
        specialties_by_doctor: dict[str, list[str]] = {}
        for relation in doctor_specialties:
            name = specialty_names.get(relation["specialty_id"])
            if name:
                specialties_by_doctor.setdefault(relation["doctor_id"], []).append(name)
        doctor_locations = self._db().table("doctor_locations").select(
            "doctor_id,location_id,is_primary"
        ).execute().data
        location_rows = self._db().table("locations").select("*").execute().data
        location_by_id = {row["id"]: row for row in location_rows}
        appointment_types = self._db().table("appointment_types").select("*").execute().data
        appointment_type_by_id = {row["id"]: row for row in appointment_types}
        locations_by_doctor: dict[str, list[dict]] = {}
        for relation in doctor_locations:
            location = location_by_id.get(relation["location_id"])
            if location and location["active"]:
                locations_by_doctor.setdefault(relation["doctor_id"], []).append({
                    "id": location["id"],
                    "name": location["name"],
                    "timezone": location["timezone"],
                    "is_primary": relation["is_primary"],
                })
        slots = (
            self._db().table("appointment_slots").select("*")
            .gte("slot_date", now.date().isoformat())
            .order("slot_date").order("slot_time").execute().data
        )
        rules, exceptions, duration_by_type = self._schedule_data(
            now.date(), now.date() + timedelta(days=7)
        )
        slots_by_doctor: dict[str, list[dict]] = {}
        for slot in slots:
            if not _slot_is_future(slot, now):
                continue
            if not slot["booked"] and not self._slot_matches_schedule(
                slot, rules, exceptions, duration_by_type
            ):
                continue
            slots_by_doctor.setdefault(slot["doctor_id"], []).append(self._slot_shape(
                slot,
                location=location_by_id.get(slot.get("location_id", "kindred-main")),
                appointment_type=appointment_type_by_id.get(
                    slot.get("appointment_type_id", "standard-visit")
                ),
            ))
        return [
            {
                **doctor,
                "specialties": specialties_by_doctor.get(doctor["id"], [doctor["speciality"]]),
                "locations": locations_by_doctor.get(doctor["id"], []),
                "slots": slots_by_doctor.get(doctor["id"], []),
            }
            for doctor in doctors
        ]

    def get_availability(
        self,
        doctor: str | None = None,
        date: Date | str | None = None,
        speciality: str | None = None,
        location_id: str | None = None,
        appointment_type_id: str | None = None,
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
        location_rows = self._db().table("locations").select("*").execute().data
        location_by_id = {row["id"]: row for row in location_rows}
        appointment_types = self._db().table("appointment_types").select("*").execute().data
        appointment_type_by_id = {row["id"]: row for row in appointment_types}
        query = (
            self._db().table("appointment_slots").select("*")
            .eq("booked", False)
            .gte("slot_date", now.date().isoformat())
        )
        if date:
            query = query.eq("slot_date", date.isoformat())
        if location_id:
            query = query.eq("location_id", location_id)
        if appointment_type_id:
            query = query.eq("appointment_type_id", appointment_type_id)
        slots = query.order("slot_date").order("slot_time").execute().data
        schedule_end = date or now.date() + timedelta(days=7)
        rules, exceptions, duration_by_type = self._schedule_data(now.date(), schedule_end)
        doctor_query = doctor.strip().casefold() if doctor else None
        speciality_query = normalize_speciality(speciality)
        result = []
        for slot in slots:
            if not _slot_is_future(slot, now):
                continue
            if not self._slot_matches_schedule(slot, rules, exceptions, duration_by_type):
                continue
            doctor_data = doctor_by_id.get(slot["doctor_id"])
            if not doctor_data:
                continue
            if doctor_query and doctor_query not in doctor_data["name"].casefold():
                continue
            doctor_speciality = normalize_speciality(doctor_data["speciality"])
            if speciality_query and speciality_query not in doctor_speciality:
                continue
            result.append(self._slot_shape(
                slot,
                doctor_data,
                location_by_id.get(slot.get("location_id", "kindred-main")),
                appointment_type_by_id.get(slot.get("appointment_type_id", "standard-visit")),
            ))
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

    def complete(self, appointment_id: str) -> dict:
        try:
            response = self._db().rpc(
                "complete_appointment",
                {"p_appointment_id": appointment_id},
            ).execute()
        except Exception as error:
            error_message = str(error)
            if "APPOINTMENT_NOT_FOUND" in error_message:
                raise AppointmentNotFoundError("Appointment was not found.") from error
            if "APPOINTMENT_NOT_PAST" in error_message:
                raise AppointmentNotCompletableError(
                    "An appointment can be completed after its scheduled end time."
                ) from error
            if "APPOINTMENT_NOT_ACTIVE" in error_message:
                raise AppointmentNotCompletableError(
                    "Only booked appointments can be marked completed."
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
                "speciality": doctor["speciality"] if doctor else None,
                "date": str(slot["slot_date"]) if slot else None,
                "time": str(slot["slot_time"])[:5] if slot else None,
                "location_id": slot.get("location_id") if slot else None,
                "appointment_type_id": slot.get("appointment_type_id") if slot else None,
            })
        return result

    def list_locations(self) -> list[dict]:
        return self._db().table("locations").select("*").eq(
            "active", True
        ).order("name").execute().data

    def list_specialties(self) -> list[dict]:
        return self._db().table("specialties").select("*").eq(
            "active", True
        ).order("name").execute().data

    def list_appointment_types(self) -> list[dict]:
        return self._db().table("appointment_types").select("*").eq(
            "active", True
        ).order("name").execute().data

    def start_call(self, call_id: str) -> None:
        self._db().table("call_sessions").upsert(
            {"id": call_id, "status": "in_progress"}, on_conflict="id", ignore_duplicates=True
        ).execute()
        self._db().table("call_summaries").upsert(
            {
                "call_id": call_id,
                "outcome": "none",
                "summary": "",
                "issues": [],
                "analysis_status": "pending",
            },
            on_conflict="call_id",
            ignore_duplicates=True,
        ).execute()

    def finish_call(
        self,
        call_id: str,
        *,
        status: str = "completed",
        end_reason: str | None = None,
    ) -> None:
        self._db().table("call_sessions").update({
            "ended_at": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "end_reason": end_reason,
        }).eq("id", call_id).execute()

    def record_call_action(
        self,
        call_id: str,
        action: str,
        *,
        succeeded: bool,
        appointment_id: str | None = None,
    ) -> None:
        self._db().table("call_actions").insert({
            "call_id": call_id,
            "action": action,
            "succeeded": succeeded,
            "appointment_id": appointment_id,
        }).execute()

    def save_call_summary(self, call_id: str, summary: dict) -> None:
        self._db().table("call_summaries").upsert(
            {
                "call_id": call_id,
                "analysis_status": "complete",
                "analyzed_at": datetime.now(timezone.utc).isoformat(),
                **summary,
            },
            on_conflict="call_id",
        ).execute()

    def list_calls(self, limit: int = 50, offset: int = 0) -> list[dict]:
        calls = self._db().table("call_sessions").select("*").order(
            "started_at", desc=True
        ).range(offset, offset + limit - 1).execute().data
        if not calls:
            return []
        call_ids = [row["id"] for row in calls]
        summaries = self._db().table("call_summaries").select("*").in_(
            "call_id", call_ids
        ).execute().data
        actions = self._db().table("call_actions").select(
            "call_id,action,succeeded,appointment_id,created_at"
        ).in_("call_id", call_ids).order("created_at").execute().data
        summary_by_call = {row["call_id"]: row for row in summaries}
        actions_by_call: dict[str, list[dict]] = {}
        for action in actions:
            actions_by_call.setdefault(action["call_id"], []).append(action)
        return [
            {
                **call,
                "summary": summary_by_call.get(call["id"]),
                "actions": actions_by_call.get(call["id"], []),
            }
            for call in calls
        ]

    def get_call(self, call_id: str) -> dict | None:
        result = self._db().table("call_sessions").select("*").eq(
            "id", call_id
        ).limit(1).execute().data
        if not result:
            return None
        summary = self._db().table("call_summaries").select("*").eq(
            "call_id", call_id
        ).limit(1).execute().data
        actions = self._db().table("call_actions").select(
            "call_id,action,succeeded,appointment_id,created_at"
        ).eq("call_id", call_id).order("created_at").execute().data
        return {
            **result[0],
            "summary": summary[0] if summary else None,
            "actions": actions,
        }
