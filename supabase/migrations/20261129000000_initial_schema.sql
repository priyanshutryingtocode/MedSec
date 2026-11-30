-- Voice Clinic persistence. Run with `supabase db push` or paste into the
-- Supabase SQL editor. The API uses its backend-only secret key; no browser key
-- is granted access to appointment data.

create table if not exists public.doctors (
  id text primary key,
  name text not null,
  speciality text not null
);

create table if not exists public.appointment_slots (
  id text primary key,
  doctor_id text not null references public.doctors(id),
  slot_date date not null,
  slot_time time not null,
  booked boolean not null default false,
  created_at timestamptz not null default now(),
  unique (doctor_id, slot_date, slot_time)
);

create index if not exists appointment_slots_availability_idx
  on public.appointment_slots (slot_date, slot_time)
  where booked = false;

create table if not exists public.appointments (
  id uuid primary key default gen_random_uuid(),
  slot_id text not null references public.appointment_slots(id),
  phone text not null check (phone ~ '^[0-9]+$'),
  patient_name text,
  status text not null default 'booked' check (status in ('booked', 'cancelled')),
  created_at timestamptz not null default now(),
  cancelled_at timestamptz
);

create unique index if not exists one_active_appointment_per_slot
  on public.appointments (slot_id)
  where status = 'booked';
create index if not exists appointments_phone_status_idx
  on public.appointments (phone, status, created_at desc);

alter table public.doctors enable row level security;
alter table public.appointment_slots enable row level security;
alter table public.appointments enable row level security;

revoke all on table public.doctors, public.appointment_slots, public.appointments
  from anon, authenticated;
grant usage on schema public to service_role;
grant all on table public.doctors, public.appointment_slots, public.appointments
  to service_role;

create or replace function public.book_appointment(
  p_slot_id text,
  p_phone text,
  p_patient_name text default null
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  target_slot public.appointment_slots%rowtype;
  new_appointment public.appointments%rowtype;
  result jsonb;
begin
  select s.* into target_slot
  from public.appointment_slots as s
  where s.id = p_slot_id
  for update;

  if not found or target_slot.booked then
    raise exception 'SLOT_UNAVAILABLE';
  end if;

  insert into public.appointments (slot_id, phone, patient_name)
  values (p_slot_id, p_phone, nullif(trim(p_patient_name), ''))
  returning * into new_appointment;

  update public.appointment_slots
  set booked = true
  where id = p_slot_id;

  select jsonb_build_object(
    'id', a.id,
    'doctor_id', d.id,
    'doctor_name', d.name,
    'slot_id', a.slot_id,
    'date', s.slot_date::text,
    'time', to_char(s.slot_time, 'HH24:MI'),
    'phone', a.phone,
    'patient_name', a.patient_name,
    'status', a.status,
    'created_at', a.created_at
  ) into result
  from public.appointments as a
  join public.appointment_slots as s on s.id = a.slot_id
  join public.doctors as d on d.id = s.doctor_id
  where a.id = new_appointment.id;

  return result;
end;
$$;

create or replace function public.cancel_appointment(p_phone text)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  target_appointment public.appointments%rowtype;
  result jsonb;
begin
  select a.* into target_appointment
  from public.appointments as a
  where a.phone = p_phone and a.status = 'booked'
  order by a.created_at desc
  limit 1
  for update;

  if not found then
    raise exception 'APPOINTMENT_NOT_FOUND';
  end if;

  update public.appointments
  set status = 'cancelled', cancelled_at = now()
  where id = target_appointment.id;

  update public.appointment_slots
  set booked = false
  where id = target_appointment.slot_id;

  select jsonb_build_object(
    'id', a.id,
    'doctor_id', d.id,
    'doctor_name', d.name,
    'slot_id', a.slot_id,
    'date', s.slot_date::text,
    'time', to_char(s.slot_time, 'HH24:MI'),
    'phone', a.phone,
    'patient_name', a.patient_name,
    'status', a.status,
    'created_at', a.created_at,
    'cancelled_at', a.cancelled_at
  ) into result
  from public.appointments as a
  join public.appointment_slots as s on s.id = a.slot_id
  join public.doctors as d on d.id = s.doctor_id
  where a.id = target_appointment.id;

  return result;
end;
$$;

revoke all on function public.book_appointment(text, text, text)
  from public, anon, authenticated;
revoke all on function public.cancel_appointment(text)
  from public, anon, authenticated;
grant execute on function public.book_appointment(text, text, text) to service_role;
grant execute on function public.cancel_appointment(text) to service_role;
