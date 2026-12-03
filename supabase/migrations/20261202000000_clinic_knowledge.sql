-- Phase 3: synthetic clinic reference documents for grounded FAQ retrieval.
-- The browser cannot read these rows; only the backend service role can query them.

create extension if not exists vector with schema extensions;

create table if not exists public.clinic_knowledge (
  id text primary key,
  title text not null,
  category text not null,
  content text not null,
  source text not null,
  embedding extensions.vector(768) not null,
  updated_at timestamptz not null default now()
);

create index if not exists clinic_knowledge_embedding_hnsw_idx
  on public.clinic_knowledge
  using hnsw (embedding extensions.vector_cosine_ops);

alter table public.clinic_knowledge enable row level security;
revoke all on table public.clinic_knowledge from anon, authenticated;
grant usage on schema extensions to service_role;
grant all on table public.clinic_knowledge to service_role;

create or replace function public.match_clinic_knowledge(
  query_embedding extensions.vector(768),
  match_threshold real default 0.42,
  match_count integer default 3
)
returns table (
  id text,
  title text,
  category text,
  content text,
  similarity real
)
language sql
stable
security invoker
set search_path = ''
as $$
  select
    knowledge.id,
    knowledge.title,
    knowledge.category,
    knowledge.content,
    (1 - (knowledge.embedding OPERATOR(extensions.<=>) query_embedding))::real
  from public.clinic_knowledge as knowledge
  where (1 - (knowledge.embedding OPERATOR(extensions.<=>) query_embedding))
    >= match_threshold
  order by knowledge.embedding OPERATOR(extensions.<=>) query_embedding asc
  limit least(greatest(match_count, 1), 20);
$$;

revoke all on function public.match_clinic_knowledge(extensions.vector, real, integer)
  from public, anon, authenticated;
grant execute on function public.match_clinic_knowledge(extensions.vector, real, integer)
  to service_role;

notify pgrst, 'reload schema';
