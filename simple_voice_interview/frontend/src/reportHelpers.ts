import type { CategoriesMeta, DimensionScore, EvaluationStatus } from './types'

export const DIMENSION_ORDER = [
  'technical_accuracy',
  'problem_solving',
  'communication',
  'diagram_reasoning',
  'question_relevance',
] as const

export type DimensionKey = (typeof DIMENSION_ORDER)[number]

export const DIMENSION_LABELS: Record<DimensionKey, string> = {
  technical_accuracy: 'Technical accuracy',
  problem_solving: 'Problem solving',
  communication: 'Communication',
  diagram_reasoning: 'Diagram reasoning',
  question_relevance: 'Question relevance',
}

export const DEFAULT_DIMENSION_WEIGHTS: Record<DimensionKey, number> = {
  technical_accuracy: 25,
  problem_solving: 20,
  communication: 20,
  diagram_reasoning: 15,
  question_relevance: 20,
}

export type ScoreBand = 'red' | 'amber' | 'green' | 'none'

export function getScoreBand(score: number | null): ScoreBand {
  if (score === null || Number.isNaN(score)) return 'none'
  if (score < 5) return 'red'
  if (score < 7) return 'amber'
  return 'green'
}

export function gaugeColor(score: number | null): string {
  switch (getScoreBand(score)) {
    case 'red':
      return '#ef4444'
    case 'amber':
      return '#f59e0b'
    case 'green':
      return '#10b981'
    case 'none':
      return '#6b7280'
  }
}

export function scoreBandLabel(score: number | null): string {
  switch (getScoreBand(score)) {
    case 'red':
      return 'Needs work'
    case 'amber':
      return 'Developing'
    case 'green':
      return 'Strong'
    case 'none':
      return 'Not scored'
  }
}

export function formatScore(score: number): string {
  return score.toFixed(1)
}

export function getDimensionLabel(category: string, categoriesMeta?: CategoriesMeta): string {
  if (categoriesMeta) {
    if (Array.isArray(categoriesMeta)) {
      const entry = categoriesMeta.find(
        (item) => item.key === category || item.name === category || item.category === category,
      )
      if (entry?.label) return entry.label
    } else {
      const entry = categoriesMeta[category]
      if (entry && typeof entry === 'object' && entry.label) {
        return entry.label
      }
    }
  }

  if (category in DIMENSION_LABELS) {
    return DIMENSION_LABELS[category as DimensionKey]
  }

  return category
    .split('_')
    .filter(Boolean)
    .map((part, idx) => (idx === 0 ? part.charAt(0).toUpperCase() + part.slice(1) : part))
    .join(' ')
}

function normalizeWeight(rawWeight: number): number {
  if (!Number.isFinite(rawWeight) || rawWeight < 0) return 0
  return rawWeight <= 1 ? Math.round(rawWeight * 100) : Math.round(rawWeight)
}

export function getCategoryWeight(category: string, categoriesMeta?: CategoriesMeta): number | null {
  if (categoriesMeta) {
    if (Array.isArray(categoriesMeta)) {
      const entry = categoriesMeta.find(
        (item) => item.key === category || item.name === category || item.category === category,
      )
      if (typeof entry?.weight === 'number') {
        return normalizeWeight(entry.weight)
      }
    } else {
      const entry = categoriesMeta[category]
      if (typeof entry === 'number') {
        return normalizeWeight(entry)
      }
      if (entry && typeof entry === 'object' && typeof entry.weight === 'number') {
        return normalizeWeight(entry.weight)
      }
    }
  }

  if (category in DEFAULT_DIMENSION_WEIGHTS) {
    return DEFAULT_DIMENSION_WEIGHTS[category as DimensionKey]
  }

  return null
}

export function orderDimensions(categoryScores: DimensionScore[]): DimensionScore[] {
  const rankMap = new Map<string, number>(
    DIMENSION_ORDER.map((key, index) => [key, index]),
  )

  return [...categoryScores].sort((a, b) => {
    const rankA = rankMap.get(a.category) ?? Number.MAX_SAFE_INTEGER
    const rankB = rankMap.get(b.category) ?? Number.MAX_SAFE_INTEGER
    return rankA - rankB
  })
}

export function getScoredDimensions(categoryScores: DimensionScore[]): DimensionScore[] {
  return orderDimensions(categoryScores).filter(
    (d): d is DimensionScore & { score: number } =>
      typeof d.score === 'number' && Number.isFinite(d.score),
  )
}

export function getUnassessedDimensions(categoryScores: DimensionScore[]): DimensionScore[] {
  return orderDimensions(categoryScores).filter(
    (d) => d.score === null || typeof d.score !== 'number' || !Number.isFinite(d.score),
  )
}

export interface DimensionExtremum {
  category: string
  label: string
  score: number
}

export interface StrongestWeakestResult {
  strongest: DimensionExtremum | null
  weakest: DimensionExtremum | null
  summaryText: string
}

export function strongestWeakest(
  categoryScores: DimensionScore[],
  categoriesMeta?: CategoriesMeta,
): StrongestWeakestResult {
  const scored = getScoredDimensions(categoryScores)
  if (scored.length === 0) {
    return { strongest: null, weakest: null, summaryText: '' }
  }

  let best = scored[0]
  let worst = scored[0]
  for (let i = 1; i < scored.length; i++) {
    const current = scored[i]
    if ((current.score as number) > (best.score as number)) {
      best = current
    }
    if ((current.score as number) < (worst.score as number)) {
      worst = current
    }
  }

  const strongest: DimensionExtremum = {
    category: best.category,
    label: getDimensionLabel(best.category, categoriesMeta),
    score: best.score as number,
  }
  const weakest: DimensionExtremum = {
    category: worst.category,
    label: getDimensionLabel(worst.category, categoriesMeta),
    score: worst.score as number,
  }

  const summaryText =
    scored.length === 1
      ? `Strongest: ${strongest.label} (${formatScore(strongest.score)})`
      : `Strongest: ${strongest.label} (${formatScore(strongest.score)}) · Needs work: ${weakest.label} (${formatScore(weakest.score)})`

  return { strongest, weakest, summaryText }
}

export function formatElapsed(elapsedMs: number): string {
  const totalSec = Math.max(0, Math.floor(elapsedMs / 1000))
  const m = Math.floor(totalSec / 60)
  const s = totalSec % 60
  return `${m}:${s.toString().padStart(2, '0')}`
}

export function getLoadingStatusMessage(
  status: EvaluationStatus,
  elapsedSeconds: number,
): string {
  switch (status) {
    case 'pending':
    case 'interview_in_progress':
      return 'Saving your interview...'
    case 'running':
      return 'Analyzing your answers...'
    case 'not_found':
      return elapsedSeconds >= 60
        ? "We couldn't find this interview."
        : 'Saving your interview...'
    case 'insufficient_data':
      return 'The interview ended before any answers were recorded, so there is no report to show.'
    case 'failed':
      return "We couldn't generate your report. Please try again."
    case 'done':
      return 'Report ready'
  }
}
