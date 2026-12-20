import { useState, useEffect, useRef } from 'react'
import { useConnectionState, useRoomContext, useRemoteParticipants, useTracks } from '@livekit/components-react'
import { ConnectionState, Track, Participant, RoomEvent } from 'livekit-client'
import type { VideoTrack } from 'livekit-client'
import { AudioVisualizer } from './AudioVisualizer'
import { Transcript } from './Transcript'
import { VideoRenderer } from './VideoRenderer'
import type { AgentState } from '../types'

interface CallInterfaceProps {
  onEndInterview: () => void
  onShowReport: (roomName: string) => void
  roomName: string
}

export function CallInterface({ onShowReport, roomName }: CallInterfaceProps) {
  const connectionState = useConnectionState()
  const room = useRoomContext()
  const remoteParticipants = useRemoteParticipants()
  const allTracks = useTracks(
    [Track.Source.Camera, Track.Source.Microphone],
    { onlySubscribed: true },
  )

  const [agentState, setAgentState] = useState<AgentState>('initializing')
  const [isLocalMicEnabled, setIsLocalMicEnabled] = useState(false)
  const [micError, setMicError] = useState('')
  const [micBusy, setMicBusy] = useState(false)
  const micRequest = useRef(false)
  const [isLocalCameraEnabled, setIsLocalCameraEnabled] = useState(false)
  const [isTranscriptOpen, setIsTranscriptOpen] = useState(false)
  const [interviewComplete, setInterviewComplete] = useState(false)
  const [agentSeen, setAgentSeen] = useState(false)
  const [isEnding, setIsEnding] = useState(false)
  const endingRef = useRef(false)
  const interviewCompleteRef = useRef(false)
  const agentGoneTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  useEffect(() => {
    interviewCompleteRef.current = interviewComplete
  }, [interviewComplete])

  const handleEndInterview = async () => {
    if (endingRef.current) return
    endingRef.current = true
    setIsEnding(true)
    try {
      const quitPayload = new TextEncoder().encode(
        JSON.stringify({ type: 'quit', topic: 'interview.control' }),
      )
      await room.localParticipant.publishData(quitPayload, {
        reliable: true,
        topic: 'interview.control',
      })
      await new Promise<void>((resolve) => {
        if (interviewCompleteRef.current) {
          resolve()
          return
        }
        const timeout = setTimeout(() => {
          clearInterval(checkComplete)
          resolve()
        }, 3000)
        const checkComplete = setInterval(() => {
          if (interviewCompleteRef.current) {
            clearInterval(checkComplete)
            clearTimeout(timeout)
            resolve()
          }
        }, 100)
      })
    } catch (error) {
      console.error('Error publishing quit message:', error)
    } finally {
      try {
        await room.disconnect()
      } catch {
        // Ignore disconnect errors when leaving the call
      }
      onShowReport(roomName)
    }
  }

  useEffect(() => {
    const handleBeforeUnload = async () => {
      try {
        if (room && connectionState === ConnectionState.Connected) {
          await room.disconnect()
        }
      } catch {
        // Ignore unload disconnect errors
      }
    }
    window.addEventListener('beforeunload', handleBeforeUnload)
    return () => window.removeEventListener('beforeunload', handleBeforeUnload)
  }, [room, connectionState])

  useEffect(() => {
    if (!room) return
    const handleData = (
      payload: Uint8Array,
      _participant: unknown,
      _kind: unknown,
      topic?: string,
    ) => {
      if (topic !== 'interview.status') return
      try {
        const data = JSON.parse(new TextDecoder().decode(payload))
        if (data.type === 'interview_complete') setInterviewComplete(true)
      } catch (e) {
        console.warn('Failed to parse interview.status:', e)
      }
    }
    room.on(RoomEvent.DataReceived, handleData)
    return () => {
      room.off(RoomEvent.DataReceived, handleData)
    }
  }, [room])

  const agentParticipant = remoteParticipants.find((p: Participant) => {
    if (p.isAgent) return true
    if (p.metadata?.includes('agent')) return true
    const kind = (p as unknown as { kind?: string }).kind
    if (kind === 'agent' || kind === 'AGENT') return true
    const identity = p.identity?.toLowerCase() || ''
    const name = p.name?.toLowerCase() || ''
    return identity.includes('agent') || name.includes('agent')
  })

  useEffect(() => {
    if (agentParticipant && !agentSeen) {
      setAgentSeen(true)
    }
  }, [agentParticipant, agentSeen])

  useEffect(() => {
    if (agentSeen && !interviewComplete) {
      let intervalId: ReturnType<typeof setInterval> | undefined
      const checkAgent = () => {
        const agentStillHere = remoteParticipants.some((p) => {
          const kind = (p as unknown as { kind?: string }).kind
          return (
            p.isAgent ||
            p.metadata?.includes('agent') ||
            kind === 'agent' ||
            kind === 'AGENT' ||
            p.identity?.toLowerCase().includes('agent') ||
            p.name?.toLowerCase().includes('agent')
          )
        })
        if (!agentStillHere) setInterviewComplete(true)
      }
      agentGoneTimerRef.current = setTimeout(() => {
        intervalId = setInterval(checkAgent, 1000)
        checkAgent()
      }, 3000)
      return () => {
        if (agentGoneTimerRef.current) clearTimeout(agentGoneTimerRef.current)
        if (intervalId) clearInterval(intervalId)
      }
    }
  }, [remoteParticipants, agentSeen, interviewComplete])

  const localVideoTrack = allTracks.find(
    (t) => t.participant.isLocal && t.source === Track.Source.Camera,
  )?.publication?.track as VideoTrack | undefined
  const agentVideoTrack = allTracks.find(
    (t) => t.participant.sid === agentParticipant?.sid && t.source === Track.Source.Camera,
  )?.publication?.track as VideoTrack | undefined
  const agentAudioTrack = allTracks.find(
    (t) => t.participant.sid === agentParticipant?.sid && t.source === Track.Source.Microphone,
  )?.publication?.track

  useEffect(() => {
    if (connectionState === ConnectionState.Connected && room) {
      void enableMicrophone(true)
      room.localParticipant.setCameraEnabled(true).then(() => setIsLocalCameraEnabled(true)).catch(console.error)
    }
  }, [connectionState, room])

  async function enableMicrophone(enabled: boolean) {
    if (micRequest.current) return
    micRequest.current = true
    setMicBusy(true)
    setMicError('')
    try {
      await room.localParticipant.setMicrophoneEnabled(enabled)
      setIsLocalMicEnabled(room.localParticipant.isMicrophoneEnabled)
    } catch (error) {
      setIsLocalMicEnabled(room.localParticipant.isMicrophoneEnabled)
      const name = error instanceof Error ? error.name : ''
      setMicError(name === 'NotAllowedError' ? 'Microphone permission was denied. Allow microphone access in your browser, then click Enable microphone.'
        : name === 'NotFoundError' ? 'No microphone was found. Connect a microphone, then try again.'
        : name === 'NotReadableError' ? 'The microphone could not be opened. Check whether another app is using it, then try again.'
        : 'The microphone could not be published. Check your microphone and connection, then try again.')
      console.error('[Microphone] enable/publish failed', error)
    } finally {
      micRequest.current = false
      setMicBusy(false)
    }
  }

  useEffect(() => {
    const syncMicrophone = () => setIsLocalMicEnabled(room.localParticipant.isMicrophoneEnabled)
    room.on(RoomEvent.LocalTrackPublished, syncMicrophone)
    room.on(RoomEvent.LocalTrackUnpublished, syncMicrophone)
    room.on(RoomEvent.TrackMuted, syncMicrophone)
    room.on(RoomEvent.TrackUnmuted, syncMicrophone)
    syncMicrophone()
    return () => {
      room.off(RoomEvent.LocalTrackPublished, syncMicrophone)
      room.off(RoomEvent.LocalTrackUnpublished, syncMicrophone)
      room.off(RoomEvent.TrackMuted, syncMicrophone)
      room.off(RoomEvent.TrackUnmuted, syncMicrophone)
    }
  }, [room])

  useEffect(() => {
    if (agentParticipant) {
      const updateAgentState = () => {
        const state = agentParticipant.attributes?.['lk.agent.state'] as AgentState
        if (state) setAgentState(state)
      }
      updateAgentState()
      agentParticipant.on('attributesChanged', updateAgentState)
      return () => {
        agentParticipant.off('attributesChanged', updateAgentState)
      }
    }
  }, [agentParticipant])

  return (
    <div className={`call-interface ${isTranscriptOpen ? 'with-transcript' : ''}`}>
      <div className="header-bar">
        <div className="call-header">
          <div className="header-content">
            <h1 className="call-title">AI-Powered System Design Interview</h1>
            <div className="connection-badge">
              <span
                className={`connection-dot ${
                  connectionState === ConnectionState.Connected ? 'connected' : 'connecting'
                }`}
              />
              <span className="connection-text">
                {connectionState === ConnectionState.Connected ? 'Connected' : 'Connecting...'}
              </span>
            </div>
          </div>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className={`transcript-toggle ${isTranscriptOpen ? 'active' : ''}`}
            onClick={() => setIsTranscriptOpen((open) => !open)}
          >
            Transcript
          </button>
          {interviewComplete && (
            <div className="completion-banner">
              <span>The interview is complete. Your report is being prepared.</span>
            </div>
          )}
          <button
            type="button"
            className={`end-button ${interviewComplete ? 'primary' : ''}`}
            onClick={handleEndInterview}
            disabled={isEnding}
          >
            {isEnding
              ? 'Ending...'
              : interviewComplete
                ? 'End interview & get report'
                : 'End Interview'}
          </button>
        </div>
      </div>

      <div
        className="transcript-backdrop"
        aria-hidden={!isTranscriptOpen}
        onClick={() => setIsTranscriptOpen(false)}
      />

      <aside className={`transcript-panel ${isTranscriptOpen ? 'open' : ''}`} aria-label="Live transcript">
        <div className="transcript-panel-inner">
          <div className="transcript-panel-header">
            <h2 className="transcript-title">Live Transcript</h2>
            <button
              type="button"
              className="transcript-close"
              onClick={() => setIsTranscriptOpen(false)}
            >
              Close
            </button>
          </div>
          <Transcript />
        </div>
      </aside>

      <div className="call-body">
        {micError && <div className="error-message" role="alert">{micError}</div>}
        <div className="video-section">
          <VideoRenderer track={localVideoTrack} label="You" isLocal={true} />
          <div className="agent-video-container">
            {agentVideoTrack ? (
              <VideoRenderer track={agentVideoTrack} label="AI Interviewer" isLocal={false} />
            ) : (
              <div className="agent-visualizer-container">
                <AudioVisualizer track={agentAudioTrack} state={agentState} barCount={7} />
                <div className="video-label">AI Interviewer</div>
              </div>
            )}
          </div>
        </div>

        <div className="call-info">
          <div className="info-card">
            <div className="info-icon">🎤</div>
            <div className="info-content">
              <div className="info-label">Your Microphone</div>
              <div className="info-value">{isLocalMicEnabled ? 'Active' : 'Inactive'}</div>
              <button type="button" className="microphone-toggle" disabled={micBusy || connectionState !== ConnectionState.Connected}
                onClick={() => void enableMicrophone(!isLocalMicEnabled)}>
                {micBusy ? 'Updating microphone…' : isLocalMicEnabled ? 'Mute microphone' : 'Enable microphone'}
              </button>
            </div>
          </div>
          <div className="info-card">
            <div className="info-icon">📹</div>
            <div className="info-content">
              <div className="info-label">Your Camera</div>
              <div className="info-value">{isLocalCameraEnabled ? 'Active' : 'Inactive'}</div>
            </div>
          </div>
          {agentParticipant && (
            <div className="info-card">
              <div className="info-icon">🤖</div>
              <div className="info-content">
                <div className="info-label">AI Interviewer</div>
                <div className="info-value">Connected</div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
