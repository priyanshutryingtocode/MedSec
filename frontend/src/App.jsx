import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { AppToolbar, MobileNavigation, Sidebar } from './components/AppNavigation.jsx'
import {
  AppointmentsPage as AppointmentView,
  CallHistoryPage as CallsView,
  CareTeamPage as CareTeamView,
  OverviewPage as OverviewView,
  VoiceDeskPage as VoiceDeskView,
} from './components/ClinicPages.jsx'
import { PAGE_COPY, dateKey, formatDate } from './components/ClinicComponents.jsx'

const CallRoom = lazy(() => import('./CallRoom.jsx'))
const API_BASE = import.meta.env.VITE_API_BASE_URL
  ?? (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '')

function App() {
  const [theme, setTheme] = useState(() => window.localStorage.getItem('medsec-theme') === 'dark' ? 'dark' : 'light')
  const [doctors, setDoctors] = useState([])
  const [appointments, setAppointments] = useState([])
  const [calls, setCalls] = useState([])
  const [callsState, setCallsState] = useState('idle')
  const [callsError, setCallsError] = useState('')
  const [dataState, setDataState] = useState('loading')
  const [dataError, setDataError] = useState('')
  const [callState, setCallState] = useState('idle')
  const [callError, setCallError] = useState('')
  const [transcript, setTranscript] = useState([])
  const [muted, setMuted] = useState(false)
  const [assistantSpeaking, setAssistantSpeaking] = useState(false)
  const [userSpeaking, setUserSpeaking] = useState(false)
  const [assistantThinking, setAssistantThinking] = useState(false)
  const [visualizerVersion, setVisualizerVersion] = useState(0)
  const [callSeconds, setCallSeconds] = useState(0)
  const [appointmentQuery, setAppointmentQuery] = useState('')
  const [appointmentStatus, setAppointmentStatus] = useState('upcoming')
  const [completingAppointmentId, setCompletingAppointmentId] = useState('')
  const [appointmentActionError, setAppointmentActionError] = useState('')
  const [activeView, setActiveView] = useState(() => {
    const view = window.location.hash.slice(1)
    return PAGE_COPY[view] ? view : 'overview'
  })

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

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    window.localStorage.setItem('medsec-theme', theme)
  }, [theme])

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
  const sortedUpcoming = [...bookedAppointments].sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`))
  const openSlotCount = doctors.reduce(
    (total, doctor) => total + (doctor.slots || []).filter((slot) => !slot.booked && slot.date >= today).length,
    0,
  )
  const visibleAppointments = appointments.flatMap((item) => {
    const isPast = item.status === 'completed' || (item.status === 'booked' && item.date < today)
    if (appointmentStatus === 'upcoming' && (item.status !== 'booked' || isPast)) return []
    if (appointmentStatus === 'past' && !isPast) return []
    if (appointmentStatus === 'completed' && item.status !== 'completed') return []
    if (appointmentStatus === 'rescheduled' && item.status !== 'rescheduled') return []
    if (appointmentStatus === 'cancelled' && item.status !== 'cancelled') return []
    const searchable = `${item.patient_name || ''} ${item.phone || ''} ${item.doctor_name || ''} ${item.speciality || ''}`.toLocaleLowerCase()
    if (!searchable.includes(appointmentQuery.trim().toLocaleLowerCase())) return []
    return [item]
  }).sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`))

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

  const refreshCalls = useCallback(async () => {
    setCallsState((current) => current === 'idle' ? 'loading' : current)
    try {
      const response = await fetch(`${API_BASE}/api/calls?limit=50`)
      if (!response.ok) throw new Error('Call history could not be loaded.')
      setCalls(await response.json())
      setCallsError('')
      setCallsState('ready')
    } catch (error) {
      setCallsError(error.message || 'Call history could not be loaded.')
      setCallsState('error')
    }
  }, [])

  useEffect(() => {
    refreshDashboard()
    const events = new EventSource(`${API_BASE}/api/events`)
    events.addEventListener('appointment_booked', refreshDashboard)
    events.addEventListener('appointment_cancelled', refreshDashboard)
    events.addEventListener('appointment_rescheduled', refreshDashboard)
    events.addEventListener('appointment_completed', refreshDashboard)
    return () => events.close()
  }, [refreshDashboard])

  useEffect(() => {
    if (activeView !== 'calls') return undefined
    refreshCalls()
    const timer = window.setInterval(refreshCalls, 10_000)
    return () => window.clearInterval(timer)
  }, [activeView, refreshCalls])

  useEffect(() => {
    const syncView = () => {
      const view = window.location.hash.slice(1)
      setActiveView(PAGE_COPY[view] ? view : 'overview')
    }
    window.addEventListener('popstate', syncView)
    window.addEventListener('hashchange', syncView)
    return () => {
      window.removeEventListener('popstate', syncView)
      window.removeEventListener('hashchange', syncView)
    }
  }, [])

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
    setUserSpeaking(false)
    setAssistantThinking(false)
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
            setUserSpeaking(false)
            setAssistantThinking(false)
            if (remoteAudioRef.current) remoteAudioRef.current.srcObject = null
            micSourceRef.current?.disconnect()
            micSourceRef.current = null
            micAnalyserRef.current = null
            audioContextRef.current?.suspend().catch(() => {})
            setCallState('idle')
            refreshDashboard()
          },
          onVadUserStartedSpeaking: () => {
            setUserSpeaking(true)
            setAssistantThinking(false)
            setAssistantSpeaking(false)
          },
          onVadUserStoppedSpeaking: () => {
            setUserSpeaking(false)
            setAssistantThinking(true)
          },
          onBotStartedSpeaking: () => {
            setAssistantSpeaking(true)
            setUserSpeaking(false)
            setAssistantThinking(false)
          },
          onBotStoppedSpeaking: () => {
            setAssistantSpeaking(false)
            setAssistantThinking(false)
          },
          onError: (message) => {
            setUserSpeaking(false)
            setAssistantThinking(false)
            setCallError(message?.data?.error || message?.data?.message || 'The voice call failed.')
            setCallState('error')
          },
          onDeviceError: (error) => {
            setUserSpeaking(false)
            setAssistantThinking(false)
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
            if (data.final) {
              setTranscript((current) => current.filter((line) => line.id !== 'user-live'))
              setUserSpeaking(false)
              setAssistantThinking(true)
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
      await client.startBotAndConnect({
        endpoint: `${API_BASE}/api/start`,
        requestData: { transport: 'webrtc' },
      })
    } catch (error) {
      clientRef.current = null
      setUserSpeaking(false)
      setAssistantThinking(false)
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
    setUserSpeaking(false)
    setAssistantThinking(false)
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

  const navigate = (event, view) => {
    event.preventDefault()
    if (view === activeView) return
    window.history.pushState({}, '', `#${view}`)
    setActiveView(view)
    window.scrollTo({ top: 0, behavior: 'instant' })
  }

  const statusLabel = dataState === 'ready' ? 'Live data' : dataState === 'error' ? 'Connection issue' : 'Connecting'
  const formattedToday = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric' }).format(new Date())
  const callStatus = callState === 'connected' ? 'On a call' : callState === 'connecting' ? 'Connecting' : callState === 'error' ? 'Needs attention' : 'Ready when you are'
  const pageCopy = PAGE_COPY[activeView] || PAGE_COPY.overview
  const appointmentCounts = {
    upcoming: bookedAppointments.length,
    past: appointments.filter((item) => item.status === 'completed' || (item.status === 'booked' && item.date < today)).length,
    completed: appointments.filter((item) => item.status === 'completed').length,
    rescheduled: appointments.filter((item) => item.status === 'rescheduled').length,
    cancelled: appointments.filter((item) => item.status === 'cancelled').length,
    all: appointments.length,
  }

  const completeAppointment = async (appointmentId) => {
    setCompletingAppointmentId(appointmentId)
    setAppointmentActionError('')
    try {
      const response = await fetch(`${API_BASE}/api/appointments/${appointmentId}/complete`, { method: 'POST' })
      if (!response.ok) {
        const body = await response.json().catch(() => ({}))
        throw new Error(body.detail || 'Could not mark this appointment completed.')
      }
      await refreshDashboard()
    } catch (error) {
      setAppointmentActionError(error.message || 'Could not mark this appointment completed.')
    } finally {
      setCompletingAppointmentId('')
    }
  }

  return (
    <div className="app-shell">
      <audio ref={remoteAudioRef} autoPlay playsInline className="audio-output" />
      {callRoomOpen && (
        <Suspense fallback={<div className="room-loading" role="status">Opening the voice room…</div>}>
          <CallRoom
            roomRef={callRoomRef}
            voiceOrbRef={voiceOrbRef}
            transcriptBodyRef={transcriptBodyRef}
            callState={callState}
            assistantSpeaking={assistantSpeaking}
            userSpeaking={userSpeaking}
            assistantThinking={assistantThinking}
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

      <Sidebar activeView={activeView} onNavigate={navigate} isCalling={isCalling} dataState={dataState} statusLabel={statusLabel} />
      <div className="app-main">
        <AppToolbar
          formattedToday={formattedToday}
          dataState={dataState}
          statusLabel={statusLabel}
          onRefresh={refreshDashboard}
          onStartCall={startCall}
          isCalling={isCalling}
          callStatus={callStatus}
          theme={theme}
          onToggleTheme={() => setTheme((current) => current === 'dark' ? 'light' : 'dark')}
        />
        <main className="workspace-content">
          <header className="page-heading">
            <div><h1>{pageCopy[0]}</h1><p>{pageCopy[1]}</p></div>
            {activeView === 'overview' && <span className="today-date">{formatDate(today, { month: 'long', day: 'numeric', year: 'numeric' })}</span>}
          </header>
          {dataState === 'error' && <div className="data-error" role="alert"><span>{dataError}</span><button type="button" onClick={refreshDashboard}>Try again</button></div>}

          {activeView === 'overview' && <OverviewView
            dataState={dataState}
            todaysAppointments={todaysAppointments}
            bookedAppointments={bookedAppointments}
            doctors={doctors}
            openSlotCount={openSlotCount}
            today={today}
            callStatus={callStatus}
            isCalling={isCalling}
            callError={callError}
            callState={callState}
            onStartCall={startCall}
            onNavigate={navigate}
          />}
          {activeView === 'appointments' && <AppointmentView
            dataState={dataState}
            visibleAppointments={visibleAppointments}
            appointmentQuery={appointmentQuery}
            setAppointmentQuery={setAppointmentQuery}
            appointmentStatus={appointmentStatus}
            setAppointmentStatus={setAppointmentStatus}
            appointmentCounts={appointmentCounts}
            onComplete={completeAppointment}
            completingAppointmentId={completingAppointmentId}
            actionError={appointmentActionError}
          />}
          {activeView === 'care-team' && <CareTeamView dataState={dataState} doctors={doctors} today={today} />}
          {activeView === 'calls' && <CallsView callsState={callsState} calls={calls} callsError={callsError} onRefresh={refreshCalls} />}
          {activeView === 'voice' && <VoiceDeskView
            callStatus={callStatus}
            isCalling={isCalling}
            callError={callError}
            callState={callState}
            dataState={dataState}
            onStartCall={startCall}
          />}
        </main>
      </div>
      <MobileNavigation activeView={activeView} onNavigate={navigate} />
    </div>
  )
}

export default App
