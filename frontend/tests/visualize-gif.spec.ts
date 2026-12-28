import { expect, type Page, test } from "@playwright/test"

type Match = { id: string; home_team: string; has_events: boolean }

async function findMatchWithEvents(page: Page) {
  await page.goto("/soccer/matches")
  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  const response = await page.request.get(
    "/api/v1/soccer/matches/?has_events=true&limit=1",
    {
      headers: { Authorization: `Bearer ${token}` },
    },
  )
  expect(response.ok()).toBe(true)
  const { data } = (await response.json()) as { data: Match[] }
  return data.find((match) => match.has_events)
}

test("visualizer defaults to Static, supports Animate playback, and exports a GIF preview", async ({
  page,
}) => {
  const pageErrors: string[] = []
  const consoleErrors: string[] = []
  page.on("pageerror", (error) => pageErrors.push(error.message))
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text())
  })

  const match = await findMatchWithEvents(page)
  test.skip(!match && !process.env.CI, "no match with events has been ingested")
  expect(match).toBeDefined()

  await page.goto(`/match/${match!.id}/visualize`)

  await expect(page.getByRole("tab", { name: "Static" })).toHaveAttribute(
    "data-state",
    "active",
  )

  await page.getByRole("tab", { name: "Possession chain" }).click()
  await page.getByRole("tab", { name: "Animate" }).click()

  await expect(
    page.getByRole("button", { name: "Play animation" }),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Previous event" }),
  ).toBeVisible()
  await expect(page.getByRole("button", { name: "Next event" })).toBeVisible()
  await expect(page.getByLabel("Animation timeline scrubber")).toBeVisible()

  const pitchSvg = page.locator('svg[aria-label="Soccer pitch"]')
  await expect(pitchSvg).toBeVisible()
  await expect(pitchSvg).toContainText(match!.home_team.toUpperCase())

  await expect(page.getByText(/Event 1 \/ \d+ ·/)).toBeVisible()
  await page.getByRole("button", { name: "Next event" }).click()
  await expect(page.getByText(/Event 2 \/ \d+ ·/)).toBeVisible()

  await page.getByRole("button", { name: "Export GIF" }).click()
  const dialog = page.getByRole("dialog", { name: "Export GIF" })
  await expect(dialog).toBeVisible()
  await expect(
    dialog.getByRole("button", { name: "Generate GIF" }),
  ).toBeVisible()

  const canGenerate = await dialog
    .getByRole("button", { name: "Generate GIF" })
    .isEnabled()
  if (canGenerate) {
    await dialog.getByRole("button", { name: "Generate GIF" }).click()
    await expect(dialog.locator('img[src^="blob:"]')).toBeVisible({
      timeout: 30_000,
    })
    await expect(
      dialog.getByRole("button", { name: "Download GIF" }),
    ).toBeEnabled()
  }

  await dialog.getByRole("button", { name: "Close" }).first().click()
  await expect(dialog).toBeHidden()
  expect(pageErrors).toEqual([])
  expect(consoleErrors).toEqual([])
})

test("narrow viewport playback does not scroll the page down to the event log", async ({
  page,
}) => {
  await page.setViewportSize({ width: 768, height: 700 })

  const match = await findMatchWithEvents(page)
  test.skip(!match && !process.env.CI, "no match with events has been ingested")
  expect(match).toBeDefined()

  await page.goto(`/match/${match!.id}/visualize`)
  await page.getByRole("tab", { name: "Possession chain" }).click()
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.getByRole("tab", { name: "Animate" }).click()

  const playButton = page.getByRole("button", { name: "Play animation" })
  await expect(playButton).toBeVisible()
  await expect(page.getByText(/Event 1 \/ \d+ ·/)).toBeVisible()

  const nextButton = page.getByRole("button", { name: "Next event" })
  await nextButton.scrollIntoViewIfNeeded()
  const scrollYBefore = await page.evaluate(() => window.scrollY)

  for (let step = 0; step < 5; step++) {
    if (!(await nextButton.isEnabled())) break
    await nextButton.click()
    const scrollY = await page.evaluate(() => window.scrollY)
    expect(scrollY).toBe(scrollYBefore)
  }

  const counterBeforePlay = await page
    .getByText(/Event \d+ \/ \d+ ·/)
    .textContent()
  await playButton.click()
  await page.waitForTimeout(1200)
  await page.getByRole("button", { name: "Pause animation" }).click()

  const scrollYAfterPlay = await page.evaluate(() => window.scrollY)
  expect(scrollYAfterPlay).toBe(scrollYBefore)
  const counterAfterPlay = await page
    .getByText(/Event \d+ \/ \d+ ·/)
    .textContent()
  expect(counterAfterPlay).not.toBe(counterBeforePlay)
})
