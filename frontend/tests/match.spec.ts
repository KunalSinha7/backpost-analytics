import { expect, type Page, test } from "@playwright/test"

// #124: a match is its own page, /match/{id}, with Overview, Events and
// Visualize sections. Specs share the dev database, so matches are picked
// through the API rather than by id.
// CI seeds two matches, one with events and one without, and these tests fail
// there if the seed is missing; locally they skip on an empty database
// (backend/tests/utils/seed_e2e.py, #154).

type Match = { id: string; home_team: string; has_events: boolean }

async function findMatch(page: Page, hasEvents: boolean) {
  await page.goto("/soccer/matches")
  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  const query = hasEvents ? "has_events=true&limit=1" : "limit=500"
  const response = await page.request.get(`/api/v1/soccer/matches/?${query}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  expect(response.ok()).toBe(true)
  const { data } = (await response.json()) as { data: Match[] }
  return data.find((m) => m.has_events === hasEvents)
}

test("a match opens from the Matches table, with tabs and filters in the URL", async ({
  page,
}) => {
  const match = await findMatch(page, true)
  test.skip(!match && !process.env.CI, "no match with events has been ingested")
  expect(match).toBeDefined()

  // The API returned the newest match with events: the first page with
  // "Events only" checked lists it.
  const filtered = page.waitForResponse(
    (r) =>
      r.url().includes("/soccer/matches/?") &&
      r.url().includes("has_events=true"),
  )
  await page.getByLabel("Events only").click()
  await filtered
  await page
    .getByRole("row")
    .filter({ hasText: match!.home_team })
    .first()
    .click()
  await expect(page).toHaveURL(new RegExp(`/match/${match!.id}$`))

  const sections = page.getByRole("navigation", { name: "Match sections" })

  await expect(page.getByRole("heading", { level: 1 })).toBeVisible()
  await expect(page.getByText("Referee", { exact: true })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Lineups" })).toBeVisible()
  await expect(
    sections.getByRole("link", { name: "Overview" }),
  ).toHaveAttribute("aria-current", "page")

  await sections.getByRole("link", { name: "Events" }).click()
  await expect(page).toHaveURL(/\/match\/[0-9a-f-]{36}\/events$/)
  await page.getByRole("combobox").filter({ hasText: "All periods" }).click()
  await page.getByRole("option", { name: "Period 2" }).click()
  await expect(page).toHaveURL(/period=2/)
  await page.reload()
  await expect(
    page.getByRole("combobox").filter({ hasText: "Period 2" }),
  ).toBeVisible()
  await expect(
    sections.getByRole("link", { name: "Overview" }),
  ).not.toHaveAttribute("aria-current", "page")

  // A malformed filter is dropped instead of reaching the API.
  await page.goto(`/match/${match!.id}/events?period=1.5`)
  await expect(
    page.getByRole("combobox").filter({ hasText: "All periods" }),
  ).toBeVisible()
  await expect(page.getByTestId("error-component")).not.toBeVisible()

  await sections.getByRole("link", { name: "Visualize" }).click()
  await expect(page).toHaveURL(/\/match\/[0-9a-f-]{36}\/visualize$/)
  await page.getByRole("tab", { name: "Possession chain" }).click()
  await expect(page).toHaveURL(/sequence=possession/)
  await page.reload()
  await expect(
    page.getByRole("tab", { name: "Possession chain" }),
  ).toHaveAttribute("data-state", "active")
})

test("a match without events shows its overview and empty event tabs", async ({
  page,
}) => {
  const match = await findMatch(page, false)
  test.skip(
    !match && !process.env.CI,
    "no match without events has been ingested",
  )
  expect(match).toBeDefined()

  await page.goto(`/match/${match!.id}`)
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    match!.home_team,
  )
  await expect(page.getByText("Stadium", { exact: true })).toBeVisible()

  const sections = page.getByRole("navigation", { name: "Match sections" })
  const empty = page.getByText("No events have been ingested for this match.")
  await sections.getByRole("link", { name: "Events" }).click()
  await expect(empty).toBeVisible()
  await sections.getByRole("link", { name: "Visualize" }).click()
  await expect(page).toHaveURL(/\/visualize$/)
  await expect(empty).toBeVisible()
})

test("an unknown match is not found, inside the app shell", async ({
  page,
}) => {
  await page.goto("/match/00000000-0000-0000-0000-000000000000")
  await expect(page.getByTestId("not-found")).toBeVisible()
  await expect(page.getByRole("link", { name: "Matches" })).toBeVisible()
})

for (const path of ["/soccer/events", "/soccer/visualize", "/soccer/lineups"]) {
  test(`${path} is gone`, async ({ page }) => {
    await page.goto(path)
    await expect(page.getByTestId("not-found")).toBeVisible()
  })
}
