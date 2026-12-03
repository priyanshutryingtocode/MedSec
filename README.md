# MedSec AI

MedSec AI is a voice-first clinic scheduling demo. Callers can check doctor
availability, book, cancel, or reschedule appointments, and ask questions about
fictional clinic policies and services. The dashboard shows doctors, schedules,
appointments, and live booking updates. It also exposes clinic catalog details
and call outcomes with short post-call summaries; full transcripts are not
retained.

## Architecture

```mermaid
flowchart LR
  Browser[React dashboard and microphone] <-->|SmallWebRTC via TURN| Agent[Pipecat voice pipeline]
  Agent --> STT[ElevenLabs realtime STT]
  Agent --> LLM[Gemini with booking tools]
  Agent --> TTS[ElevenLabs streaming TTS]
  LLM --> Store[FastAPI services]
  Store --> DB[(Supabase Postgres)]
  LLM --> Retriever[LangChain clinic FAQ retriever]
  Retriever --> Vectors[(Supabase pgvector)]
  Agent -->|after call| Summary[Structured call summary]
  Summary --> DB
  Browser <-->|REST and SSE| Store
```

Pipecat owns the realtime speech loop. LangChain is used only for retrieval
when the caller asks about clinic information; it is not on every conversation
turn. The deployment target is Vercel for the frontend and Render for the API.

## Run locally

1. Apply the SQL migrations in `supabase/migrations/` to a Supabase project.
2. Copy `backend/.env.example` to `backend/.env` and set the Gemini, ElevenLabs,
   Supabase, and TURN configuration.
3. From `backend/`, install the Python dependencies and start FastAPI:

   ```powershell
   pip install -r requirements.txt
   uvicorn main:app --reload
   ```

4. From `frontend/`, install packages and start Vite:

   ```powershell
   npm ci
   npm run dev
   ```

For the clinic FAQ voice tool, also run the setup in
[`backend/rag/README.md`](backend/rag/README.md) to ingest the synthetic
knowledge documents.

Deployment settings are defined in `render.yaml` and `frontend/vercel.json`.

## Demo limitations

- All doctors, appointment slots, clinic policies, hours, and addresses are
  synthetic demo content.
- This public demo has no caller authentication. A spoken phone number is not
  identity verification.
- Do not enter real patient information. The app is not designed or approved
  for clinical use or regulated patient data.
- The voice agent schedules appointments and answers approved clinic FAQs; it
  does not diagnose or give medical advice.
