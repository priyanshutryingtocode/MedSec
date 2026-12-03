# Supabase setup

The API connects to Supabase from the backend. Do not put a Supabase secret or
service-role key in `frontend/.env` or any `VITE_*` variable.

1. Create a Supabase project and open its SQL Editor.
2. Run the SQL files in `migrations/` in timestamp order in the SQL Editor. The migrations create the clinic tables and booking RPCs, add idempotent booking and atomic rescheduling, add the RAG knowledge table, clinic catalog and call-history tables, then extend appointment lifecycle statuses.
3. Copy the project URL and a backend-only Secret key from **Project Settings → API Keys**.
   For older projects, the legacy `service_role` key also works.
4. Add these values to `backend/.env`:

   ```dotenv
   SUPABASE_URL=https://your-project.supabase.co
   SUPABASE_SECRET_KEY=your-backend-only-secret-key
   ```

   Or use `SUPABASE_SERVICE_ROLE_KEY` instead of `SUPABASE_SECRET_KEY` for a
   legacy service-role key.

5. From the `backend` directory, install dependencies with `pip install -r requirements.txt`,
   then start FastAPI. At startup the API seeds the five demo doctors and catalog
   links, creates default weekday schedule rules where none exist, and
   materializes bookable slots for the next seven days. Repeated seeding does
   not reset bookings. Schedule-rule changes are materialized at startup.

The migrations enable Row Level Security and remove table access from
unauthenticated and authenticated browser roles. The backend key bypasses RLS,
so keep it private. This is a demo with synthetic data; it is not ready to store
real patient information.

## Phase 1 integration checks

The concurrency checks write test clinicians, slots, appointments, and operation
records. Use a separate disposable Supabase project, apply all migrations there,
and set `TEST_SUPABASE_URL` and `TEST_SUPABASE_SECRET_KEY` in `backend/.env`. The
test suite refuses to use the same URL as the app's `SUPABASE_URL`.

From `backend/`, install development dependencies and run:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/test_booking_transactions.py
```
