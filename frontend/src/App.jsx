const doctors = [
  { initials: 'AM', name: 'Dr. Asha Mehta', specialty: 'Cardiology', color: 'sage' },
  { initials: 'RK', name: 'Dr. Rohan Kapoor', specialty: 'Dermatology', color: 'blue' },
  { initials: 'NS', name: 'Dr. Neha Shah', specialty: 'General medicine', color: 'sand' },
]

function App() {
  return (
    <main className="min-h-screen px-5 py-6 md:px-10 md:py-9">
      <div className="mx-auto max-w-7xl">
        <header className="flex items-center justify-between border-b border-stone-200 pb-5">
          <a className="brand flex items-center gap-3" href="/" aria-label="Voice Clinic home">
            <span className="brand-mark">V</span>
            <span>voice clinic</span>
          </a>
          <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-[0.14em] text-stone-500">
            <span className="status-dot" />
            Local workspace
          </div>
        </header>

        <section className="mt-10 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="eyebrow">Clinic operations</p>
            <h1 className="mt-2 text-4xl font-semibold tracking-tight text-stone-900 md:text-5xl">Appointments</h1>
          </div>
          <p className="max-w-sm text-sm leading-6 text-stone-500">A live view of your voice booking assistant and clinic schedule.</p>
        </section>

        <section className="dashboard-grid mt-8">
          <article className="panel call-panel">
            <div className="flex items-start justify-between">
              <div>
                <p className="eyebrow">Voice assistant</p>
                <h2 className="panel-title mt-2">Test a call</h2>
              </div>
              <span className="pill">Not connected</span>
            </div>
            <p className="mt-3 max-w-sm text-sm leading-6 text-stone-500">Start a browser call to check availability, book or cancel an appointment.</p>
            <div className="call-orb" aria-hidden="true"><span /></div>
            <button className="primary-button" type="button" disabled>Start call <span aria-hidden="true">→</span></button>
            <p className="mt-3 text-center text-xs text-stone-400">Call controls will be enabled when the voice service is connected.</p>
            <div className="transcript mt-7">
              <div className="flex items-center justify-between border-b border-stone-200 pb-3">
                <h3 className="section-title">Live transcript</h3>
                <span className="text-xs text-stone-400">Waiting for call</span>
              </div>
              <div className="transcript-empty">Transcript will appear here during the call.</div>
            </div>
          </article>

          <div className="right-column">
            <article className="panel">
              <div className="flex items-center justify-between">
                <div><p className="eyebrow">Care team</p><h2 className="panel-title mt-2">Doctors</h2></div>
                <span className="count">03</span>
              </div>
              <div className="doctor-list mt-5">
                {doctors.map((doctor) => (
                  <div className="doctor-row" key={doctor.name}>
                    <span className={`avatar ${doctor.color}`}>{doctor.initials}</span>
                    <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium text-stone-800">{doctor.name}</p><p className="mt-1 text-xs text-stone-500">{doctor.specialty}</p></div>
                    <span className="availability">—</span>
                  </div>
                ))}
              </div>
              <p className="mt-4 border-t border-stone-100 pt-3 text-xs text-stone-400">Availability will load from the clinic API.</p>
            </article>

            <article className="panel appointments-panel">
              <div className="flex items-center justify-between">
                <div><p className="eyebrow">Schedule</p><h2 className="panel-title mt-2">Appointments</h2></div>
                <span className="count">00</span>
              </div>
              <div className="empty-state mt-5">
                <span className="empty-icon" aria-hidden="true">＋</span>
                <p className="mt-3 text-sm font-medium text-stone-700">No appointments yet</p>
                <p className="mt-1 text-xs text-stone-400">New bookings will show up here.</p>
              </div>
            </article>
          </div>
        </section>

        <footer className="mt-8 flex flex-col justify-between gap-2 border-t border-stone-200 pt-4 text-xs text-stone-400 sm:flex-row">
          <span>Voice Clinic · Development preview</span>
          <span>Data and calling connect in the next setup phases</span>
        </footer>
      </div>
    </main>
  )
}

export default App
