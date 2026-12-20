import assert from 'node:assert/strict'
import {
  gaugeColor,
  getScoreBand,
  scoreBandLabel,
  orderDimensions,
  getScoredDimensions,
  getUnassessedDimensions,
  strongestWeakest,
  getCategoryWeight,
  getDimensionLabel,
  formatElapsed,
  getLoadingStatusMessage,
} from './reportHelpers.ts'
import type { DimensionScore } from './types.ts'

// 1. gaugeColor & score bands
assert.equal(getScoreBand(null), 'none')
assert.equal(gaugeColor(null), '#6b7280')
assert.equal(scoreBandLabel(null), 'Not scored')

assert.equal(getScoreBand(0), 'red')
assert.equal(getScoreBand(4.99), 'red')
assert.equal(gaugeColor(4.9), '#ef4444')
assert.equal(scoreBandLabel(4.9), 'Needs work')

assert.equal(getScoreBand(5), 'amber')
assert.equal(getScoreBand(6.99), 'amber')
assert.equal(gaugeColor(5.0), '#f59e0b')
assert.equal(gaugeColor(6.9), '#f59e0b')
assert.equal(scoreBandLabel(6.5), 'Developing')

assert.equal(getScoreBand(7), 'green')
assert.equal(getScoreBand(10), 'green')
assert.equal(gaugeColor(7.0), '#10b981')
assert.equal(gaugeColor(9.4), '#10b981')
assert.equal(scoreBandLabel(7.3), 'Strong')

// 2. ordering & filtering scored vs unassessed dimensions
const sampleScores: DimensionScore[] = [
  {
    category: 'question_relevance',
    score: 7.5,
    evidence: ['q1'],
    explanation: 'Relevant answers.',
    limitations: null,
  },
  {
    category: 'diagram_reasoning',
    score: null,
    evidence: [],
    explanation: 'No diagram was provided.',
    limitations: 'No diagram was provided',
  },
  {
    category: 'communication',
    score: 6.2,
    evidence: ['c1'],
    explanation: 'Clear overall.',
    limitations: null,
  },
  {
    category: 'technical_accuracy',
    score: 8.4,
    evidence: ['t1'],
    explanation: 'Strong technical depth.',
    limitations: null,
  },
  {
    category: 'problem_solving',
    score: 7.0,
    evidence: ['p1'],
    explanation: 'Good decomposition.',
    limitations: null,
  },
]

const ordered = orderDimensions(sampleScores)
assert.deepEqual(
  ordered.map((d) => d.category),
  [
    'technical_accuracy',
    'problem_solving',
    'communication',
    'diagram_reasoning',
    'question_relevance',
  ],
)

const scored = getScoredDimensions(sampleScores)
assert.deepEqual(
  scored.map((d) => d.category),
  ['technical_accuracy', 'problem_solving', 'communication', 'question_relevance'],
)

const unassessed = getUnassessedDimensions(sampleScores)
assert.deepEqual(
  unassessed.map((d) => d.category),
  ['diagram_reasoning'],
)

// 3. strongestWeakest from scored dimensions (ignoring null)
const sw = strongestWeakest(sampleScores)
assert.equal(sw.strongest?.category, 'technical_accuracy')
assert.equal(sw.strongest?.label, 'Technical accuracy')
assert.equal(sw.strongest?.score, 8.4)
assert.equal(sw.weakest?.category, 'communication')
assert.equal(sw.weakest?.label, 'Communication')
assert.equal(sw.weakest?.score, 6.2)
assert.equal(
  sw.summaryText,
  'Strongest: Technical accuracy (8.4) · Needs work: Communication (6.2)',
)

// All null scores -> empty summary
const allNull = sampleScores.map((d) => ({ ...d, score: null }))
assert.deepEqual(strongestWeakest(allNull), {
  strongest: null,
  weakest: null,
  summaryText: '',
})

// Single scored dimension
const singleScored: DimensionScore[] = [
  { category: 'problem_solving', score: 8, evidence: [], explanation: '', limitations: null },
  { category: 'diagram_reasoning', score: null, evidence: [], explanation: '', limitations: 'None' },
]
assert.equal(
  strongestWeakest(singleScored).summaryText,
  'Strongest: Problem solving (8.0)',
)

// 4. labels and weights from categories_meta
assert.equal(getDimensionLabel('technical_accuracy'), 'Technical accuracy')
assert.equal(getDimensionLabel('problem_solving'), 'Problem solving')
assert.equal(getDimensionLabel('communication'), 'Communication')
assert.equal(getDimensionLabel('diagram_reasoning'), 'Diagram reasoning')
assert.equal(getDimensionLabel('question_relevance'), 'Question relevance')

assert.equal(
  getCategoryWeight('technical_accuracy', { technical_accuracy: { weight: 0.3 } }),
  30,
)
assert.equal(
  getCategoryWeight('communication', { communication: 25 }),
  25,
)
assert.equal(
  getCategoryWeight('problem_solving', [
    { key: 'problem_solving', weight: 22 },
  ]),
  22,
)
assert.equal(getCategoryWeight('diagram_reasoning'), 15)

// 5. elapsed formatting and loading messages
assert.equal(formatElapsed(0), '0:00')
assert.equal(formatElapsed(59000), '0:59')
assert.equal(formatElapsed(92000), '1:32')

assert.equal(getLoadingStatusMessage('pending', 10), 'Saving your interview...')
assert.equal(getLoadingStatusMessage('interview_in_progress', 10), 'Saving your interview...')
assert.equal(getLoadingStatusMessage('running', 30), 'Analyzing your answers...')
assert.equal(getLoadingStatusMessage('not_found', 30), 'Saving your interview...')
assert.equal(getLoadingStatusMessage('not_found', 61), "We couldn't find this interview.")
assert.equal(
  getLoadingStatusMessage('insufficient_data', 5),
  'The interview ended before any answers were recorded, so there is no report to show.',
)

console.log('All reportHelpers tests passed!')
