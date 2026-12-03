-- Expand the demo clinic catalog, recurring schedule metadata, and call history.
-- Existing doctors, slots, and appointments remain valid and bookable.

create table if not exists public.locations (
  id text primary key,
  name text not null,
  address text not null,
  timezone text not null,
  active boolean not null default true,
  created_at timestamptz not null default now()
);

create table if not exists public.specialties (
  id text primary key,
  name text not null unique,
  active boolean not null default true
);

create table if not exists public.appointment_types (
  id text primary key,
  name text not null unique,
  duration_minutes integer not null check (duration_minutes between 5 and 480),
  active boolean not null default true
);

insert into public.locations (id, name, address, timezone)
values (
  'kindred-main',
  'Kindred Clinic Demo',
  '18 Willow Lane, Example City',
  'Asia/Kolkata'
)
on conflict (id) do nothing;

insert into public.appointment_types (id, name, duration_minutes)
values ('standard-visit', 'Standard visit', 30)
on conflict (id) do nothing;

insert into public.specialties (id, name)
select
  regexp_replace(lower(trim(speciality)), '[^a-z0-9]+', '-', 'g'),
  initcap(trim(speciality))
from public.doctors
where trim(speciality) <> ''
on conflict (id) do nothing;

create table if not exists public.doctor_specialties (
  doctor_id text not null references public.doctors(id) on delete cascade,
  specialty_id text not null references public.specialties(id),
  primary key (doctor_id, specialty_id)
);

insert into public.doctor_specialties (doctor_id, specialty_id)
select
  id,
  regexp_replace(lower(trim(speciality)), '[^a-z0-9]+', '-', 'g')
from public.doctors
where trim(speciality) <> ''
on conflict do nothing;

create table if not exists public.doctor_locations (
  doctor_id text not null references public.doctors(id) on delete cascade,
  location_id text not null references public.locations(id),
  is_primary boolean not null default false,
  primary key (doctor_id, location_id)
);

insert into public.doctor_locations (doctor_id, location_id, is_primary)
select id, 'kindred-main', true from public.doctors
on conflict (doctor_id, location_id) do nothing;

alter table public.appointment_slots
  add column if not exists location_id text not null default 'kindred-main',
  add column if not exists appointment_type_id text not null default 'standard-visit';

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'appointment_slots_location_id_fkey'
      and conrelid = 'public.appointment_slots'::regclass
  ) then
    alter table public.appointment_slots
      add constraint appointment_slots_location_id_fkey
      foreign key (location_id) references public.locations(id);
  end if;
  if not exists (
    select 1 from pg_constraint
    where conname = 'appointment_slots_appointment_type_id_fkey'
      and conrelid = 'public.appointment_slots'::regclass
  ) then
    alter table public.appointment_slots
      add constraint appointment_slots_appointment_type_id_fkey
      foreign key (appointment_type_id) references public.appointment_types(id);
  end if;
end $$;

-- PostgreSQL DOW: Sunday=0 through Saturday=6. A rule describes an available
-- window; the appointment type provides its duration. Slots remain the rows
-- locked by the existing booking RPCs.
create table if not exists public.availability_rules (
  id uuid primary key default gen_random_uuid(),
  doctor_id text not null references public.doctors(id) on delete cascade,
  location_id text not null references public.locations(id),
  appointment_type_id text not null references public.appointment_types(id),
  day_of_week smallint not null check (day_of_week between 0 and 6),
  starts_at time not null,
  ends_at time not null,
  slot_interval_minutes integer not null default 30
    check (slot_interval_minutes between 5 and 480),
  valid_from date not null default current_date,
  valid_until date,
  active boolean not null default true,
  check (ends_at > starts_at),
  check (valid_until is null or valid_until >= valid_from)
);

create index if not exists availability_rules_lookup_idx
  on public.availability_rules (doctor_id, day_of_week, valid_from, valid_until)
  where active = true;

create table if not exists public.availability_exceptions (
  id uuid primary key default gen_random_uuid(),
  exception_date date not null,
  doctor_id text references public.doctors(id) on delete cascade,
  location_id text references public.locations(id) on delete cascade,
  is_closed boolean not null default true,
  starts_at time,
  ends_at time,
  reason text,
  created_at timestamptz not null default now(),
  check ((starts_at is null) = (ends_at is null)),
  check (ends_at is null or ends_at > starts_at),
  check (doctor_id is not null or location_id is not null)
);

create index if not exists availability_exceptions_date_idx
  on public.availability_exceptions (exception_date, doctor_id, location_id);

create table if not exists public.call_sessions (
  id text primary key,
  started_at timestamptz not null default now(),
  ended_at timestamptz,
  status text not null default 'in_progress'
    check (status in ('in_progress', 'completed', 'failed', 'abandoned')),
  end_reason text,
  created_at timestamptz not null default now(),
  check (ended_at is null or ended_at >= started_at)
);

create index if not exists call_sessions_started_at_idx
  on public.call_sessions (started_at desc);

create table if not exists public.call_summaries (
  call_id text primary key references public.call_sessions(id) on delete cascade,
  intent text,
  outcome text not null default 'none'
    check (outcome in ('booked', 'cancelled', 'rescheduled', 'info_only', 'none')),
  summary text not null,
  appointment_id uuid references public.appointments(id) on delete set null,
  issues jsonb not null default '[]'::jsonb
    check (jsonb_typeof(issues) = 'array'),
  analysis_status text not null default 'complete'
    check (analysis_status in ('pending', 'complete', 'failed')),
  analyzed_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.call_actions (
  id bigint generated always as identity primary key,
  call_id text not null references public.call_sessions(id) on delete cascade,
  action text not null
    check (action in ('availability_check', 'book', 'cancel', 'reschedule', 'clinic_question')),
  succeeded boolean not null,
  appointment_id uuid references public.appointments(id) on delete set null,
  created_at timestamptz not null default now()
);

create index if not exists call_actions_call_id_idx
  on public.call_actions (call_id, created_at);

-- Keep all new operational and call data backend-only, matching the existing
-- service-role access model. No full transcript or audio is stored here.
alter table public.locations enable row level security;
alter table public.specialties enable row level security;
alter table public.appointment_types enable row level security;
alter table public.doctor_specialties enable row level security;
alter table public.doctor_locations enable row level security;
alter table public.availability_rules enable row level security;
alter table public.availability_exceptions enable row level security;
alter table public.call_sessions enable row level security;
alter table public.call_summaries enable row level security;
alter table public.call_actions enable row level security;

revoke all on table
  public.locations,
  public.specialties,
  public.appointment_types,
  public.doctor_specialties,
  public.doctor_locations,
  public.availability_rules,
  public.availability_exceptions,
  public.call_sessions,
  public.call_summaries,
  public.call_actions
from anon, authenticated;

grant all on table
  public.locations,
  public.specialties,
  public.appointment_types,
  public.doctor_specialties,
  public.doctor_locations,
  public.availability_rules,
  public.availability_exceptions,
  public.call_sessions,
  public.call_summaries,
  public.call_actions
to service_role;
grant usage, select on sequence public.call_actions_id_seq to service_role;
