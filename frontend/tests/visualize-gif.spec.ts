import { expect, type Page, test } from "@playwright/test"

type Match = { id: string; home_team: string; has_events: boolean }

const PITCH_PLATE_SELECTOR = '[role="region"][aria-label="Soccer pitch"]'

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

test("defaults to Static shot view, preserves plate height across Static and Animate, shows Copy Image, and exports Static PNG", async ({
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
  await expect(page.getByRole("heading", { name: "Shot log" })).toBeVisible()

  const pitchPlate = page.locator(PITCH_PLATE_SELECTOR)
  await expect(pitchPlate).toBeVisible()
  await expect(pitchPlate).toHaveAttribute("data-pitch-mode", "static")
  await expect(pitchPlate).toContainText(match!.home_team.toUpperCase())
  await expect(
    pitchPlate.locator('canvas[data-layer="pitch-canvas"]'),
  ).toBeVisible()

  const staticPitchBox = await pitchPlate.boundingBox()
  expect(staticPitchBox).not.toBeNull()

  const canCopyImage = await page.evaluate(
    () =>
      window.isSecureContext &&
      Boolean(navigator.clipboard?.write) &&
      typeof ClipboardItem !== "undefined",
  )
  const copyImageButton = page.getByRole("button", { name: "Copy Image" })
  if (canCopyImage) {
    await expect(copyImageButton).toBeVisible()
  } else {
    await expect(copyImageButton).toHaveCount(0)
  }

  await page.getByRole("button", { name: "Export" }).click()
  const dialog = page.getByRole("dialog", { name: "Export media" })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole("button", { name: "Export PNG" })).toBeVisible()

  await dialog.getByRole("button", { name: "Export PNG" }).click()
  await expect(dialog.locator('img[src^="blob:"]')).toBeVisible({
    timeout: 30_000,
  })
  await expect(
    dialog.getByRole("button", { name: "Download PNG" }),
  ).toBeEnabled()

  await dialog.getByRole("button", { name: "Close" }).first().click()
  await expect(dialog).toBeHidden()

  await page.getByRole("tab", { name: "Possession chain" }).click()
  await page.getByRole("tab", { name: "Animate" }).click()

  await expect(pitchPlate).toHaveAttribute("data-pitch-mode", "animate")
  await expect(pitchPlate).toContainText(match!.home_team.toUpperCase())
  await expect(copyImageButton).toHaveCount(0)

  await expect(
    page.getByRole("button", { name: "Play animation" }),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Previous event" }),
  ).toBeVisible()
  await expect(page.getByRole("button", { name: "Next event" })).toBeVisible()
  await expect(page.getByLabel("Animation timeline scrubber")).toBeVisible()

  const animatePitchBox = await pitchPlate.boundingBox()
  expect(animatePitchBox).not.toBeNull()
  expect(animatePitchBox!.height).toBeCloseTo(staticPitchBox!.height, 1)

  await expect(page.getByText(/Event 1 \/ \d+ ·/)).toBeVisible()
  await page.getByRole("button", { name: "Next event" }).click()
  await expect(page.getByText(/Event 2 \/ \d+ ·/)).toBeVisible()

  await page.getByRole("tab", { name: "Static" }).click()
  await expect(pitchPlate).toHaveAttribute("data-pitch-mode", "static")
  if (canCopyImage) {
    await expect(copyImageButton).toBeVisible()
  } else {
    await expect(copyImageButton).toHaveCount(0)
  }
  const returnedStaticBox = await pitchPlate.boundingBox()
  expect(returnedStaticBox).not.toBeNull()
  expect(returnedStaticBox!.height).toBeCloseTo(staticPitchBox!.height, 1)

  expect(pageErrors).toEqual([])
  expect(consoleErrors).toEqual([])
})

