import { useState, useRef } from 'react'
import { BrowserRouter, Routes, Route, useParams } from 'react-router-dom'
import { LiveKitRoom, RoomAudioRenderer } from '@livekit/components-react'
import { CallInterface } from './components/CallInterface'
import type { ConnectionDetails } from './types'
import './App.css'

const TOKEN_SERVER_URL = 'http://localhost:8081'
const EVAL_API_URL = import.meta.env.VITE_EVAL_API_URL || 'http://localhost:8082'
const REPORT_DASHBOARD_URL = (import.meta.env.VITE_REPORT_DASHBOARD_URL || 'http://localhost:5174').replace(/\/$/, '')

function ReportRedirect() {
  const { roomName = '' } = useParams()
  const url = `${REPORT_DASHBOARD_URL}/report/${encodeURIComponent(roomName)}`
  return <div className="app"><div className="start-screen"><h1>Your interview report</h1><p>Your report is available in the evaluation dashboard.</p><a href={url}>Open report dashboard</a></div></div>
}

function InterviewHome() {
  const [connectionDetails, setConnectionDetails] = useState<ConnectionDetails | null>(null)
  const [isConnecting, setIsConnecting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [diagram, setDiagram] = useState<File | null>(null)
  const [progress, setProgress] = useState('Connecting...')
  const isStartingRef = useRef(false)
  const disconnectingRef = useRef(false)
  const navigatingToReportRef = useRef(false)

  const onShowReport = (roomName: string) => {
    navigatingToReportRef.current = true
    window.location.assign(`${REPORT_DASHBOARD_URL}/report/${encodeURIComponent(roomName)}`)
  }

  const onEndInterview = () => {
    if (navigatingToReportRef.current) return
    if (disconnectingRef.current) return
    disconnectingRef.current = true

    setConnectionDetails(null)
    setIsConnecting(false)
    isStartingRef.current = false
    disconnectingRef.current = false
  }

  const startInterview = async () => {
    if (isStartingRef.current || isConnecting || connectionDetails) {
      return
    }

    navigatingToReportRef.current = false
    isStartingRef.current = true
    setIsConnecting(true)
    setProgress('Connecting...')
    setError(null)

    try {
      let capacityResponse
      try {
        capacityResponse = await fetch(`${TOKEN_SERVER_URL}/capacity-check`)
      } catch {
        throw new Error(
          `Cannot connect to token server at ${TOKEN_SERVER_URL}. ` +
            `Make sure the token server is running on port 8081.`,
        )
      }

      if (!capacityResponse.ok) {
        throw new Error(`Token server returned error: ${capacityResponse.status} ${capacityResponse.statusText}`)
      }

      const capacityData = await capacityResponse.json()

      if (!capacityData.has_capacity) {
        throw new Error(
          capacityData.message ||
            'Maximum number of interviews reached. Please try again later.',
        )
      }

      const roomName = `interview-${Date.now()}`
      const username = 'candidate'

      if (diagram) {
        if (diagram.size > 15 * 1024 * 1024) throw new Error('Please choose an image smaller than 15 MB.')
        setProgress('Analyzing your diagram...')
        const body = new FormData()
        body.append('file', diagram)
        const response = await fetch(`${EVAL_API_URL}/diagrams/${encodeURIComponent(roomName)}`, { method: 'POST', body })
        if (!response.ok) {
          const failure = await response.json()
          throw new Error(typeof failure.detail === 'string' ? failure.detail : 'Diagram analysis failed')
        }
        setProgress('Diagram saved. Connecting...')
      }

      let urlResponse
      try {
        urlResponse = await fetch(`${TOKEN_SERVER_URL}/livekit-url`)
      } catch {
        throw new Error('Cannot connect to token server to get LiveKit URL')
      }

      if (!urlResponse.ok) {
        throw new Error(`Failed to get LiveKit URL: ${urlResponse.status}`)
      }

      const urlData = await urlResponse.json()

      if (urlData.error) {
        throw new Error(urlData.error)
      }

      // The token server declares room and identity as query parameters.
      const tokenParams = new URLSearchParams({ room: roomName, identity: username })
      const tokenResponse = await fetch(`${TOKEN_SERVER_URL}/token?${tokenParams}`)

      if (!tokenResponse.ok) {
        const errorData = await tokenResponse.json()
        throw new Error(errorData.detail || 'Failed to get access token')
      }

      const tokenData = await tokenResponse.json()

      if (tokenData.error) {
        throw new Error(tokenData.error)
      }

      setConnectionDetails({
        url: urlData.url,
        token: tokenData.token,
        roomName,
      })
    } catch (err) {
      console.error('Failed to start interview:', err)
      setError(err instanceof Error ? err.message : 'Failed to connect')
      setIsConnecting(false)
      isStartingRef.current = false
    }
  }

  if (!connectionDetails) {
    return (
      <StartScreen
        onStartInterview={startInterview}
        error={error}
        isConnecting={isConnecting}
        diagram={diagram}
        onDiagramChange={setDiagram}
        progress={progress}
      />
    )
  }

  return (
    <LiveKitRoom
      serverUrl={connectionDetails.url}
      token={connectionDetails.token}
      connect={true}
      connectOptions={{
        autoSubscribe: true,
      }}
      options={{
        audioCaptureDefaults: {
          autoGainControl: true,
          echoCancellation: true,
          noiseSuppression: true,
        },
        publishDefaults: {
          dtx: true,
          red: true,
          stopMicTrackOnMute: true,
        },
      }}
      onDisconnected={onEndInterview}
      onError={(connectionError) => {
        console.error('LiveKit connection failed:', connectionError)
        setError(`LiveKit connection failed: ${connectionError.message}`)
      }}
    >
      <CallInterface
        onEndInterview={onEndInterview}
        onShowReport={onShowReport}
        roomName={connectionDetails.roomName}
      />
      <RoomAudioRenderer />
    </LiveKitRoom>
  )
}

function StartScreen({
  onStartInterview,
  error,
  isConnecting,
  diagram,
  onDiagramChange,
  progress,
}: {
  onStartInterview: () => void
  error: string | null
  isConnecting: boolean
  diagram: File | null
  onDiagramChange: (file: File | null) => void
  progress: string
}) {
  return (
    <div className="app">
      <div className="start-screen">
        <h1>AI-Powered System Design Interview</h1>
        <p>Practice system design, explain your decisions, and get personalized feedback from an AI interviewer.</p>
        <label htmlFor="diagram-upload">Upload your system design if you have one (optional)</label>
        <p id="diagram-help">Choose an image up to 15 MB. It will be analyzed before the interview and included in your evaluation.</p>
        <input id="diagram-upload" type="file" accept="image/png,image/jpeg,image/webp,image/gif,image/tiff,image/bmp"
          aria-describedby="diagram-help" disabled={isConnecting}
          onChange={(event) => onDiagramChange(event.target.files?.[0] ?? null)} />
        {diagram && <p>{diagram.name} <button type="button" disabled={isConnecting} onClick={() => {
          onDiagramChange(null)
          const input = document.getElementById('diagram-upload') as HTMLInputElement | null
          if (input) input.value = ''
        }}>Remove image</button></p>}
        {error && (
          <div className="error-message">
            <p>Error: {error}</p>
            <p className="error-help">Check that the token server is running on port 8081 with credentials for the same LiveKit project.</p>
          </div>
        )}
        <div className="landing-actions">
        <button
          className="start-button"
          onClick={onStartInterview}
          disabled={isConnecting}
        >
          {isConnecting ? progress : 'Start Interview'}
        </button>
        <a className="evaluation-button" href={REPORT_DASHBOARD_URL}>View Evaluations</a>
        </div>
      </div>
    </div>
  )
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<InterviewHome />} />
        <Route path="/report/:roomName" element={<ReportRedirect />} />
      </Routes>
    </BrowserRouter>
  )
}

export default App
