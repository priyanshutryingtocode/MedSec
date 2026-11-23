# Plan: Voice Doctor Appointment Booking System

Build a voice agent (Pipecat) that checks availability, books and cancels appointments, plus a web dashboard to run the call and watch it live.

> **Instructions for the agent:** Work through the phases in order. Finish and verify each phase before starting the next. Pipecat's API changes between versions, so check the installed version's docs/examples before writing service or transport code. Keep code simple and commented. I must be able to explain every part.

---

## 1. Stack

| Layer | Choice |
|---|---|
| Voice framework | Pipecat (Python) |
| STT | ElevenLabs STT |
| TTS | ElevenLabs TTS |
| LLM | Google Gemini (free quota) via Pipecat's Google service |
| VAD | Silero VAD (bonus, but cheap to add, so include it) |
| Transport | SmallWebRTC (no third-party account needed) |
| Backend API | FastAPI (serves WebRTC offer endpoint and REST for the dashboard) |
| Data | In-memory Python + JSON seed file (SQLite only if time allows) |
| Frontend | React + Vite + Tailwind, Pipecat JS client for the call |

Env vars (`.env`, never commit): `ELEVENLABS_API_KEY`, `GOOGLE_API_KEY`.

---

## 2. Architecture

```
Browser (mic) --WebRTC--> Pipecat pipeline
   transport.input -> STT -> user context aggregator -> LLM(+tools)
   -> TTS -> transport.output -> assistant context aggregator
                      |
                      v
              Booking service (shared state)
                      ^
Dashboard --REST/SSE--+   (doctors, slots, appointments)
```

- One shared `BookingStore` is used by both the tool handlers and the REST API, so the dashboard always shows real state.
- Transcripts reach the frontend through Pipecat's RTVI events (user and bot transcripts).
- Appointment changes reach the dashboard through SSE (or 2s polling as a fallback).

---

## 3. Project Structure

```
voice-clinic/
  plan.md
  backend/
    .env
    requirements.txt
    main.py            # FastAPI app: WebRTC endpoint + REST + SSE
    bot.py             # Pipecat pipeline, tools, system prompt
    store.py           # BookingStore: doctors, slots, appointments
    data/doctors.json  # mock seed data
  frontend/
    (Vite React app)
```

---

## 4. Data Model

- **Doctor:** `id`, `name`, `speciality`
- **Slot:** `id`, `doctor_id`, `date` (YYYY-MM-DD), `time` (HH:MM), `booked` (bool)
- **Appointment:** `id`, `doctor_id`, `slot_id`, `phone` (normalized digits), `patient_name` (optional), `status` (`booked` / `cancelled`), `created_at`

Seed: 4 to 5 doctors across different specialities, slots over the next 5 to 7 days (generated relative to today so the demo never goes stale).

Store methods: `list_doctors()`, `get_availability(doctor=None, date=None, speciality=None)`, `book(slot_id, phone, name=None)`, `cancel(phone)`, `list_appointments()`.

Rules to enforce in the store:
- Normalize phone numbers (strip spaces, dashes, "+").
- Cannot book a slot that is already taken.
- Cancel finds the caller's active appointment by phone and frees the slot.
- Return clear errors (slot taken, no appointment found) so the LLM can explain them.

---

## 5. Voice Agent (Part A)

### Pipeline
`transport.input() -> STT -> context_aggregator.user() -> LLM -> TTS -> transport.output() -> context_aggregator.assistant()`

Add Silero VAD to the transport params and enable interruptions so the caller can cut the agent off.

### Tools (registered with the LLM, function calling)
1. `check_doctor_availability(doctor_name?, speciality?, date?)` returns the open slots (with slot ids) and doctor names.
2. `book_appointment(slot_id, phone_number, patient_name?)` books the slot for that phone number.
3. `cancel_appointment(phone_number)` cancels the caller's active appointment.

Each handler calls `BookingStore`, then `await params.result_callback(result_dict)`. After a successful book or cancel, push an event so the dashboard can highlight the changed row.

