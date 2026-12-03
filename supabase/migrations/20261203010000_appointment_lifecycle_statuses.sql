-- Extend appointment lifecycle statuses while preserving slot locking.

alter table public.appointments
  drop constraint if exists appointments_status_check;
alter table public.appointments
  add constraint appointments_status_check
  check (status in ('booked', 'cancelled', 'rescheduled', 'completed'));

alter table public.appointments
  add column if not exists rescheduled_at timestamptz,
  add column if not exists completed_at timestamptz;

-- Completed visits still occupy their original slot. Cancelled and rescheduled
-- appointments release it and may be booked again.
drop index if exists public.one_active_appointment_per_slot;
create unique index one_active_appointment_per_slot
  on public.appointments (slot_id)
  where status in ('booked', 'completed');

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
    'speciality', d.speciality,
    'slot_id', a.slot_id,
    'date', s.slot_date::text,
    'time', to_char(s.slot_time, 'HH24:MI'),
    'location_id', s.location_id,
    'appointment_type_id', s.appointment_type_id,
    'phone', a.phone,
    'patient_name', a.patient_name,
    'status', a.status,
    'created_at', a.created_at,
    'cancelled_at', a.cancelled_at,
    'rescheduled_at', a.rescheduled_at,
    'completed_at', a.completed_at
  )
  from public.appointments as a
  join public.appointment_slots as s on s.id = a.slot_id
  join public.doctors as d on d.id = s.doctor_id
  where a.id = p_appointment_id;
$$;

create or replace function public.reschedule_appointment(
  p_phone text,
  p_new_slot_id text,
  p_request_id text
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  prior_request public.appointment_operation_requests%rowtype;
  old_appointment public.appointments%rowtype;
  new_appointment public.appointments%rowtype;
  target_slot public.appointment_slots%rowtype;
  result jsonb;
begin
  if p_request_id is null or length(btrim(p_request_id)) not between 1 and 200 then
    raise exception 'REQUEST_ID_REQUIRED';
  end if;

  insert into public.appointment_operation_requests (
    request_id, operation, request_payload
  ) values (
    btrim(p_request_id), 'reschedule',
    jsonb_build_object('phone', p_phone, 'new_slot_id', p_new_slot_id)
  ) on conflict (request_id) do nothing;

  if not found then
    select r.* into prior_request
    from public.appointment_operation_requests as r
    where r.request_id = btrim(p_request_id)
    for update;

    if not found or prior_request.operation <> 'reschedule'
      or prior_request.request_payload is distinct from
        jsonb_build_object('phone', p_phone, 'new_slot_id', p_new_slot_id)
      or prior_request.request_result is null then
      raise exception 'IDEMPOTENCY_KEY_REUSED';
    end if;
    return prior_request.request_result;
  end if;

  select a.* into old_appointment
  from public.appointments as a
  where a.phone = p_phone and a.status = 'booked'
  order by a.created_at desc
  limit 1
  for update;

  if not found then
    raise exception 'APPOINTMENT_NOT_FOUND';
  end if;
  if old_appointment.slot_id = p_new_slot_id then
    raise exception 'RESCHEDULE_SLOT_UNAVAILABLE';
  end if;

  -- Lock both rows in a stable order so concurrent moves cannot deadlock.
  perform s.id
  from public.appointment_slots as s
  where s.id in (old_appointment.slot_id, p_new_slot_id)
  order by s.id
  for update;

  select s.* into target_slot
  from public.appointment_slots as s
  where s.id = p_new_slot_id;
  if not found or target_slot.booked then
    raise exception 'RESCHEDULE_SLOT_UNAVAILABLE';
  end if;

  update public.appointments
  set status = 'rescheduled', rescheduled_at = now()
  where id = old_appointment.id
  returning * into old_appointment;

  update public.appointment_slots
  set booked = false
  where id = old_appointment.slot_id;

  insert into public.appointments (slot_id, phone, patient_name)
  values (p_new_slot_id, old_appointment.phone, old_appointment.patient_name)
  returning * into new_appointment;

  update public.appointment_slots
  set booked = true
  where id = p_new_slot_id;

  result := jsonb_build_object(
    'previous_appointment', public._appointment_result(old_appointment.id),
    'appointment', public._appointment_result(new_appointment.id)
  );
  update public.appointment_operation_requests
  set appointment_id = new_appointment.id,
      request_result = result
  where request_id = btrim(p_request_id);

  return result;
end;
$$;

create or replace function public.complete_appointment(p_appointment_id uuid)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  target_appointment public.appointments%rowtype;
  local_end timestamp;
  location_timezone text;
begin
  select a.* into target_appointment
  from public.appointments as a
  where a.id = p_appointment_id
  for update;

  if not found then
    raise exception 'APPOINTMENT_NOT_FOUND';
  end if;
  if target_appointment.status = 'completed' then
    return public._appointment_result(target_appointment.id);
  end if;
  if target_appointment.status <> 'booked' then
    raise exception 'APPOINTMENT_NOT_ACTIVE';
  end if;

  select s.slot_date + s.slot_time + make_interval(mins => t.duration_minutes), l.timezone
  into local_end, location_timezone
  from public.appointment_slots as s
  join public.locations as l on l.id = s.location_id
  join public.appointment_types as t on t.id = s.appointment_type_id
  where s.id = target_appointment.slot_id;

  if local_end > timezone(location_timezone, now()) then
    raise exception 'APPOINTMENT_NOT_PAST';
  end if;

  update public.appointments
  set status = 'completed', completed_at = now()
  where id = target_appointment.id;

  return public._appointment_result(target_appointment.id);
end;
$$;

revoke all on function public.complete_appointment(uuid)
  from public, anon, authenticated;
grant execute on function public.complete_appointment(uuid) to service_role;

notify pgrst, 'reload schema';
