import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'

const CallRoom = lazy(() => import('./CallRoom.jsx'))
const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

function dateKey(date = new Date()) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 10)
}

function formatDate(value) {
  if (!value) return ''
  return new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
    .format(new Date(`${value}T00:00:00`))
}

function SearchIcon() {
  return <svg aria-hidden="true" viewBox="0 0 20 20"><circle cx="8.7" cy="8.7" r="5.7" /><path d="m13 13 4 4" /></svg>
}

function ArrowIcon() {
  return <svg aria-hidden="true" viewBox="0 0 20 20"><path d="M3 10h13M10 4l6 6-6 6" /></svg>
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
  const [assistantSpeaking, setAssistantSpeaking] = useState(false)
  const [visualizerVersion, setVisualizerVersion] = useState(0)
  const [callSeconds, setCallSeconds] = useState(0)
  const [appointmentQuery, setAppointmentQuery] = useState('')
  const [appointmentStatus, setAppointmentStatus] = useState('booked')

  const clientRef = useRef(null)
  const remoteAudioRef = useRef(null)
  const callRoomRef = useRef(null)
  const transcriptBodyRef = useRef(null)
  const voiceOrbRef = useRef(null)
  const audioContextRef = useRef(null)
  const botAnalyserRef = useRef(null)
  const micAnalyserRef = useRef(null)
  const micSourceRef = useRef(null)
  const visualizerFrameRef = useRef(null)

  const ensureAudioGraph = async () => {
    const player = remoteAudioRef.current
    const AudioContextClass = window.AudioContext || window.webkitAudioContext
    if (!player || !AudioContextClass) return
    if (!audioContextRef.current) {
      const context = new AudioContextClass()
      const source = context.createMediaElementSource(player)
      const analyser = context.createAnalyser()
      analyser.fftSize = 128
      source.connect(analyser)
      analyser.connect(context.destination)
      audioContextRef.current = context
      botAnalyserRef.current = analyser
    }
    if (audioContextRef.current.state === 'suspended') await audioContextRef.current.resume()
  }

  const attachMicVisualizer = (track) => {
    const context = audioContextRef.current
    if (!context) return
    micSourceRef.current?.disconnect()
    const source = context.createMediaStreamSource(new MediaStream([track]))
    const analyser = context.createAnalyser()
    analyser.fftSize = 128
    source.connect(analyser)
    micSourceRef.current = source
    micAnalyserRef.current = analyser
  }

  const callRoomOpen = callState === 'connecting' || callState === 'connected' || callState === 'error'
  const isCalling = callState === 'connecting' || callState === 'connected'
  const today = dateKey()
  const bookedAppointments = appointments.filter((item) => item.status === 'booked' && item.date >= today)
  const todaysAppointments = bookedAppointments.filter((item) => item.date === today)
  const openSlotCount = doctors.reduce(
    (total, doctor) => total + (doctor.slots || []).filter((slot) => !slot.booked && slot.date >= today).length,
    0,
  )
  const visibleAppointments = appointments.filter((item) => {
    if (appointmentStatus !== 'all' && item.status !== appointmentStatus) return false
    if (appointmentStatus === 'booked' && item.date < today) return false
    const searchable = `${item.patient_name || ''} ${item.phone || ''} ${item.doctor_name || ''}`.toLocaleLowerCase()
    return searchable.includes(appointmentQuery.trim().toLocaleLowerCase())
  })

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
    events.addEventListener('appointment_booked', refreshDashboard)
    events.addEventListener('appointment_cancelled', refreshDashboard)
    events.addEventListener('appointment_rescheduled', refreshDashboard)
    return () => events.close()
  }, [refreshDashboard])

  useEffect(() => {
    if (!callRoomOpen || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined
    const analysers = [micAnalyserRef.current, botAnalyserRef.current].filter(Boolean)
    if (!analysers.length) return undefined
    const buffers = analysers.map((analyser) => new Uint8Array(analyser.fftSize))
    let lastWrite = 0
    const sample = (timestamp) => {
      let level = 0
      analysers.forEach((analyser, index) => {
        analyser.getByteTimeDomainData(buffers[index])
        const rms = Math.sqrt(buffers[index].reduce((sum, value) => sum + ((value - 128) / 128) ** 2, 0) / buffers[index].length)
        level = Math.max(level, Math.min(1, rms * 3.2))
      })
      if (timestamp - lastWrite > 55 && voiceOrbRef.current) {
        voiceOrbRef.current.style.setProperty('--voice-glow', `${Math.round(20 + level * 48)}px`)
        voiceOrbRef.current.style.setProperty('--voice-scale', (1 + level * 0.1).toFixed(3))
        lastWrite = timestamp
      }
      visualizerFrameRef.current = window.requestAnimationFrame(sample)
    }
    visualizerFrameRef.current = window.requestAnimationFrame(sample)
    return () => {
      if (visualizerFrameRef.current) window.cancelAnimationFrame(visualizerFrameRef.current)
      voiceOrbRef.current?.style.setProperty('--voice-glow', '20px')
      voiceOrbRef.current?.style.setProperty('--voice-scale', '1')
    }
  }, [callRoomOpen, callState, visualizerVersion])

  useEffect(() => {
    if (callState !== 'connected') return undefined
    const timer = window.setInterval(() => setCallSeconds((seconds) => seconds + 1), 1000)
    return () => window.clearInterval(timer)
  }, [callState])

  useEffect(() => {
    if (transcriptBodyRef.current) {
      transcriptBodyRef.current.scrollTop = transcriptBodyRef.current.scrollHeight
    }
  }, [transcript])

  const addTranscriptLine = useCallback((line) => {
    setTranscript((current) => {
      const index = current.findIndex((item) => item.id === line.id)
      if (index < 0) return [...current, line]
      return current.map((item, itemIndex) => itemIndex === index ? { ...item, ...line } : item)
    })
  }, [])

  const startCall = async () => {
    setCallError('')
    setCallState('connecting')
    setCallSeconds(0)
    setAssistantSpeaking(false)
    setTranscript([])
    try {
      const audioSetup = ensureAudioGraph().catch(() => {})
      const [{ PipecatClient }, { SmallWebRTCTransport }] = await Promise.all([
        import('@pipecat-ai/client-js'),
        import('@pipecat-ai/small-webrtc-transport'),
        audioSetup,
      ])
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
            setAssistantSpeaking(false)
            if (remoteAudioRef.current) remoteAudioRef.current.srcObject = null
            micSourceRef.current?.disconnect()
            micSourceRef.current = null
            micAnalyserRef.current = null
            audioContextRef.current?.suspend().catch(() => {})
            setCallState('idle')
          },
          onBotStartedSpeaking: () => setAssistantSpeaking(true),
          onBotStoppedSpeaking: () => setAssistantSpeaking(false),
          onError: (message) => {
            setCallError(message?.data?.error || message?.data?.message || 'The voice call failed.')
            setCallState('error')
          },
          onDeviceError: (error) => {
            setCallError(error?.message || 'Microphone access is unavailable.')
            setCallState('error')
          },
          onTrackStarted: (track, participant) => {
            if (track.kind !== 'audio') return
            if (participant?.local) {
              attachMicVisualizer(track)
              setVisualizerVersion((version) => version + 1)
              return
            }
            if (!remoteAudioRef.current) return
            const player = remoteAudioRef.current
            player.srcObject = new MediaStream([track])
            player.play().then(() => {
              if (audioContextRef.current?.state === 'suspended') {
                setCallError('Audio is waiting for browser permission. Click “Enable audio” to hear the assistant.')
              }
            }).catch(() => {
              setCallError('The browser blocked audio playback. Click “Enable audio” to hear the assistant.')
            })
          },
          onUserInput: (data) => {
            if (!data?.text) return
            const id = data.final ? `user-${data.timestamp || Date.now()}` : 'user-live'
            addTranscriptLine({ id, speaker: 'You', text: data.text, pending: !data.final })
            if (data.final) setTranscript((current) => current.filter((line) => line.id !== 'user-live'))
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
      await client.connect({ webrtcRequestParams: { endpoint: `${API_BASE}/api/offer` } })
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
    micSourceRef.current?.disconnect()
    micSourceRef.current = null
    micAnalyserRef.current = null
    audioContextRef.current?.suspend().catch(() => {})
    setAssistantSpeaking(false)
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
      await ensureAudioGraph()
      await remoteAudioRef.current?.play()
      setCallError('')
    } catch {
      setCallError('Audio is still blocked. Check your browser tab’s sound and site permissions.')
    }
  }

  const handleRoomCancel = (event) => {
    event.preventDefault()
    endCall()
  }

  const statusLabel = dataState === 'ready' ? 'Live data' : dataState === 'error' ? 'Connection issue' : 'Connecting'
  const formattedToday = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric' }).format(new Date())
  const callStatus = callState === 'connected' ? 'On a call' : callState === 'connecting' ? 'Connecting' : callState === 'error' ? 'Needs attention' : 'Ready when you are'

  return (
    <div className="site-shell">
      <audio ref={remoteAudioRef} autoPlay playsInline className="audio-output" />
      {callRoomOpen && (
        <Suspense fallback={<div className="room-loading" role="status">Opening the voice room…</div>}>
          <CallRoom
            roomRef={callRoomRef}
            voiceOrbRef={voiceOrbRef}
            transcriptBodyRef={transcriptBodyRef}
            callState={callState}
            assistantSpeaking={assistantSpeaking}
            muted={muted}
            callSeconds={callSeconds}
            callError={callError}
            transcript={transcript}
            onCancel={handleRoomCancel}
            onMute={toggleMute}
            onEnd={endCall}
            onEnableAudio={enableAudio}
          />
        </Suspense>
      )}

      <header className="topbar">
        <a className="wordmark" href="/" aria-label="Kindred Clinic home">
          <span className="wordmark-symbol" aria-hidden="true"><i /><i /><i /></span>
          <span>kindred <b>clinic</b></span>
        </a>
        <nav className="topnav" aria-label="Main navigation">
          <a className="selected" href="#overview">Overview</a>
          <a href="#appointments">Appointments</a>
          <a href="#care-team">Care team</a>
        </nav>
        <div className="connection-state"><i className={dataState === 'ready' ? 'online' : dataState === 'error' ? 'offline' : ''} /><span>{statusLabel}</span></div>
      </header>

      <main id="overview" className="dashboard">
        <section className="welcome-row">
          <div className="welcome-copy">
            <p className="date-line">{formattedToday} <span>·</span> Your clinic desk</p>
            <h1>Thoughtful care,<br /><em>beautifully in sync.</em></h1>
            <p className="welcome-note">A quieter view of the day, with your voice concierge close at hand.</p>
          </div>
          <div className="daily-summary" aria-label="Today at the clinic">
            <div><span>VISITS TODAY</span><strong>{dataState === 'ready' ? String(todaysAppointments.length).padStart(2, '0') : '—'}</strong></div>
            <div><span>OPEN TIMES</span><strong>{dataState === 'ready' ? String(openSlotCount).padStart(2, '0') : '—'}</strong></div>
          </div>
        </section>

        <section className="main-grid">
          <article className="voice-card">
            <div className="voice-card-copy">
              <div className="voice-status"><i className={callState === 'connected' ? 'is-live' : ''} />{callStatus}</div>
              <h2>Your front desk,<br />in a familiar voice.</h2>
              <p>Find a doctor, explore available times, or take care of an appointment by speaking naturally.</p>
              {callError && callState === 'idle' && <p className="inline-error" role="alert">{callError}</p>}
              <button className="voice-button" type="button" onClick={startCall} disabled={isCalling || dataState !== 'ready'}>
                {callState === 'connecting' ? 'Preparing your call' : 'Start a voice call'}<ArrowIcon />
              </button>
              <span className="voice-caption">MICROPHONE ACCESS REQUIRED</span>
            </div>
            <div className="still-life" aria-hidden="true">
              <div className="still-platform" />
              <div className="still-orbit orbit-outer" />
              <div className="still-orbit orbit-inner" />
              <div className="still-pearl"><i /></div>
              <span className="still-label">VOICE<br />CONCIERGE</span>
            </div>
            <div className="voice-card-footer"><span>KINDRED CLINIC</span><span>YOUR DAY, IN GOOD HANDS</span></div>
          </article>

          <section id="appointments" className="appointments-panel" aria-labelledby="appointments-title">
            <div className="section-heading">
              <div><p className="section-label">THE DAILY SCHEDULE</p><h2 id="appointments-title">Appointments</h2></div>
              <span className="section-count">{dataState === 'ready' ? String(bookedAppointments.length).padStart(2, '0') : '—'}</span>
            </div>

            {dataState === 'error' && <p className="inline-error" role="alert">{dataError}</p>}
            {dataState === 'loading' && <div className="schedule-skeleton" aria-label="Loading appointments"><i /><i /><i /></div>}

            {dataState === 'ready' && appointments.length > 0 && (
              <div className="appointment-tools">
                <label className="search-field"><span className="visually-hidden">Search appointments</span><SearchIcon /><input value={appointmentQuery} onChange={(event) => setAppointmentQuery(event.target.value)} placeholder="Find a patient or doctor" /></label>
                <label className="visually-hidden" htmlFor="appointment-status">Filter appointments</label>
                <select id="appointment-status" value={appointmentStatus} onChange={(event) => setAppointmentStatus(event.target.value)}>
                  <option value="booked">Upcoming</option><option value="cancelled">Cancelled</option><option value="all">All</option>
                </select>
              </div>
            )}

            {dataState === 'ready' && appointments.length === 0 && (
              <div className="schedule-empty"><span className="empty-rule" /><strong>Your schedule is clear.</strong><p>New bookings will appear here as soon as they’re made.</p></div>
            )}
            {dataState === 'ready' && appointments.length > 0 && (
              <div className="appointment-list">
                {visibleAppointments.map((item) => (
                  <article className="appointment-row" key={item.id}>
                    <div className="appointment-date"><strong>{item.date ? new Date(`${item.date}T00:00:00`).getDate().toString().padStart(2, '0') : '—'}</strong><span>{item.date ? new Intl.DateTimeFormat(undefined, { month: 'short' }).format(new Date(`${item.date}T00:00:00`)).toUpperCase() : ''}</span></div>
                    <div className="appointment-detail"><strong>{item.patient_name || item.phone}</strong><span>{item.doctor_name} <i /> {formatDate(item.date)} <i /> {item.time}</span></div>
                    <span className={`appointment-state ${item.status === 'booked' ? 'booked' : ''}`}>{item.status}</span>
                  </article>
                ))}
                {visibleAppointments.length === 0 && <p className="no-results">No appointments match that search.</p>}
              </div>
            )}
          </section>
        </section>

        <section id="care-team" className="care-section" aria-labelledby="care-team-title">
          <div className="section-heading care-heading">
            <div><p className="section-label">HERE FOR YOUR PATIENTS</p><h2 id="care-team-title">The care team</h2></div>
            <span className="care-total">{dataState === 'ready' ? `${doctors.length} clinicians` : ''}</span>
          </div>
          {dataState === 'error' && <p className="inline-error" role="alert">{dataError}</p>}
          {dataState === 'loading' && <div className="doctor-skeleton" aria-label="Loading care team"><i /><i /><i /></div>}
          {dataState === 'ready' && doctors.length === 0 && <p className="quiet-note">No clinicians are configured yet.</p>}
          <div className="doctor-grid">
            {dataState === 'ready' && doctors.map((doctor, index) => {
              const openSlots = (doctor.slots || []).filter((slot) => !slot.booked && slot.date >= today).slice(0, 2)
              const initials = doctor.name.split(' ').slice(-2).map((part) => part[0]).join('')
              return (
                <article className="doctor-item" key={doctor.id}>
                  <div className={`doctor-monogram tone-${index % 4}`}>{initials}</div>
                  <div className="doctor-info"><h3>{doctor.name}</h3><p>{doctor.speciality}</p><span>{openSlots.length ? `Next opening · ${formatDate(openSlots[0].date)}, ${openSlots[0].time}` : 'No upcoming openings'}</span></div>
                  <i className={`availability-dot ${openSlots.length ? 'available' : ''}`} aria-label={openSlots.length ? 'Appointments available' : 'No appointments available'} />
                </article>
              )
            })}
          </div>
        </section>

        <footer className="page-footer"><span>kindred clinic <i /> A local demonstration with synthetic data</span><span>Live schedule updates enabled</span></footer>
      </main>
    </div>
  )
}

export default App
