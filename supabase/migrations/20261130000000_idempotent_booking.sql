-- Make booking and cancellation retries safe. Request IDs are scoped to a call
-- by the backend and stored with the appointment they first changed.

create table if not exists public.appointment_operation_requests (
  request_id text primary key
    check (length(btrim(request_id)) between 1 and 200),
  operation text not null check (operation in ('book', 'cancel')),
  appointment_id uuid references public.appointments(id) on delete cascade,
  created_at timestamptz not null default now()
);

create index if not exists appointment_operation_requests_appointment_idx
  on public.appointment_operation_requests (appointment_id);

alter table public.appointment_operation_requests enable row level security;
revoke all on table public.appointment_operation_requests from anon, authenticated;
grant all on table public.appointment_operation_requests to service_role;

create or replace function public._appointment_result(p_appointment_id uuid)
returns jsonb
language sql
stable
security invoker
set search_path = ''
as $$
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
  )
  from public.appointments as a
  join public.appointment_slots as s on s.id = a.slot_id
  join public.doctors as d on d.id = s.doctor_id
  where a.id = p_appointment_id;
$$;

revoke all on function public._appointment_result(uuid)
  from public, anon, authenticated;
grant execute on function public._appointment_result(uuid) to service_role;

-- Drop the previous RPC signatures so PostgREST cannot route a legacy write
-- around the required idempotency key.
drop function if exists public.book_appointment(text, text, text);
drop function if exists public.cancel_appointment(text);

create or replace function public.book_appointment(
  p_slot_id text,
  p_phone text,
  p_patient_name text,
  p_request_id text
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  target_slot public.appointment_slots%rowtype;
  prior_request public.appointment_operation_requests%rowtype;
  prior_appointment public.appointments%rowtype;
  new_appointment public.appointments%rowtype;
  normalized_name text := nullif(trim(p_patient_name), '');
  result jsonb;
begin
  if p_request_id is null or length(btrim(p_request_id)) not between 1 and 200 then
    raise exception 'REQUEST_ID_REQUIRED';
  end if;

  insert into public.appointment_operation_requests (request_id, operation)
  values (btrim(p_request_id), 'book')
  on conflict (request_id) do nothing;

  if not found then
    select r.* into prior_request
    from public.appointment_operation_requests as r
    where r.request_id = btrim(p_request_id)
    for update;

    if not found or prior_request.operation <> 'book'
      or prior_request.appointment_id is null then
      raise exception 'IDEMPOTENCY_KEY_REUSED';
    end if;

    select a.* into prior_appointment
    from public.appointments as a
    where a.id = prior_request.appointment_id;

    if not found or prior_appointment.slot_id <> p_slot_id
      or prior_appointment.phone <> p_phone
      or prior_appointment.patient_name is distinct from normalized_name then
      raise exception 'IDEMPOTENCY_KEY_REUSED';
    end if;

    return public._appointment_result(prior_appointment.id);
  end if;

  select s.* into target_slot
  from public.appointment_slots as s
  where s.id = p_slot_id
  for update;

  if not found or target_slot.booked then
    raise exception 'SLOT_UNAVAILABLE';
  end if;

  insert into public.appointments (slot_id, phone, patient_name)
  values (p_slot_id, p_phone, normalized_name)
  returning * into new_appointment;

  update public.appointment_slots
  set booked = true
  where id = p_slot_id;

  update public.appointment_operation_requests
  set appointment_id = new_appointment.id
  where request_id = btrim(p_request_id);

  result := public._appointment_result(new_appointment.id);
  return result;
end;
$$;

create or replace function public.cancel_appointment(
  p_phone text,
  p_request_id text
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  prior_request public.appointment_operation_requests%rowtype;
  target_appointment public.appointments%rowtype;
  result jsonb;
begin
  if p_request_id is null or length(btrim(p_request_id)) not between 1 and 200 then
    raise exception 'REQUEST_ID_REQUIRED';
  end if;

  insert into public.appointment_operation_requests (request_id, operation)
  values (btrim(p_request_id), 'cancel')
  on conflict (request_id) do nothing;

  if not found then
    select r.* into prior_request
    from public.appointment_operation_requests as r
    where r.request_id = btrim(p_request_id)
    for update;

    if not found or prior_request.operation <> 'cancel'
      or prior_request.appointment_id is null then
      raise exception 'IDEMPOTENCY_KEY_REUSED';
    end if;

    select a.* into target_appointment
    from public.appointments as a
    where a.id = prior_request.appointment_id;

    if not found or target_appointment.phone <> p_phone then
      raise exception 'IDEMPOTENCY_KEY_REUSED';
    end if;

    return public._appointment_result(target_appointment.id);
  end if;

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
  where id = target_appointment.id
  returning * into target_appointment;

  update public.appointment_slots
  set booked = false
  where id = target_appointment.slot_id;

  update public.appointment_operation_requests
  set appointment_id = target_appointment.id
  where request_id = btrim(p_request_id);

  result := public._appointment_result(target_appointment.id);
  return result;
end;
$$;

revoke all on function public.book_appointment(text, text, text, text)
  from public, anon, authenticated;
revoke all on function public.cancel_appointment(text, text)
  from public, anon, authenticated;
grant execute on function public.book_appointment(text, text, text, text)
  to service_role;
grant execute on function public.cancel_appointment(text, text)
  to service_role;

notify pgrst, 'reload schema';