### System prompt requirements
- Short, natural, phone-style replies. No lists, markdown or symbols (this is spoken).
- Greet, ask what they need: availability, book, or cancel.
- Offer at most 2 to 3 slots at a time.
- Caller is identified **only** by the phone number they say out loud.
- **Always read the phone number back digit by digit and get a clear "yes" before calling `book_appointment` or `cancel_appointment`.** If they correct it, read back again.
- Confirm the details (doctor, date, time) before booking.
- Never invent doctors or slots; only use tool results.
- Handle errors gracefully (slot taken: offer alternatives; no appointment: say so).
- End the call politely after the task is done.

### Verification
- Run the bot with a test client, complete a full flow: check availability, book, cancel, in one call.
- Check that the number read-back happens every time.

---

## 6. Backend API (feeds the dashboard)

| Endpoint | Purpose |
|---|---|
| `POST /api/offer` | WebRTC signaling for SmallWebRTC; starts a bot session |
| `GET /api/doctors` | Doctors with their slots |
| `GET /api/appointments` | All appointments |
| `GET /api/events` | SSE stream: `appointment_booked`, `appointment_cancelled` |

Enable CORS for the frontend dev origin.

---

## 7. Frontend Dashboard (Part B)

### Required
- Start and end call buttons (Pipecat JS client + SmallWebRTC transport).
- Live transcript (user and agent lines, streaming as they speak).
- Doctors list with their available slots (updates when slots are taken or freed).
- Appointments list that updates after a booking or cancellation.

### Design direction (avoid the generic AI look)
- Pick one restrained palette and one distinctive typeface pairing. No purple gradients, no glassmorphism, no emoji icons.
- Clear grid: call panel on one side, doctors and appointments on the other.
- Minimal wording. Short labels, no filler copy.
- Real states: empty, loading, error, and connecting.
- Consistent spacing, subtle borders, tabular numerals for times and phone numbers.

### Bonus (do after the core works)
- "Try Call" opens a phone-style screen: ringing/connecting, connected, ended.
- Caller name, call timer, mute and end-call buttons, transcript inside the phone.
- Live waveform that reacts to the voice (Web Audio API `AnalyserNode`).
- Smooth transitions between call states.
- Booking confirmation card inside the phone.
- Dashboard row highlight when the agent books or cancels.
- Ring and end-call sounds.
- Mobile-friendly layout.

---

## 8. Milestones

1. **Scaffold:** repo, venv, `requirements.txt`, `.env`, FastAPI hello world.
2. **Data layer:** `store.py` plus seed JSON, with quick tests for book, double-book and cancel.
3. **Pipeline:** `bot.py` with ElevenLabs STT/TTS, Gemini and Silero VAD. Get a plain voice conversation working.
4. **Tools:** add the three tools plus the system prompt. Test the full flow.
5. **API + events:** REST endpoints and SSE.
6. **Frontend core:** connect and disconnect, transcript, doctors, appointments.
7. **Polish:** design pass, empty and error states.
8. **Bonus:** phone screen, waveform, sounds, row highlights, mobile layout.
9. **README + demo:** setup steps, architecture notes, short demo recording.

---

## 9. Acceptance Checklist

- [ ] Browser call starts and ends cleanly
- [ ] Agent answers by voice with low latency; caller can interrupt
- [ ] Availability by doctor, speciality or date works
- [ ] Booking works and the agent reads the phone number back first
- [ ] Cancellation works by phone number, with read-back first
- [ ] Double-booking is rejected and handled in conversation
- [ ] Live transcript shows both sides
- [ ] Dashboard slots and appointments update without a page refresh
- [ ] No secrets committed; `.env.example` provided
- [ ] README explains setup and what each file does

---

## 10. Notes for Client Conversations

Be ready to explain:
- Why each Pipecat processor sits where it does in the pipeline.
- How function calling works (schema, handler, result callback).
- Why the phone read-back matters (speech recognition errors on digits).
- Why SmallWebRTC, and what would change for real telephony (Twilio/Daily) in production.
- What is mocked (data, identity) and what a real system would need (database, auth, concurrency control on slots).