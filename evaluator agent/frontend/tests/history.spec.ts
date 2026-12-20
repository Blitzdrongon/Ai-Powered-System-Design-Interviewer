import { test, expect } from '@playwright/test'

const item = { room_name: 'interview-example', session_id: 's1', status: 'done', overall_score: 0, started_at: '2026-11-28T10:00:00Z', updated_at: null }

test('history shows saved scores and links to reports', async ({ page }) => {
  await page.route('**/interviews?*', route => route.fulfill({ json: { items: [item, { ...item, session_id: 's2', room_name: 'interview-pending', status: 'running', overall_score: null }], total: 2 } }))
  await page.goto('/')
  await expect(page.getByText('0.0 / 10')).toBeVisible()
  await expect(page.getByText('Not scored', { exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: 'View report →' })).toHaveAttribute('href', '/report/interview-example')
  await page.setViewportSize({ width: 375, height: 812 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/history-mobile.png', fullPage: true })
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.screenshot({ path: 'test-results/history-desktop.png', fullPage: true })
})

test('search and filters reset pagination and survive reload', async ({ page }) => {
  await page.route('**/interviews?*', route => {
    const params = new URL(route.request().url()).searchParams
    return route.fulfill({ json: { items: [{ ...item, room_name: `room-offset-${params.get('offset')}` }], total: 25 } })
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Next', exact: true }).click()
  await expect(page.getByRole('link', { name: 'room-offset-12' })).toBeVisible()
  await page.getByLabel('Search by room ID').fill('example')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page).toHaveURL(/q=example/)
  await expect(page.getByRole('link', { name: 'room-offset-0' })).toBeVisible()
  await page.getByLabel('Status', { exact: true }).selectOption('failed')
  await page.reload()
  await expect(page.getByLabel('Status', { exact: true })).toHaveValue('failed')
  await expect(page.getByLabel('Search by room ID')).toHaveValue('example')
})

test('history handles network failure, empty database and no matches', async ({ page }) => {
  let fail = true
  await page.route('**/interviews?*', route => fail ? route.abort() : route.fulfill({ json: { items: [], total: 0 } }))
  await page.goto('/')
  await expect(page.getByRole('alert')).toBeVisible()
  fail = false
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('heading', { name: 'Your first interview starts here' })).toBeVisible()
  await page.getByLabel('Search by room ID').fill('missing')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'No matching interviews' })).toBeVisible()
})