test("explicit sequence=possession fetches /clip?mode=possession with mocked 360 frames, toggles camera cone, and exports Optimized GIF", async ({
  page,
}) => {
  const pageErrors: string[] = []
  const consoleErrors: string[] = []
  const clipRequests: string[] = []
  const frameRequests: string[] = []
  page.on("pageerror", (error) => pageErrors.push(error.message))
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text())
  })
  page.on("request", (request) => {
    if (request.url().includes("/clip")) {
      clipRequests.push(request.url())
    }
    if (request.url().includes("/api/v1/soccer/frames/")) {
      frameRequests.push(request.url())
    }
  })

  const match = await findMatchWithEvents(page)
  test.skip(!match && !process.env.CI, "no match with events has been ingested")
  expect(match).toBeDefined()

  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  const eventsResponse = await page.request.get(
    `/api/v1/soccer/events/?match_id=${match!.id}&limit=100`,
    { headers: { Authorization: `Bearer ${token}` } },
  )
  expect(eventsResponse.ok()).toBe(true)
  const { data: events } = (await eventsResponse.json()) as {
    data: Array<{
      statsbomb_id: string
      possession: number | null
      location_x: number | null
      location_y: number | null
    }>
  }
  const spatialByPossession = new Map<number, string[]>()
  for (const event of events) {
    if (
      event.possession == null ||
      event.location_x == null ||
      event.location_y == null
    ) {
      continue
    }
    const list = spatialByPossession.get(event.possession) ?? []
    list.push(event.statsbomb_id)
    spatialByPossession.set(event.possession, list)
  }
  const targetEntry =
    [...spatialByPossession.entries()].find(
      ([, ids]) => ids.length >= 2 && ids.length <= 15,
    ) ?? [...spatialByPossession.entries()].find(([, ids]) => ids.length >= 2)
  expect(targetEntry).toBeDefined()
  const [targetPossession] = targetEntry!

  await page.route(
    `**/api/v1/soccer/matches/${match!.id}/clip*`,
    async (route) => {
      const response = await route.fetch()
      const payload = (await response.json()) as {
        events: Array<{ statsbomb_id: string }>
        [key: string]: unknown
      }
      const mockedFrames = payload.events.map((ev, idx) => ({
        id: `00000000-0000-4000-8000-000000009${String(idx).padStart(3, "0")}`,
        match_id: match!.id,
        event_statsbomb_id: ev.statsbomb_id,
        visible_area: [30, 80, 45, 8, 95, 8, 112, 80, 30, 80],
        freeze_frame: [
          {
            location: [60 + idx * 2, 40],
            teammate: true,
            actor: true,
            keeper: false,
          },
          {
            location: [72 + idx * 2, 30],
            teammate: true,
            actor: false,
            keeper: false,
          },
          {
            location: [75 + idx, 42],
            teammate: false,
            actor: false,
            keeper: false,
          },
          {
            location: [115, 40],
            teammate: false,
            actor: false,
            keeper: true,
          },
        ],
      }))
      await route.fulfill({
        response,
        json: {
          ...payload,
          frames: mockedFrames,
        },
      })
    },
  )

  await page.goto(
    `/match/${match!.id}/visualize?sequence=possession&possession=${targetPossession}`,
  )
  await page.getByRole("tab", { name: "Animate" }).click()

  await expect
    .poll(() =>
      clipRequests.some(
        (url) =>
          url.includes(`/api/v1/soccer/matches/${match!.id}/clip`) &&
          url.includes("mode=possession"),
      ),
    )
    .toBe(true)
  expect(frameRequests).toEqual([])

  const pitchPlate = page.locator(PITCH_PLATE_SELECTOR)
  await expect(pitchPlate).toHaveAttribute("data-pitch-mode", "animate")
  await expect(pitchPlate).toHaveAttribute("data-player-source", "360")
  await expect(pitchPlate).toHaveAttribute("data-has-camera-cone", "true")

  await page.getByLabel("Camera cone").click()
  await expect(pitchPlate).not.toHaveAttribute("data-has-camera-cone", "true")
  await expect(pitchPlate).toHaveAttribute("data-player-source", "360")

  await page.getByRole("button", { name: "Export" }).click()
  const dialog = page.getByRole("dialog", { name: "Export media" })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByLabel("360 players")).toBeChecked()
  await expect(dialog.getByLabel("Camera cone")).not.toBeChecked()

  await dialog.getByRole("tab", { name: "GIF" }).click()
  const generateGif = dialog.getByRole("button", { name: "Generate GIF" })
  await expect(generateGif).toBeEnabled()
  await generateGif.click()

  await expect(dialog.locator('img[src^="blob:"]')).toBeVisible({
    timeout: 30_000,
  })
  await expect(
    dialog.getByRole("button", { name: "Download GIF" }),
  ).toBeEnabled()

  await dialog.getByRole("button", { name: "Close" }).first().click()
  await expect(dialog).toBeHidden()
  expect(frameRequests).toEqual([])
  expect(pageErrors).toEqual([])
  expect(consoleErrors).toEqual([])
})

