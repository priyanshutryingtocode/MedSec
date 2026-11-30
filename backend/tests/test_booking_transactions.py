"""Integration checks for slot concurrency and booking write idempotency.

These tests require a dedicated Supabase test project with both SQL migrations
applied. They refuse to run against the app's normal SUPABASE_URL.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from supabase import create_client


BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR / ".env")


@pytest.fixture
def isolated_clinic():
    url = os.getenv("TEST_SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("TEST_SUPABASE_SECRET_KEY", "").strip()
    if not url or not key:
        pytest.skip("Set TEST_SUPABASE_URL and TEST_SUPABASE_SECRET_KEY for isolated DB tests.")

    app_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    if app_url and url.casefold() == app_url.casefold():
        pytest.fail("Refusing to run write/concurrency tests against the app's live Supabase project.")

    prefix = f"p1-test-{uuid4().hex}"
    doctor_id = f"{prefix}-doctor"
    slot_ids = [f"{prefix}-slot-{index}" for index in range(8)]
    phone = str(1_000_000_000 + int(uuid4().hex[:8], 16) % 9_000_000_000)
    client = create_client(url, key)

    try:
        client.table("doctors").insert({
            "id": doctor_id,
            "name": "Phase One Test Clinician",
            "speciality": "General Medicine",
        }).execute()
        client.table("appointment_slots").insert([
            {
                "id": slot_id,
                "doctor_id": doctor_id,
                "slot_date": (date.today() + timedelta(days=1)).isoformat(),
                "slot_time": f"{9 + index:02d}:00:00",
                "booked": False,
            }
            for index, slot_id in enumerate(slot_ids)
        ]).execute()
        yield {
            "url": url,
            "key": key,
            "client": client,
            "prefix": prefix,
            "slot_ids": slot_ids,
            "phone": phone,
        }
    finally:
        # Request rows reference appointments and are removed first for clarity.
        cleanup_steps = (
            lambda: client.table("appointment_operation_requests").delete().like(
                "request_id", f"{prefix}:%"
            ).execute(),
            lambda: client.table("appointments").delete().in_("slot_id", slot_ids).execute(),
            lambda: client.table("appointment_slots").delete().in_("id", slot_ids).execute(),
            lambda: client.table("doctors").delete().eq("id", doctor_id).execute(),
        )
        for cleanup in cleanup_steps:
            try:
                cleanup()
            except Exception:
                # Continue cleaning later entities if a table or function was missing.
                pass


def _book(db: dict, slot_id: str, phone: str, request_id: str, name: str = "Test Patient"):
    return create_client(db["url"], db["key"]).rpc("book_appointment", {
        "p_slot_id": slot_id,
        "p_phone": phone,
        "p_patient_name": name,
        "p_request_id": request_id,
    }).execute().data


def _cancel(db: dict, phone: str, request_id: str):
    return create_client(db["url"], db["key"]).rpc("cancel_appointment", {
        "p_phone": phone,
        "p_request_id": request_id,
    }).execute().data


def test_concurrent_booking_has_exactly_one_winner(isolated_clinic):
    db = isolated_clinic
    slot_id = db["slot_ids"][0]

    def attempt(index: int):
        try:
            return ("booked", _book(
                db, slot_id, db["phone"], f"{db['prefix']}:race:{index}"
            ))
        except Exception as error:
            if "SLOT_UNAVAILABLE" in str(error):
                return ("unavailable", None)
            raise

    with ThreadPoolExecutor(max_workers=12) as pool:
        outcomes = list(pool.map(attempt, range(12)))

    assert sum(result == "booked" for result, _ in outcomes) == 1
    assert sum(result == "unavailable" for result, _ in outcomes) == 11
    active = db["client"].table("appointments").select("id").eq(
        "slot_id", slot_id
    ).eq("status", "booked").execute().data
    assert len(active) == 1


def test_replayed_booking_returns_same_appointment(isolated_clinic):
    db = isolated_clinic
    slot_id = db["slot_ids"][0]
    request_id = f"{db['prefix']}:same-book"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda _: _book(db, slot_id, db["phone"], request_id), range(2)
        ))

    assert results[0]["id"] == results[1]["id"]
    active = db["client"].table("appointments").select("id").eq(
        "slot_id", slot_id
    ).eq("status", "booked").execute().data
    assert len(active) == 1

    with pytest.raises(Exception, match="IDEMPOTENCY_KEY_REUSED"):
        _book(db, db["slot_ids"][1], db["phone"], request_id)


def test_replayed_cancellation_does_not_cancel_next_appointment(isolated_clinic):
    db = isolated_clinic
    first = _book(db, db["slot_ids"][0], db["phone"], f"{db['prefix']}:book:1")
    second = _book(db, db["slot_ids"][1], db["phone"], f"{db['prefix']}:book:2")
    cancel_id = f"{db['prefix']}:cancel:1"

    cancelled = _cancel(db, db["phone"], cancel_id)
    replayed = _cancel(db, db["phone"], cancel_id)
    assert cancelled["id"] == replayed["id"]
    assert cancelled["id"] in {first["id"], second["id"]}

    active = db["client"].table("appointments").select("id").eq(
        "phone", db["phone"]
    ).eq("status", "booked").execute().data
    assert len(active) == 1
    assert active[0]["id"] in {first["id"], second["id"]} - {cancelled["id"]}

    # A new request ID is a new intent and may cancel the remaining appointment.
    next_cancel = _cancel(db, db["phone"], f"{db['prefix']}:cancel:2")
    assert next_cancel["id"] == active[0]["id"]
