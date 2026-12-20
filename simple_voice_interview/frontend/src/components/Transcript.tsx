import { useState, useEffect, useRef } from 'react'
import { useRoomContext } from '@livekit/components-react'
import { RoomEvent } from 'livekit-client'
import type { TranscriptSegment } from '../types'

export function Transcript() {
  const room = useRoomContext()
  const [segments, setSegments] = useState<TranscriptSegment[]>([])
  const scrollAreaRef = useRef<HTMLDivElement>(null)
  const isUserScrolling = useRef(false)

  useEffect(() => {
    if (!room) return

    const handleTranscript = (incoming: { id: string; text: string; final: boolean }[], participant?: { identity?: string }) => {
      const mapped: TranscriptSegment[] = incoming.map((s) => ({
        id: s.id,
        text: s.text,
        participantIdentity: participant?.identity || 'interviewer',
        isFinal: s.final,
        timestamp: Date.now(),
      }))

      setSegments((prev) => {
        const next = [...prev]
        for (const seg of mapped) {
          const idx = next.findIndex((p) => p.id === seg.id)
          if (idx >= 0) {
            next[idx] = seg
          } else {
            next.push(seg)
          }
        }
        return next.slice(-100)
      })
    }

    room.on(RoomEvent.TranscriptionReceived, handleTranscript)
    return () => {
      room.off(RoomEvent.TranscriptionReceived, handleTranscript)
    }
  }, [room])

  useEffect(() => {
    if (!isUserScrolling.current && scrollAreaRef.current) {
      scrollAreaRef.current.scrollTop = scrollAreaRef.current.scrollHeight
    }
  }, [segments])

  const handleScroll = () => {
    if (!scrollAreaRef.current) return
    const { scrollTop, scrollHeight, clientHeight } = scrollAreaRef.current
    isUserScrolling.current = scrollTop + clientHeight < scrollHeight - 50
  }

  if (segments.length === 0) {
    return (
      <div className="transcript-empty">
        <p>No transcript yet. Start speaking to see the transcript here.</p>
      </div>
    )
  }

  return (
    <div className="transcript-list" ref={scrollAreaRef} onScroll={handleScroll}>
      {segments.map((segment) => (
        <div key={segment.id} className="transcript-entry">
          <div className="transcript-header">
            <span className="transcript-speaker">
              {segment.participantIdentity === 'candidate' ? 'You' : 'AI Interviewer'}
            </span>
            <span className="transcript-time">
              {new Date(segment.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
            </span>
          </div>
          <p className="transcript-text">{segment.text}</p>
          {!segment.isFinal && <span className="transcript-interim">...</span>}
        </div>
      ))}
    </div>
  )
}
