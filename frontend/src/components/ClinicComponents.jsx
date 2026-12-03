export const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: 'overview' },
  { id: 'appointments', label: 'Appointments', icon: 'calendar' },
  { id: 'calls', label: 'Call history', icon: 'history' },
  { id: 'care-team', label: 'Care team', icon: 'people' },
  { id: 'voice', label: 'Voice desk', icon: 'voice' },
]

export const PAGE_COPY = {
  overview: ['Overview', 'A calm view of today’s clinic activity.'],
  appointments: ['Appointments', 'Review the clinic schedule and appointment history.'],
  calls: ['Call history', 'Review call outcomes and the actions taken by the assistant.'],
  'care-team': ['Care team', 'Clinician availability across the next seven days.'],
  voice: ['Voice desk', 'A natural way to find, book, or manage an appointment.'],
}

export function dateKey(date = new Date()) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 10)
}

export function formatDate(value, options = { weekday: 'short', month: 'short', day: 'numeric' }) {
  if (!value) return 'Date unavailable'
  return new Intl.DateTimeFormat(undefined, options).format(new Date(`${value}T00:00:00`))
}

export function formatTime(value) {
  if (!value) return 'Time unavailable'
  const [hours, minutes] = value.split(':').map(Number)
  const date = new Date()
  date.setHours(hours, minutes, 0, 0)
  return new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(date)
}

export function initials(name = '') {
  return name.split(' ').filter(Boolean).slice(-2).map((part) => part[0]).join('').toUpperCase()
}

export function NavIcon({ name }) {
  const paths = {
    overview: <><rect x="3" y="3" width="5.5" height="5.5" rx="1" /><rect x="11.5" y="3" width="5.5" height="5.5" rx="1" /><rect x="3" y="11.5" width="5.5" height="5.5" rx="1" /><rect x="11.5" y="11.5" width="5.5" height="5.5" rx="1" /></>,
    calendar: <><rect x="3" y="4.5" width="14" height="12.5" rx="2" /><path d="M6.5 2.5v4M13.5 2.5v4M3 8.5h14M6.5 11.5h2M11.5 11.5h2M6.5 14.5h2" /></>,
    history: <><path d="M3.2 8A7 7 0 1 1 3 11" /><path d="M3 3.5V8h4.5M10 6v4l2.5 1.5" /></>,
    people: <><circle cx="8" cy="7" r="3" /><path d="M2.8 17c.6-2.5 2.3-3.8 5.2-3.8s4.6 1.3 5.2 3.8M14 4.5a2.6 2.6 0 0 1 0 5M15 13.3c1.3.5 2 1.7 2.3 3.7" /></>,
    voice: <><path d="M10 3v10M7.5 5v6M12.5 5v6M5 7.5v2.8a5 5 0 0 0 10 0V7.5M10 15.3V18M7.5 18h5" /></>,
    refresh: <><path d="M16.5 8A6.8 6.8 0 0 0 4.4 6.2L3 8" /><path d="M3 4.5V8h3.5M3.5 12A6.8 6.8 0 0 0 15.6 13.8L17 12" /><path d="M17 15.5V12h-3.5" /></>,
    arrow: <path d="M3 10h13M10 4l6 6-6 6" />,
    sun: <><circle cx="10" cy="10" r="3.5" /><path d="M10 2v1.5M10 16.5V18M2 10h1.5M16.5 10H18M4.34 4.34l1.06 1.06m9.2 9.2 1.06 1.06m0-11.32L14.6 5.4m-9.2 9.2-1.06 1.06" /></>,
    moon: <path d="M16.8 13.4A7.2 7.2 0 0 1 6.6 3.2 7.3 7.3 0 1 0 16.8 13.4Z" />,
  }
  return <svg aria-hidden="true" viewBox="0 0 20 20">{paths[name]}</svg>
}

export function SearchIcon() {
  return <svg aria-hidden="true" viewBox="0 0 20 20"><circle cx="8.7" cy="8.7" r="5.7" /><path d="m13 13 4 4" /></svg>
}

export function AppointmentTable({ items, compact = false, onComplete, completingAppointmentId }) {
  if (!items.length) {
    return <div className="empty-state"><strong>No appointments to show</strong><p>New bookings will appear here as soon as they’re made.</p></div>
  }
  return (
    <div className={`table-wrap ${compact ? 'is-compact' : ''}`}>
      <table className="appointment-table">
        <thead><tr><th scope="col">Date &amp; time</th><th scope="col">Patient</th><th scope="col">Clinician</th><th scope="col">Status</th>{onComplete && <th scope="col">Action</th>}</tr></thead>
        <tbody>{items.map((item) => (
          <tr key={item.id}>
            <td data-label="Date & time"><strong>{formatDate(item.date)}</strong><span>{formatTime(item.time)}</span></td>
            <td data-label="Patient"><strong>{item.patient_name || 'Patient'}</strong><span>{item.phone}</span></td>
            <td data-label="Clinician"><strong>{item.doctor_name}</strong><span>{item.speciality || 'Clinic appointment'}</span></td>
            <td data-label="Status"><span className={`status-pill is-${item.status}`}>{item.status}</span></td>
            {onComplete && <td data-label="Action">{item.status === 'booked' && item.date < dateKey() ? <button className="complete-appointment-button" type="button" disabled={completingAppointmentId === item.id} onClick={() => onComplete(item.id)}>{completingAppointmentId === item.id ? 'Saving…' : 'Mark complete'}</button> : '—'}</td>}
          </tr>
        ))}</tbody>
      </table>
    </div>
  )
}

export function CareTeamList({ doctors, today, limit }) {
  const team = limit ? doctors.slice(0, limit) : doctors
  if (!team.length) return <p className="empty-inline">No clinicians are configured yet.</p>
  return (
    <div className="care-team-list">{team.map((doctor, index) => {
      const openSlots = (doctor.slots || []).filter((slot) => !slot.booked && slot.date >= today)
      const next = openSlots[0]
      const profileDetails = [
        (doctor.specialties?.length ? doctor.specialties : [doctor.speciality]).join(' · '),
        [...new Set((doctor.locations || []).map((location) => location.name))].join(', '),
      ].filter(Boolean).join(' · ')
      return (
        <article className="care-team-row" key={doctor.id}>
          <span className={`doctor-monogram tone-${index % 4}`} aria-hidden="true">{initials(doctor.name)}</span>
          <div className="doctor-main"><strong>{doctor.name}</strong><span>{profileDetails}</span></div>
          <div className="doctor-next"><strong>{next ? `${formatDate(next.date)}, ${formatTime(next.time)}` : 'No open times'}</strong><span>{openSlots.length} available {openSlots.length === 1 ? 'time' : 'times'}</span></div>
          <i className={`availability-dot ${openSlots.length ? 'available' : ''}`} aria-label={openSlots.length ? 'Appointments available' : 'No appointments available'} />
        </article>
      )
    })}</div>
  )
}

export function ThemeToggle({ theme, onToggle }) {
  const nextTheme = theme === 'dark' ? 'light' : 'dark'
  return <button className="theme-toggle" type="button" onClick={onToggle} aria-label={`Switch to ${nextTheme} theme`} title={`Switch to ${nextTheme} theme`}><NavIcon name={theme === 'dark' ? 'sun' : 'moon'} /><span>{theme === 'dark' ? 'Light' : 'Dark'}</span></button>
}
