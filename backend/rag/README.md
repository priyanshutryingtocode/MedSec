# Clinic knowledge retrieval

This is Phase 3 of `plan_v2_expansion.md`. It adds a small, synthetic FAQ
collection to the voice agent. LangChain embeds and retrieves documents only
when the caller asks a clinic-information question; Pipecat still owns the
real-time speech pipeline. The agent is instructed to use retrieved sources
only and to say when the information is missing.

## Setup

1. Apply `supabase/migrations/20261202000000_clinic_knowledge.sql` in the
   Supabase SQL Editor, after the earlier migrations.
2. From `backend/`, install the updated dependencies and ingest the curated docs:

   ```powershell
   pip install -r requirements.txt
   python -m rag.ingest
   ```

   The command uses `GOOGLE_API_KEY`, `SUPABASE_URL`, and the backend-only
   `SUPABASE_SECRET_KEY` (or legacy `SUPABASE_SERVICE_ROLE_KEY`) from
   `backend/.env`. It embeds the Markdown files under `rag/docs/` and upserts
   stable document IDs, so rerunning it updates the same rows.

3. Redeploy the backend after dependencies are installed. No new secret is
   required; the app already has the Gemini and Supabase credentials.

All addresses, hours, insurance statements, and policies in `rag/docs/` are
invented demo content. Do not treat them as real clinic information or use real
patient data.

## Retrieval flow

The `answer_clinic_question` voice tool calls a LangChain `BaseRetriever`. The
retriever embeds the caller's question with `gemini-embedding-001` at 768
dimensions and calls the `match_clinic_knowledge` Postgres RPC. Supabase ranks
the vectors by cosine similarity and returns at most three matches above the
initial 0.42 threshold. Retrieval duration and result count are logged without
the caller's question or retrieved text. The threshold is a starting point and
should be adjusted against the planned FAQ evaluation scenarios.
