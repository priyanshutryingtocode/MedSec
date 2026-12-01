-- Phase 2: rescheduling is one transaction, and retries return the first result.
alter table public.appointment_operation_requests
  drop constraint if exists appointment_operation_requests_operation_check;
alter table public.appointment_operation_requests
  add constraint appointment_operation_requests_operation_check
  check (operation in ('book', 'cancel', 'reschedule'));
alter table public.appointment_operation_requests
  add column if not exists request_payload jsonb,
  add column if not exists request_result jsonb;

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
  set status = 'cancelled', cancelled_at = now()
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

revoke all on function public.reschedule_appointment(text, text, text)
  from public, anon, authenticated;
grant execute on function public.reschedule_appointment(text, text, text)
  to service_role;

notify pgrst, 'reload schema';
