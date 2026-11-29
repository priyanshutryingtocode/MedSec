import { useCallback, useEffect, useRef, useState } from 'react'
import { PipecatClient } from '@pipecat-ai/client-js'
import { SmallWebRTCTransport } from '@pipecat-ai/small-webrtc-transport'

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

function shortDate(value) {
  if (!value) return ''
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(
    new Date(`${value}T00:00:00`),
  )
}

function localDateKey(date = new Date()) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 10)
}

function elapsedLabel(totalSeconds) {
  const minutes = Math.floor(totalSeconds / 60).toString().padStart(2, '0')
  const seconds = (totalSeconds % 60).toString().padStart(2, '0')
  return `${minutes}:${seconds}`
}

function App() {
  const [doctors, setDoctors] = useState([])
  const [appointments, setAppointments] = useState([])
  const [dataState, setDataState] = useState('loading')
  const [dataError, setDataError] = useState('')
  const [callState, setCallState] = useState('idle')
  const [callError, setCallError] = useState('')
  const [transcript, setTranscript] = useState([])
  const [muted, setMuted] = useState(false)
  const [callSeconds, setCallSeconds] = useState(0)
  const [appointmentQuery, setAppointmentQuery] = useState('')
  const [appointmentStatus, setAppointmentStatus] = useState('booked')
  const clientRef = useRef(null)
  const remoteAudioRef = useRef(null)

  useEffect(() => {
    if (callState !== 'connected') return undefined
    const timer = window.setInterval(() => setCallSeconds((seconds) => seconds + 1), 1000)
    return () => window.clearInterval(timer)
  }, [callState])

  const refreshDashboard = useCallback(async () => {
    try {
      const [doctorResponse, appointmentResponse] = await Promise.all([
        fetch(`${API_BASE}/api/doctors`),
        fetch(`${API_BASE}/api/appointments`),
      ])
      if (!doctorResponse.ok || !appointmentResponse.ok) {
        throw new Error('The clinic API returned an error. Check that the backend is running.')
      }
      const [doctorData, appointmentData] = await Promise.all([
        doctorResponse.json(),
        appointmentResponse.json(),
      ])
      setDoctors(doctorData)
      setAppointments(appointmentData)
      setDataError('')
      setDataState('ready')
    } catch (error) {
      setDataError(error.message || 'Could not load clinic data.')
      setDataState('error')
    }
  }, [])

  useEffect(() => {
    refreshDashboard()
    const events = new EventSource(`${API_BASE}/api/events`)
    const refreshAfterChange = () => refreshDashboard()
    events.addEventListener('appointment_booked', refreshAfterChange)
    events.addEventListener('appointment_cancelled', refreshAfterChange)
    return () => events.close()
  }, [refreshDashboard])

  const addTranscriptLine = useCallback((line) => {
    setTranscript((current) => {
      const existingIndex = current.findIndex((item) => item.id === line.id)
      if (existingIndex === -1) return [...current, line]
      return current.map((item, index) => index === existingIndex ? { ...item, ...line } : item)
    })
  }, [])

  const startCall = async () => {
    setCallError('')
    setCallState('connecting')
    setTranscript([])
    try {
      const client = new PipecatClient({
        transport: new SmallWebRTCTransport(),
        enableCam: false,
        enableMic: true,
        callbacks: {
          onBotReady: () => {
            setCallSeconds(0)
            setMuted(false)
            setCallState('connected')
          },
          onDisconnected: () => {
            clientRef.current = null
            setMuted(false)
            setCallState('idle')
          },
          onError: (message) => {
            const detail = message?.data?.error || message?.data?.message || 'The voice call failed.'
            setCallError(detail)
            setCallState('error')
          },
          onDeviceError: (error) => {
            setCallError(error?.message || 'Microphone access is unavailable.')
            setCallState('error')
          },
          onTrackStarted: (track, participant) => {
            // Pipecat reports local and remote tracks. Only play the bot's audio.
            if (participant?.local || track.kind !== 'audio' || !remoteAudioRef.current) return
            const player = remoteAudioRef.current
            player.srcObject = new MediaStream([track])
            player.play().catch(() => {
              setCallError('The browser blocked audio playback. Click “Enable audio” to hear the assistant.')
            })
          },
          onUserInput: (data) => {
            if (!data?.text) return
            const id = data.final ? `user-${data.timestamp || Date.now()}` : 'user-live'
            addTranscriptLine({ id, speaker: 'You', text: data.text, pending: !data.final })
            if (data.final) {
              setTranscript((current) => current.filter((line) => line.id !== 'user-live'))
            }
          },
          onBotOutput: (data) => {
            if (!data?.text) return
            addTranscriptLine({
              id: `bot-${data.segment_id ?? data.text}`,
              speaker: 'Clinic assistant',
              text: data.text,
              pending: data.spoken_status !== 'completed',
            })
          },
        },
      })
      clientRef.current = client
      await client.connect({
        webrtcRequestParams: { endpoint: `${API_BASE}/api/offer` },
      })
    } catch (error) {
      clientRef.current = null
      setCallError(error.message || 'Could not start the call. Check microphone permission and backend status.')
      setCallState('error')
    }
  }

  const endCall = async () => {
    const client = clientRef.current
    clientRef.current = null
    if (client) await client.disconnect()
    if (remoteAudioRef.current) remoteAudioRef.current.srcObject = null
    setCallState('idle')
    setMuted(false)
  }

  const toggleMute = () => {
    const nextMuted = !muted
    clientRef.current?.enableMic(!nextMuted)
    setMuted(nextMuted)
  }

  const enableAudio = async () => {
    try {
      await remoteAudioRef.current?.play()
      setCallError('')
    } catch {
      setCallError('Audio is still blocked. Check your browser tab’s sound and site permissions.')
    }
  }

  const isCalling = callState === 'connecting' || callState === 'connected'
  const callLabel = callState === 'connecting' ? 'Connecting…' : 'Start call'
  const today = localDateKey()
  const bookedAppointments = appointments.filter((appointment) => appointment.status === 'booked' && appointment.date >= today)
  const todaysAppointments = bookedAppointments.filter((appointment) => appointment.date === today)
  const openSlotCount = doctors.reduce(
    (total, doctor) => total + (doctor.slots || []).filter((slot) => !slot.booked && slot.date >= today).length,
    0,
  )
  const visibleAppointments = appointments.filter((appointment) => {
    if (appointmentStatus !== 'all' && appointment.status !== appointmentStatus) return false
    if (appointmentStatus === 'booked' && appointment.date < today) return false
    const searchable = `${appointment.patient_name || ''} ${appointment.phone || ''} ${appointment.doctor_name || ''}`.toLocaleLowerCase()
    return searchable.includes(appointmentQuery.trim().toLocaleLowerCase())
  })

  return (
    <main className="app-shell min-h-screen px-5 py-6 md:px-10 md:py-9">
      <div className="mx-auto max-w-7xl">
        <audio ref={remoteAudioRef} autoPlay playsInline className="hidden" />
        <header className="masthead flex items-center justify-between border-b border-stone-200 pb-5">
          <a className="brand flex items-center gap-3" href="/" aria-label="Voice Clinic home">
            <span className="brand-mark" aria-hidden="true"><span /></span>
            <span className="brand-name">kindred<span> / </span>clinic</span>
          </a>
          <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-[0.14em] text-stone-500">
            <span className={`status-dot ${dataState === 'ready' ? 'status-dot-ready' : ''}`} />
            {dataState === 'ready' ? 'Clinic API connected' : dataState === 'error' ? 'API unavailable' : 'Connecting to API'}
          </div>
        </header>

        <section className="page-intro mt-10 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="eyebrow"><span className="eyebrow-mark" /> The care desk <span className="intro-date">/ daily view</span></p>
            <h1 className="mt-2 text-4xl font-semibold tracking-tight text-stone-900 md:text-5xl">A little more <em>care,</em><br className="desktop-break" /> a little less admin.</h1>
          </div>
          <p className="intro-note max-w-sm text-sm leading-6 text-stone-500">Your front desk, in good hands. Listen in on the booking line and keep today’s clinic moving.</p>
        </section>

        <section className="desk-stats" aria-label="Clinic overview">
          <div className="desk-stat"><span>Today’s visits</span><strong>{dataState === 'ready' ? String(todaysAppointments.length).padStart(2, '0') : '—'}</strong><small>scheduled for today</small></div>
          <div className="desk-stat"><span>Upcoming bookings</span><strong>{dataState === 'ready' ? String(bookedAppointments.length).padStart(2, '0') : '—'}</strong><small>confirmed appointments</small></div>
          <div className="desk-stat"><span>Open times</span><strong>{dataState === 'ready' ? String(openSlotCount).padStart(2, '0') : '—'}</strong><small>across the care team</small></div>
          <div className="desk-date"><span>LOCAL DATE</span><strong>{new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'long', day: 'numeric' }).format(new Date())}</strong></div>
        </section>

        <section className="dashboard-grid mt-8">
          <article className="panel call-panel">
            <div className="flex items-start justify-between">
              <div>
                <p className="eyebrow"><span className="eyebrow-mark" /> The front desk</p>
                <h2 className="panel-title mt-2">Say hello.</h2>
              </div>
              <span className="pill">{callState === 'connected' ? 'Connected' : callState === 'connecting' ? 'Connecting' : callState === 'error' ? 'Call error' : 'Ready'}</span>
            </div>
            <p className="call-description mt-3 max-w-sm text-sm leading-6 text-stone-500">Ask about a doctor, find a time, or take care of an appointment. Just speak naturally.</p>
            <div className={`call-orb ${callState === 'connected' ? 'call-orb-live' : ''}`} aria-hidden="true"><span /></div>
            {callState === 'connected' ? (
              <div className="call-controls">
                <div className="call-live-label"><span className="call-live-dot" /> LIVE CALL <strong>{elapsedLabel(callSeconds)}</strong></div>
                <div className="call-action-row">
                  <button className={`mute-button ${muted ? 'is-muted' : ''}`} type="button" onClick={toggleMute} aria-pressed={muted}>{muted ? 'Unmute mic' : 'Mute mic'}</button>
                  <button className="end-button" type="button" onClick={endCall}>End call <span aria-hidden="true">×</span></button>
                </div>
              </div>
            ) : (
              <button className="primary-button" type="button" onClick={startCall} disabled={isCalling || dataState !== 'ready'}>
                {callLabel} <span aria-hidden="true">→</span>
              </button>
            )}
            {callError && <p className="mt-3 rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700" role="alert">{callError}</p>}
            {callError.includes('Enable audio') && <button className="mt-2 text-sm font-medium text-teal-800 underline" type="button" onClick={enableAudio}>Enable audio</button>}
            <div className="transcript mt-7">
              <div className="flex items-center justify-between border-b border-stone-200 pb-3">
                <h3 className="section-title">Live transcript</h3>
                <span className="text-xs text-stone-400">{callState === 'connected' ? 'Live' : 'Waiting for call'}</span>
              </div>
              {transcript.length ? (
                <div className="transcript-lines" aria-live="polite">
                  {transcript.map((line) => (
                    <p className="transcript-line" key={line.id}>
                      <span>{line.speaker}</span>{line.text}{line.pending ? '…' : ''}
                    </p>
                  ))}
                </div>
              ) : (
                <div className="transcript-empty">Transcript will appear here during the call.</div>
              )}
            </div>
          </article>

          <div className="right-column">
            <article className="panel">
              <div className="flex items-center justify-between">
                <div><p className="eyebrow"><span className="eyebrow-mark" /> Here for you</p><h2 className="panel-title mt-2">Your care team</h2></div>
                <span className="count">{dataState === 'ready' ? String(doctors.length).padStart(2, '0') : '—'}</span>
              </div>
              {dataState === 'loading' ? <p className="panel-state">Loading doctors and availability…</p> : null}
              {dataState === 'error' ? <p className="panel-state error-state">{dataError}</p> : null}
              {dataState === 'ready' && doctors.length === 0 ? <p className="panel-state">No doctors are configured.</p> : null}
              <div className="doctor-list mt-5">
                {dataState === 'ready' && doctors.map((doctor, index) => {
                  const openSlots = (doctor.slots || []).filter((slot) => !slot.booked && slot.date >= today).slice(0, 2)
                  const colors = ['sage', 'blue', 'sand']
                  return (
                    <div className="doctor-row" key={doctor.id}>
                      <span className={`avatar ${colors[index % colors.length]}`}>{doctor.name.split(' ').slice(-2).map((part) => part[0]).join('')}</span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium text-stone-800">{doctor.name}</p>
                        <p className="mt-1 text-xs text-stone-500">{doctor.speciality}</p>
                        <p className="mt-2 text-xs leading-5 text-stone-500">
                          {openSlots.length ? openSlots.map((slot) => `${shortDate(slot.date)} · ${slot.time}`).join('   /   ') : 'No open slots'}
                        </p>
                      </div>
                      <span className="availability" aria-label={`${openSlots.length} upcoming slots shown`}>{openSlots.length ? '◦' : '—'}</span>
                    </div>
                  )
                })}
              </div>
            </article>

            <article className="panel appointments-panel">
              <div className="flex items-center justify-between">
                <div><p className="eyebrow"><span className="eyebrow-mark" /> On the calendar</p><h2 className="panel-title mt-2">Coming up</h2></div>
                <span className="count">{dataState === 'ready' ? String(bookedAppointments.length).padStart(2, '0') : '—'}</span>
              </div>
              {dataState === 'error' ? <p className="panel-state error-state">{dataError}</p> : null}
              {dataState === 'loading' ? <p className="panel-state">Loading appointments…</p> : null}
              {dataState === 'ready' && appointments.length > 0 ? (
                <div className="appointment-tools">
                  <label className="appointment-search"><span className="sr-only">Search appointments</span><span aria-hidden="true">⌕</span><input value={appointmentQuery} onChange={(event) => setAppointmentQuery(event.target.value)} placeholder="Search name, doctor or phone" /></label>
                  <label className="sr-only" htmlFor="appointment-status">Filter appointments</label>
                  <select id="appointment-status" value={appointmentStatus} onChange={(event) => setAppointmentStatus(event.target.value)}>
                    <option value="booked">Upcoming</option><option value="cancelled">Cancelled</option><option value="all">All bookings</option>
                  </select>
                </div>
              ) : null}
              {dataState === 'ready' && appointments.length === 0 ? (
                <div className="empty-state mt-5">
                  <span className="empty-icon" aria-hidden="true">＋</span>
                  <p className="mt-3 text-sm font-medium text-stone-700">No appointments yet</p>
                  <p className="mt-1 text-xs text-stone-400">New bookings will show up here.</p>
                </div>
              ) : null}
              {dataState === 'ready' && appointments.length > 0 ? (
                <div className="appointment-list mt-5">
                  {visibleAppointments.map((appointment) => (
                    <div className="appointment-row" key={appointment.id}>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium text-stone-800">{appointment.patient_name || appointment.phone}</p>
                        <p className="mt-1 text-xs text-stone-500">{appointment.doctor_name} · {shortDate(appointment.date)} · {appointment.time}</p>
                      </div>
                      <span className={`appointment-status ${appointment.status === 'booked' ? 'is-booked' : ''}`}>{appointment.status}</span>
                    </div>
                  ))}
                  {visibleAppointments.length === 0 ? <p className="panel-state">No bookings match that search.</p> : null}
                </div>
              ) : null}
            </article>
          </div>
        </section>

        <footer className="mt-8 flex flex-col justify-between gap-2 border-t border-stone-200 pt-4 text-xs text-stone-400 sm:flex-row">
          <span>Voice Clinic · Development preview</span>
          <span>Clinic state refreshes when appointments change</span>
        </footer>
      </div>
    </main>
  )
}

export default App
