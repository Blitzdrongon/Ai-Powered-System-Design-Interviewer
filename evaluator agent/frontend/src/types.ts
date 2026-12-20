// Shared types for the application

export type AgentState = 'initializing' | 'listening' | 'thinking' | 'speaking'

export interface TranscriptSegment {
  id: string
  text: string
  participantIdentity: string
  isFinal: boolean
  timestamp: number
}

export interface ConnectionDetails {
  url: string
  token: string
  roomName: string
}

// Evaluation types
export type EvaluationStatus = 'pending' | 'running' | 'interview_in_progress' | 'done' | 'failed' | 'insufficient_data' | 'not_found'

export interface DimensionScore {
  category: string
  score: number | null
  evidence: string[]
  explanation: string
  limitations: string | null
}

export type CategoryMetaEntry =
  | number
  | {
      label?: string
      weight?: number
    }

export type CategoriesMeta =
  | Record<string, CategoryMetaEntry>
  | Array<{
      key?: string
      name?: string
      category?: string
      label?: string
      weight?: number
    }>

export interface EvaluationReport {
  category_scores: DimensionScore[]
  strengths: string[]
  weaknesses: string[]
  improvement_recommendations: string[]
  study_plan: Array<{
    topic: string
    why_it_matters: string
    actions: string[]
  }>
  overall_score: number | null
  limitations: string[]
  unsupported_evidence: Array<{ category: string; evidence: string }>
  categories_meta?: CategoriesMeta
}

export interface EvaluationResponse {
  error?: string | null
  status: EvaluationStatus
  report: EvaluationReport | null
  room_name: string
  updated_at: string
  categories_meta?: CategoriesMeta
}

export interface ReportCardProps {
  label: string
  weight: number
  score: number | null
  explanation: string
  evidence: string[]
  limitations: string | null
}
