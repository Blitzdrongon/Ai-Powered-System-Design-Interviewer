import { useEffect, useRef, useState } from 'react'
import type { VideoTrack } from 'livekit-client'

interface VideoRendererProps {
  track: VideoTrack | undefined
  label: string
  isLocal: boolean
}

export function VideoRenderer({ track, label, isLocal }: VideoRendererProps) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [isPlaying, setIsPlaying] = useState(false)

  useEffect(() => {
    if (!track || !videoRef.current) return

    const video = videoRef.current
    track.attach(video)

    const playPromise = video.play()
    if (playPromise !== undefined) {
      playPromise.then(() => setIsPlaying(true)).catch(() => setIsPlaying(false))
    }

    return () => {
      track.detach(video)
    }
  }, [track])

  if (!track) {
    return (
      <div className={`video-placeholder ${isLocal ? 'local' : 'remote'}`}>
        <div className="placeholder-content">
          <span className="placeholder-icon">{isLocal ? '🎥' : '🤖'}</span>
          <p className="placeholder-text">{label}</p>
          <p className="placeholder-subtext">Waiting for video...</p>
        </div>
      </div>
    )
  }

  return (
    <div className={`video-renderer ${isLocal ? 'local' : 'remote'}`}>
      <video
        ref={videoRef}
        autoPlay
        muted={isLocal}
        playsInline
        className="video-element"
      />
      <div className="video-label-overlay">{label}</div>
      {!isPlaying && (
        <div className="video-loading">
          <div className="spinner" />
          <p>Loading video...</p>
        </div>
      )}
    </div>
  )
}