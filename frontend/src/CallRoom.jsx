import { useEffect } from 'react'

function elapsedLabel(totalSeconds) {
  const minutes = Math.floor(totalSeconds / 60).toString().padStart(2, '0')
  const seconds = (totalSeconds % 60).toString().padStart(2, '0')
  return `${minutes}:${seconds}`
}

function MicrophoneIcon() {
  return <svg aria-hidden="true" viewBox="0 0 20 20"><rect x="7" y="2.5" width="6" height="10" rx="3" /><path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5M7.5 17.5h5" /></svg>
}

function EndCallIcon() {
  return <svg aria-hidden="true" viewBox="0 0 20 20"><path d="M3.2 12.1c4-3.4 9.6-3.4 13.6 0l-1.4 3.2a1.4 1.4 0 0 1-1.7.8l-2.1-.7a1.5 1.5 0 0 1-1-1.4v-.8a6 6 0 0 0-2.8 0v.8a1.5 1.5 0 0 1-1 1.4l-2.1.7a1.4 1.4 0 0 1-1.7-.8z" /></svg>
}

export default function CallRoom({
  roomRef,
  voiceOrbRef,
  transcriptBodyRef,
  callState,
  assistantSpeaking,
  userSpeaking,
  assistantThinking,
  muted,
  callSeconds,
  callError,
  transcript,
  onCancel,
  onMute,
  onEnd,
  onEnableAudio,
}) {
  useEffect(() => {
    const room = roomRef.current
    if (room && !room.open) room.showModal()
    return () => {
      if (room?.open) room.close()
    }
  }, [roomRef])

  const headline = callState === 'connecting'
    ? 'Connecting your line.'
    : callState === 'error'
      ? 'Let’s try that again.'
      : assistantSpeaking
        ? 'A voice in motion.'
        : assistantThinking
          ? 'Finding the right words.'
          : userSpeaking
            ? 'I’m with you.'
            : 'Take your time.'
  const status = callState === 'connecting'
    ? 'Preparing your voice assistant'
    : callState === 'error'
      ? callError
      : assistantSpeaking
        ? 'Your clinic assistant is speaking'
        : assistantThinking
          ? 'Working on that'
          : userSpeaking
            ? 'Listening to you'
            : muted
              ? 'Your microphone is muted'
              : 'Ready when you are'

  return (
    <dialog ref={roomRef} className="call-room" onCancel={onCancel} aria-labelledby="call-room-title">
      <div className="call-room-frame">
        <header className="call-room-header">
          <a className="wordmark" href="/" onClick={(event) => event.preventDefault()}>
            <span className="wordmark-symbol" aria-hidden="true"><i /><i /><i /></span>
            <span>MedSec <b>AI</b></span>
          </a>
          <div className="room-state"><i className={callState === 'connected' ? 'is-live' : ''} />{callState === 'connected' ? 'LIVE SESSION' : callState === 'connecting' ? 'CONNECTING' : 'SESSION ENDED'}<strong>{elapsedLabel(callSeconds)}</strong></div>
        </header>

        <div className="call-room-grid">
          <section className="call-focus">
            <div className="call-heading">
              <p className="section-label">VOICE CONCIERGE <span>—</span> DEMO LINE</p>
              <h2 id="call-room-title">{headline}</h2>
              <p className="call-state-copy" role="status">{status}</p>
            </div>

            <div className="orb-gallery" aria-hidden="true">
              <span className="orb-platform platform-back" />
              <span className="orb-platform platform-front" />
              <div
                ref={voiceOrbRef}
                className={`voice-orb ${callState === 'connected' ? 'is-connected' : ''} ${assistantSpeaking ? 'is-speaking' : ''} ${assistantThinking ? 'is-thinking' : ''} ${userSpeaking ? 'is-listening' : ''} ${muted ? 'is-muted' : ''}`}
              >
                <i className="orb-ring ring-a"><b /></i>
                <i className="orb-ring ring-b"><b /></i>
                <i className="orb-ring ring-c"><b /></i>
                <i className="orb-pearl"><b /><em /></i>
              </div>
              <span className="orb-caption"><i />{assistantSpeaking ? 'SPEAKING' : assistantThinking ? 'THINKING' : userSpeaking ? 'LISTENING' : muted ? 'MICROPHONE MUTED' : callState === 'connected' ? 'READY' : 'VOICE CHANNEL'}</span>
            </div>

            <div className="call-controls">
              {callState === 'connected' ? (
                <>
                  <button className={`call-control mute-control ${muted ? 'is-muted' : ''}`} type="button" onClick={onMute} aria-pressed={muted}>
                    <MicrophoneIcon />{muted ? 'Turn microphone on' : 'Mute microphone'}
                  </button>
                  <button className="call-control end-control" type="button" onClick={onEnd}><EndCallIcon />End call</button>
                </>
              ) : callState === 'connecting' ? (
                <div className="connecting-copy"><span />{status}</div>
              ) : (
                <button className="call-control end-control" type="button" onClick={onEnd}>Return to dashboard</button>
              )}
              {callError.includes('Enable audio') && <button className="enable-audio" type="button" onClick={onEnableAudio}>Enable sound</button>}
            </div>
          </section>

          <aside className="transcript-panel" aria-label="Live call transcript">
            <div className="transcript-header">
              <div><p className="section-label">CONVERSATION</p><h3>On the line</h3></div>
              <span className="transcript-live"><i /> LIVE</span>
            </div>
            <div ref={transcriptBodyRef} className="transcript-body" aria-live="polite">
              {transcript.length ? transcript.map((line) => (
                <div className={`transcript-message ${line.speaker === 'You' ? 'caller-message' : 'assistant-message'}`} key={line.id}>
                  <span>{line.speaker === 'You' ? 'YOU' : 'MEDSEC AI'}</span>
                  <p>{line.text}{line.pending ? <i className="message-pending" /> : null}</p>
                </div>
              )) : (
                <div className="transcript-empty"><span className="transcript-mark" /><strong>The line is open.</strong><p>Say hello whenever you’re ready.</p></div>
              )}
            </div>
            <div className="transcript-note"><span /> DEMO SESSION · SYNTHETIC DATA</div>
          </aside>
        </div>

        <footer className="call-room-footer"><span>MedSec AI</span><span>VOICE APPOINTMENT DESK</span></footer>
      </div>
    </dialog>
  )
}
