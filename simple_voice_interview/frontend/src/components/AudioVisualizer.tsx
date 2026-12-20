import { useEffect, useRef, useState } from 'react'
import type { Track } from 'livekit-client'
import type { AgentState } from '../types'

interface AudioVisualizerProps {
  track: Track | undefined
  state: AgentState
  barCount?: number
}

export function AudioVisualizer({ track, state, barCount = 7 }: AudioVisualizerProps) {
  const [levels, setLevels] = useState<number[]>(Array(barCount).fill(0.1))
  const analyserRef = useRef<AnalyserNode | null>(null)
  const animationRef = useRef<number | undefined>(undefined)
  const [audioActive, setAudioActive] = useState(false)
  const [paused, setPaused] = useState(false)
  const [reducedMotion, setReducedMotion] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)

  useEffect(() => {
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)')
    const updatePreference = () => setReducedMotion(preference.matches)
    preference.addEventListener('change', updatePreference)
    return () => preference.removeEventListener('change', updatePreference)
  }, [])

  useEffect(() => {
    setAudioActive(false)
    if (!track || state !== 'speaking' || reducedMotion || paused) {
      setLevels(Array(barCount).fill(0.1))
      return
    }

    const mediaTrack = track.mediaStreamTrack
    if (!mediaTrack || mediaTrack.readyState !== 'live') return

    let audioContext: AudioContext | undefined
    let source: MediaStreamAudioSourceNode
    let analyser: AnalyserNode
    try {
      audioContext = new window.AudioContext()
      source = audioContext.createMediaStreamSource(new MediaStream([mediaTrack]))
      analyser = audioContext.createAnalyser()
    } catch {
      void audioContext?.close().catch(() => {})
      return // Keep the state animation if Web Audio is unavailable.
    }
    const context = audioContext
    analyser.fftSize = 256
    analyser.smoothingTimeConstant = 0.8
    source.connect(analyser)
    analyserRef.current = analyser

    const bufferLength = analyser.frequencyBinCount
    const dataArray = new Uint8Array(bufferLength)

    const update = () => {
      if (!analyserRef.current) return
      setAudioActive(context.state === 'running')
      analyserRef.current.getByteFrequencyData(dataArray)

      const newLevels: number[] = []
      const step = Math.floor(bufferLength / barCount)
      for (let i = 0; i < barCount; i++) {
        let sum = 0
        for (let j = 0; j < step; j++) {
          sum += dataArray[i * step + j] || 0
        }
        newLevels.push(sum / (step * 255))
      }
      setLevels(newLevels)
      animationRef.current = requestAnimationFrame(update)
    }

    update()

    return () => {
      if (animationRef.current) cancelAnimationFrame(animationRef.current)
      source.disconnect()
      analyser.disconnect()
      analyserRef.current = null
      void context.close().catch(() => {})
    }
  }, [track, state, barCount, reducedMotion, paused])

  return (
    <div className={`audio-visualizer ${audioActive ? 'audio-active' : 'state-animation'} ${paused ? 'motion-paused' : ''}`}>
      <div className="visualizer-bars" aria-hidden="true">
      {Array.from({ length: barCount }, (_, i) => (
        <div
          key={i}
          className={`visualizer-bar ${state}`}
          style={{
            height: `${state === 'speaking' && audioActive ? Math.max(20, (levels[i] ?? 0) * 100) : 20}%`,
            animationDelay: `${i * 100}ms`,
          }}
        />
      ))}
      </div>
      <div className="state-indicator" role="status">
        <span className={`state-dot ${state}`} aria-hidden="true" />
        <span className="state-text">{state === 'initializing' ? 'Connecting' : state}</span>
      </div>
      {!reducedMotion && <button type="button" className="animation-toggle" onClick={() => setPaused(value => !value)}>
        {paused ? 'Resume animation' : 'Pause animation'}
      </button>}
    </div>
  )
}
