# MedSec AI

MedSec AI is a voice-first clinic scheduling demo. Callers can check doctor
availability, book or cancel appointments, and view live schedule updates. It
uses a Pipecat voice agent, Daily for call audio, Gemini and ElevenLabs for AI
services, and Supabase for persistent booking data.

## Run locally

1. Apply the SQL migrations in `supabase/migrations/` to your Supabase project.
2. Copy `backend/.env.example` to `backend/.env` and add the Supabase, Daily,
   Google, and ElevenLabs credentials.
3. In `backend/`, install dependencies and start the API:

   ```powershell
   pip install -r requirements.txt
   uvicorn main:app --reload
   ```

4. In `frontend/`, install dependencies and start Vite:

   ```powershell
   npm ci
   npm run dev
   ```

See [DEPLOYMENT.md](DEPLOYMENT.md) for Vercel and Render setup. This is a public
demo without caller authentication; use synthetic data only, never real patient
information.
