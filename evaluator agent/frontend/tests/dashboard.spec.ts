import { test, expect } from '@playwright/test'

const report = {
  overall_score: 7.5,
  category_scores: ['technical_accuracy', 'problem_solving', 'communication', 'diagram_reasoning', 'question_relevance'].map(category => ({
    category, score: category === 'diagram_reasoning' ? null : 7.5,
    explanation: 'Clear reasoning with specific tradeoffs.', evidence: ['Use a queue for asynchronous work.'],
    limitations: category === 'diagram_reasoning' ? 'No diagram provided.' : null,
  })),
  strengths: ['Explained the write path.'], weaknesses: ['Explore failure recovery.'],
  improvement_recommendations: ['Practice an outage scenario.'],
  study_plan: [{ topic: 'Queues', why_it_matters: 'Handle bursts of traffic.', actions: ['Design a retry policy.'] }],
  limitations: ['One interview only.'], unsupported_evidence: [{ category: 'technical_accuracy', evidence: 'Use a queue for asynchronous work.' }],
  categories_meta: { technical_accuracy: { weight: 30 } },
}
const done = { status: 'done', report, room_name: 'test-room', updated_at: '2026-11-28T10:00:00Z' }

test('completed report renders evidence, null scores, rubric and persistent practice progress', async ({ page }) => {
  await page.route('**/evaluation/*', route => route.fulfill({ json: done }))
  await page.goto('/report/test-room')
  await expect(page.getByRole('heading', { name: 'Your interview, in perspective.' })).toBeVisible()
  await expect(page.getByText('4 of 5 dimensions assessed.', { exact: false })).toBeVisible()
  await expect(page.getByText('Rubric weight · 30%')).toBeVisible()
  await expect(page.getByText('No diagram provided.')).toBeVisible()
  await page.getByText('Interview evidence (1)').first().click()
  await expect(page.getByText('Not verified against the transcript')).toBeVisible()
  await page.getByLabel('Design a retry policy.').check()
  await page.reload()
  await expect(page.getByLabel('Design a retry policy.')).toBeChecked()
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download JSON' }).click()
  expect((await download).suggestedFilename()).toBe('test-room-report.json')
  await page.screenshot({ path: 'test-results/dashboard-desktop.png', fullPage: true })
})

test('waiting report transitions to done and stops polling', async ({ page }) => {
  let requests = 0
  let ready = false
  await page.route('**/evaluation/*', route => { requests++; return route.fulfill({ json: ready ? done : { ...done, status: 'running', report: null } }) })
  await page.goto('/report/test-room')
  await expect(page.getByRole('heading', { name: 'Your report is taking shape.' })).toBeVisible()
  ready = true
  await expect(page.getByRole('heading', { name: 'Your skill profile' })).toBeVisible()
  const afterDone = requests
  await page.waitForTimeout(2300)
  expect(requests).toBe(afterDone)
})

test('failed evaluation retries via POST then renders the report', async ({ page }) => {
  let retried = false
  await page.route('**/evaluation/*', route => route.fulfill({ json: retried ? done : { ...done, status: 'failed', report: null } }))
  await page.route('**/retry/*', route => { expect(route.request().method()).toBe('POST'); retried = true; return route.fulfill({ json: { status: 'running' } }) })
  await page.goto('/report/test-room')
  await page.getByRole('button', { name: 'Retry evaluation' }).click()
  await expect(page.getByRole('heading', { name: 'Your skill profile' })).toBeVisible()
})

test('network errors and insufficient data have actionable screens', async ({ page }) => {
  await page.route('**/evaluation/*', route => route.abort())
  await page.goto('/report/test-room')
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Check again' })).toBeVisible()
  await page.unroute('**/evaluation/*')
  await page.route('**/evaluation/*', route => route.fulfill({ json: { ...done, status: 'insufficient_data', report: null } }))
  await page.getByRole('button', { name: 'Check again' }).click()
  await expect(page.getByRole('heading', { name: 'A little more conversation is needed.' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Retry evaluation' })).toHaveCount(0)
})

test('mobile report fits viewport and diagram score can be assessed', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await page.route('**/evaluation/*', route => route.fulfill({ json: { ...done, report: { ...report,
    category_scores: report.category_scores.map(d => ({ ...d, score: 7.5, limitations: null })) } } }))
  await page.goto('/report/test-room')
  await expect(page.getByText('5 of 5 dimensions assessed.', { exact: false })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/dashboard-mobile.png', fullPage: true })
})

test('missing rooms stop after the save grace period', async ({ page }) => {
  await page.clock.install()
  await page.route('**/evaluation/*', route => route.fulfill({ status: 404, json: { detail: 'Interview room not found' } }))
  await page.goto('/report/missing-room')
  await expect(page.getByText('Waiting for the interview to finish saving…')).toBeVisible()
  await page.clock.fastForward(61_000)
  await expect(page.getByRole('heading', { name: 'We couldn’t find this interview.' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Find a report' })).toBeVisible()
})

test('long-running evaluations offer a refresh without regenerating', async ({ page }) => {
  await page.clock.install()
  await page.route('**/evaluation/*', route => route.fulfill({ json: { ...done, status: 'running', report: null } }))
  await page.goto('/report/test-room')
  await expect(page.getByRole('heading', { name: 'Your report is taking shape.' })).toBeVisible()
  await page.clock.fastForward(301_000)
  await expect(page.getByRole('heading', { name: 'Your report needs more time.' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Check again' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Retry evaluation' })).toHaveCount(0)
})