test("Animate Export dialog inherits 2x playback speed, previews MP4 or shows fallback note, and switches to Still PNG", async ({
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
  await expect(page.getByRole("heading", { name: "Shot log" })).toBeVisible()

  await page.locator("tbody tr").first().click()
  await expect(page.locator(PITCH_PLATE_SELECTOR)).toHaveAttribute(
    "data-pitch-mode",
    "animate",
  )

  const speedTablist = page.getByRole("tablist", { name: "Playback speed" })
  const twoXTab = speedTablist.getByRole("tab", { name: "2×" })
  await twoXTab.click()
  await expect(twoXTab).toHaveAttribute("data-state", "active")

  await page.getByRole("button", { name: "Export" }).click()
  const dialog = page.getByRole("dialog", { name: "Export media" })
  await expect(dialog).toBeVisible()

  const mp4Tab = dialog.getByRole("tab", { name: "MP4 Video" })
  const fallbackNote = dialog.getByText(/MP4 Video unavailable/i)
  await expect(async () => {
    const mp4Enabled = await mp4Tab.isEnabled()
    const fallbackVisible = await fallbackNote.isVisible()
    expect(mp4Enabled || fallbackVisible).toBe(true)
  }).toPass({ timeout: 5_000 })

  await expect(dialog.getByLabel("Speed")).toContainText("2×")

  if (await mp4Tab.isEnabled()) {
    await expect(mp4Tab).toHaveAttribute("data-state", "active")
    await dialog.getByRole("button", { name: "Generate MP4" }).click()
    await expect(dialog.locator('video[src^="blob:"]')).toBeVisible({
      timeout: 30_000,
    })
    await expect(
      dialog.getByRole("button", { name: "Download MP4" }),
    ).toBeEnabled()
  } else {
    await expect(fallbackNote).toBeVisible()
    await expect(dialog.getByRole("tab", { name: "GIF" })).toHaveAttribute(
      "data-state",
      "active",
    )
  }

  const stillPngTab = dialog.getByRole("tab", { name: "Still PNG" })
  await stillPngTab.click()
  await expect(stillPngTab).toHaveAttribute("data-state", "active")
  await dialog.getByRole("button", { name: "Export PNG" }).click()
  await expect(dialog.locator('img[src^="blob:"]')).toBeVisible({
    timeout: 30_000,
  })
  await expect(
    dialog.getByRole("button", { name: "Download PNG" }),
  ).toBeEnabled()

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

  const counterLocator = page.getByText(/Event \d+ \/ \d+ ·/)
  const counterBeforePlay = await counterLocator.textContent()
  await playButton.click()
  await expect(counterLocator).not.toHaveText(counterBeforePlay!, {
    timeout: 4000,
  })
  await page.getByRole("button", { name: "Pause animation" }).click()

  const scrollYAfterPlay = await page.evaluate(() => window.scrollY)
  expect(scrollYAfterPlay).toBe(scrollYBefore)
})

test("dense Pass filter renders on unified PitchPlate in Static mode and clicking a shot plays smart server clip", async ({
  page,
}) => {
  const pageErrors: string[] = []
  const consoleErrors: string[] = []
  const clipRequests: string[] = []
  const frameRequests: string[] = []
  page.on("pageerror", (error) => pageErrors.push(error.message))
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text())
  })
  page.on("request", (request) => {
    if (request.url().includes("/clip")) {
      clipRequests.push(request.url())
    }
    if (request.url().includes("/api/v1/soccer/frames/")) {
      frameRequests.push(request.url())
    }
  })

  const match = await findMatchWithEvents(page)
  test.skip(!match && !process.env.CI, "no match with events has been ingested")
  expect(match).toBeDefined()

  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  const passResponse = await page.request.get(
    `/api/v1/soccer/events/?match_id=${match!.id}&type_name=Pass&limit=500`,
    { headers: { Authorization: `Bearer ${token}` } },
  )
  expect(passResponse.ok()).toBe(true)
  const { count: passCount } = (await passResponse.json()) as { count: number }

  await page.goto(`/match/${match!.id}/visualize`)
  await expect(page.getByRole("heading", { name: "Shot log" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "Index range" })).toHaveCount(0)

  await page.getByRole("button", { name: "Filter by event type" }).click()
  await page.getByRole("menuitemcheckbox", { name: "Pass" }).click()
  await page.keyboard.press("Escape")
  await expect(page).toHaveURL(/types=.*Pass/)

  const pitchPlate = page.locator(PITCH_PLATE_SELECTOR)
  await expect(pitchPlate).toHaveAttribute("data-pitch-mode", "static")
  await expect(
    pitchPlate.locator('canvas[data-layer="pitch-canvas"]'),
  ).toBeVisible()
  await expect(page.getByRole("heading", { name: "Event log" })).toBeVisible()
  if (passCount > 250) {
    await expect(page.getByText(`${passCount} events shown`)).toBeVisible()
  }

  expect(clipRequests).toEqual([])
  expect(frameRequests).toEqual([])

  await page.goto(`/match/${match!.id}/visualize`)
  await expect(page.getByRole("heading", { name: "Shot log" })).toBeVisible()

  const goalResponse = await page.request.get(
    `/api/v1/soccer/events/?match_id=${match!.id}&type_name=Shot&limit=200`,
    { headers: { Authorization: `Bearer ${token}` } },
  )
  expect(goalResponse.ok()).toBe(true)
  const { data: matchShots } = (await goalResponse.json()) as {
    data: Array<{ shot_outcome?: string | null }>
  }
  const expectedGoals = matchShots.filter(
    (shot) => shot.shot_outcome === "Goal",
  ).length
  await expect(pitchPlate).toHaveAttribute(
    "data-goal-count",
    String(expectedGoals),
  )
  if (expectedGoals > 0) {
    await expect(
      page.locator("tbody").getByText("Goal", { exact: true }),
    ).toHaveCount(expectedGoals)
  }

  const staticPitchBox = await pitchPlate.boundingBox()
  expect(staticPitchBox).not.toBeNull()

  const firstShotRow = page.locator("tbody tr").first()
  await firstShotRow.click()

  const replayScope = page.getByRole("tablist", { name: "Replay scope" })
  await expect(replayScope).toBeVisible()
  await expect(replayScope.getByRole("tab", { name: "Event" })).toHaveAttribute(
    "data-state",
    "active",
  )
  await expect(pitchPlate).toHaveAttribute("data-pitch-mode", "animate")
  await expect(pitchPlate).toHaveAttribute("data-actor-tag", /.+/)
  await expect(
    page.getByRole("button", { name: "Replay animation" }),
  ).toBeVisible({ timeout: 5_000 })
  await expect(
    page.getByRole("button", { name: "Previous event" }),
  ).toBeDisabled()
  await expect(page.getByRole("button", { name: "Next event" })).toBeDisabled()
  await expect(
    page.getByRole("tablist", { name: "Event log view" }),
  ).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Back to Shots" })).toHaveCount(
    0,
  )

  const animatePitchBox = await pitchPlate.boundingBox()
  expect(animatePitchBox).not.toBeNull()
  expect(animatePitchBox!.height).toBeCloseTo(staticPitchBox!.height, 1)
  expect(clipRequests.some((url) => url.includes("mode=event"))).toBe(true)
  expect(frameRequests).toEqual([])

  const clipTab = replayScope.getByRole("tab", { name: "Clip" })
  await expect(clipTab).toBeVisible()
  await clipTab.click()

  await expect
    .poll(() => clipRequests.some((url) => url.includes("mode=clip")))
    .toBe(true)
  await expect(clipTab).toHaveAttribute("data-state", "active")
  const counterText = await page.getByText(/Event \d+ \/ \d+ ·/).textContent()
  const matchCount = counterText?.match(/\/ (\d+) ·/)
  expect(matchCount).not.toBeNull()
  expect(Number(matchCount![1])).toBeLessThanOrEqual(15)

  const possessionTab = replayScope.getByRole("tab", { name: "Possession" })
  if (await possessionTab.isEnabled()) {
    await possessionTab.click()
    await expect
      .poll(() => clipRequests.some((url) => url.includes("mode=possession")))
      .toBe(true)
    await expect(possessionTab).toHaveAttribute("data-state", "active")
  }

  const rowCount = await page.locator("tbody tr").count()
  for (let idx = 1; idx < Math.min(4, rowCount); idx += 1) {
    await page.locator("tbody tr").nth(idx).click()
    await expect(
      replayScope.getByRole("tab", { name: "Event" }),
    ).toHaveAttribute("data-state", "active")
    await clipTab.click()
    await expect(clipTab).toHaveAttribute("data-state", "active")
  }

  await page.getByRole("button", { name: "Export" }).click()
  const dialog = page.getByRole("dialog", { name: "Export media" })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText(/clip/i)
  await dialog.getByRole("button", { name: "Close" }).first().click()
  await expect(dialog).toBeHidden()

  await page.keyboard.press("Escape")
  await expect(page.getByRole("tab", { name: "Static" })).toHaveAttribute(
    "data-state",
    "active",
  )
  await expect(pitchPlate).toHaveAttribute("data-pitch-mode", "static")

  expect(pageErrors).toEqual([])
  expect(consoleErrors).toEqual([])
})
