import { AppointmentTable, CareTeamList, NavIcon, SearchIcon } from './ClinicComponents.jsx'

function LoadingRows({ count = 3 }) {
  return <div className="table-skeleton">{Array.from({ length: count }, (_, index) => <i key={index} />)}</div>
}

function VoiceFeature({ callStatus, isCalling, callError, callState, dataState, onStartCall, label = 'Open voice desk' }) {
  return (
    <section className="voice-feature">
      <div className="voice-feature-copy">
        <div className="voice-feature-status"><i className={isCalling ? 'is-live' : ''} />{callStatus}</div>
        <h2>A steady voice<br />for the front desk.</h2>
        <p>Check availability and manage bookings through a natural conversation.</p>
        {callError && callState === 'idle' && <p className="inline-error" role="alert">{callError}</p>}
        <button className="primary-button" type="button" onClick={onStartCall} disabled={isCalling || dataState !== 'ready'}>
          {callState === 'connecting' ? 'Connecting…' : label}<NavIcon name="arrow" />
        </button>
      </div>
      <div className="voice-feature-art" aria-hidden="true"><i className="feature-orbit orbit-one" /><i className="feature-orbit orbit-two" /><i className="feature-orbit orbit-three" /><b /></div>
      <span className="feature-caption">MEDSEC AI</span>
    </section>
  )
}

export function OverviewPage({ dataState, todaysAppointments, bookedAppointments, doctors, openSlotCount, today, callStatus, isCalling, callError, callState, onStartCall, onNavigate }) {
  return (
    <div className="page-stack">
      <section className="stats-strip" aria-label="Clinic overview">
        <div><span>Appointments today</span><strong>{dataState === 'ready' ? todaysAppointments.length : '—'}</strong></div>
        <div><span>Upcoming visits</span><strong>{dataState === 'ready' ? bookedAppointments.length : '—'}</strong></div>
        <div><span>Care team</span><strong>{dataState === 'ready' ? doctors.length : '—'}</strong></div>
        <div><span>Open times</span><strong>{dataState === 'ready' ? openSlotCount : '—'}</strong></div>
      </section>

      <section className="overview-grid">
        <div className="content-section schedule-preview">
          <div className="section-heading"><div><h2>Today’s schedule</h2><p>{todaysAppointments.length ? `${todaysAppointments.length} visits booked for today` : 'Your clinic day at a glance'}</p></div><a href="#appointments" onClick={(event) => onNavigate(event, 'appointments')} className="text-link">Full schedule <NavIcon name="arrow" /></a></div>
          {dataState === 'loading' ? <LoadingRows /> : <AppointmentTable items={todaysAppointments.slice(0, 5)} compact />}
        </div>
        <VoiceFeature {...{ callStatus, isCalling, callError, callState, dataState }} onStartCall={onStartCall} />
      </section>

      <section className="content-section team-preview">
        <div className="section-heading"><div><h2>Care team</h2><p>Next available appointment for each clinician</p></div><a href="#care-team" onClick={(event) => onNavigate(event, 'care-team')} className="text-link">Meet the team <NavIcon name="arrow" /></a></div>
        {dataState === 'loading' ? <LoadingRows /> : <CareTeamList doctors={doctors} today={today} limit={4} />}
      </section>
    </div>
  )
}

export function AppointmentsPage({ dataState, visibleAppointments, appointmentQuery, setAppointmentQuery, appointmentStatus, setAppointmentStatus, appointmentCounts }) {
  return (
    <section className="content-section appointments-page">
      <div className="appointment-page-tools">
        <label className="search-field"><span className="visually-hidden">Search appointments</span><SearchIcon /><input value={appointmentQuery} onChange={(event) => setAppointmentQuery(event.target.value)} placeholder="Search patient, clinician, or specialty" /></label>
        <div className="filter-tabs" role="group" aria-label="Filter appointments">
          {[['upcoming', 'Upcoming'], ['past', 'Past'], ['cancelled', 'Cancelled'], ['all', 'All']].map(([value, label]) => (
            <button key={value} type="button" className={appointmentStatus === value ? 'is-selected' : ''} aria-pressed={appointmentStatus === value} onClick={() => setAppointmentStatus(value)}>{label}<span>{appointmentCounts[value]}</span></button>
          ))}
        </div>
      </div>
      {dataState === 'loading' ? <LoadingRows count={5} /> : <AppointmentTable items={visibleAppointments} />}
    </section>
  )
}

export function CareTeamPage({ dataState, doctors, today }) {
  return (
    <section className="content-section care-team-page">
      <div className="section-heading"><div><h2>Clinic clinicians</h2><p>Availability is refreshed from the live clinic schedule.</p></div><span className="quiet-count">{dataState === 'ready' ? `${doctors.length} clinicians` : ''}</span></div>
      {dataState === 'loading' ? <LoadingRows count={5} /> : <CareTeamList doctors={doctors} today={today} />}
    </section>
  )
}

export function VoiceDeskPage({ callStatus, isCalling, callError, callState, dataState, onStartCall }) {
  return (
    <section className="voice-page-grid">
      <article className="voice-page-panel">
        <div className="voice-page-art" aria-hidden="true"><i className="feature-orbit orbit-one" /><i className="feature-orbit orbit-two" /><i className="feature-orbit orbit-three" /><b /></div>
        <div className="voice-page-copy">
          <div className="voice-feature-status"><i className={isCalling ? 'is-live' : ''} />{callStatus}</div>
          <h2>Let’s make the next step easier.</h2>
          <p>Speak naturally to check a doctor’s availability, book an appointment, or cancel one. The assistant confirms details before making changes.</p>
          {callError && callState === 'idle' && <p className="inline-error" role="alert">{callError}</p>}
          <button className="primary-button" type="button" onClick={onStartCall} disabled={isCalling || dataState !== 'ready'}>{callState === 'connecting' ? 'Connecting…' : 'Start voice call'}<NavIcon name="arrow" /></button>
          <span className="voice-page-note">Microphone access is needed to begin. Calls use synthetic demo data.</span>
        </div>
      </article>
      <aside className="voice-guide">
        <h2>What you can do</h2>
        <ol>
          <li><span>01</span><div><strong>Find a clinician</strong><p>Ask for a doctor by name or specialty.</p></div></li>
          <li><span>02</span><div><strong>Choose a time</strong><p>Hear open appointments and pick what works.</p></div></li>
          <li><span>03</span><div><strong>Manage a booking</strong><p>Book, cancel, or reschedule with a confirmed phone number.</p></div></li>
        </ol>
        <p className="voice-guide-note">The assistant helps with scheduling only and does not provide medical advice.</p>
      </aside>
    </section>
  )
}
