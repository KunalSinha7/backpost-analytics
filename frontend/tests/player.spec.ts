import { expect, type Page, test } from "@playwright/test"

// #121: a player's page, /player/{id}, with season and career stats and their
// matches, and /player/{id}/match/{match_id} for one match. Specs share the
// dev database, so players are picked through the API rather than by id.
// CI seeds a match with players who played and one who didn't
// (backend/tests/utils/seed_e2e.py, #154).

type Player = { id: string; name: string; match_count: number }
type Career = { minutes_played: number; minutes_in_goal: number }
type Stats = { career: Career | null }
type PlayerMatch = {
  match_id: string
  opponent_id: string
  opponent_name: string
}

async function api<T>(page: Page, path: string): Promise<T> {
  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  const response = await page.request.get(`/api/v1/soccer${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  expect(response.ok()).toBe(true)
  return (await response.json()) as T
}

// Players whose stats are checked before a test gives up and skips: one
// request each, so this stays well inside the test timeout.
const SEARCH_CAP = 40

// The first player (by name) whose career stats match `wanted`.
async function findPlayer(
  page: Page,
  wanted: (career: Career) => boolean,
): Promise<Player | undefined> {
  await page.goto("/soccer/players")
  const { data } = await api<{ data: Player[] }>(page, "/players/?limit=200")
  const candidates = data.filter((p) => p.match_count > 0).slice(0, SEARCH_CAP)
  for (const player of candidates) {
    const { career } = await api<Stats>(page, `/players/${player.id}/stats`)
    if (career && wanted(career)) return player
  }
  return undefined
}

test("a player opens from the Players table, then one of their matches", async ({
  page,
}) => {
  const player = await findPlayer(page, (c) => c.minutes_played > 0)
  test.skip(
    !player && !process.env.CI,
    "no player with minutes has been ingested",
  )
  expect(player).toBeDefined()
  const { data: matches } = await api<{ data: PlayerMatch[] }>(
    page,
    `/players/${player!.id}/matches?limit=1`,
  )

  await page.getByLabel("Search player").fill(player!.name)
  await page.getByLabel("Search player").press("Enter")
  await page.getByRole("link", { name: player!.name, exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/player/${player!.id}$`))

  await expect(page.getByRole("heading", { level: 1 })).toHaveText(player!.name)
  await expect(page.getByRole("tab", { name: "Stats" })).toHaveAttribute(
    "data-state",
    "active",
  )
  await expect(page.getByRole("cell", { name: "Career" }).first()).toBeVisible()
  // A column per stat; "Per 90" switches every section's cells.
  await expect(
    page.getByRole("columnheader", { name: "Passes completed", exact: true }),
  ).toBeVisible()
  await page.getByRole("tab", { name: "Per 90" }).click()
  await expect(page.getByRole("tab", { name: "Per 90" })).toHaveAttribute(
    "data-state",
    "active",
  )
  await page.getByRole("tab", { name: "Events by type" }).click()
  await expect(
    page.getByRole("columnheader", { name: "Event type" }),
  ).toBeVisible()

  // The newest match is the first row of the Matches tab.
  await page.getByRole("tab", { name: "Matches" }).click()
  await page
    .getByRole("row")
    .filter({ hasText: matches[0].opponent_name })
    .first()
    .click()
  await expect(page).toHaveURL(
    new RegExp(`/player/${player!.id}/match/${matches[0].match_id}$`),
  )
  await expect(page.getByRole("heading", { name: "Stints" })).toBeVisible()
  await expect(
    page.getByRole("columnheader", { name: "Position" }),
  ).toBeVisible()
  for (const section of ["Overview", "Attacking", "Midfield", "Defense"])
    await expect(page.getByRole("heading", { name: section })).toBeVisible()
  await expect(
    page.getByRole("columnheader", { name: "Passes completed %", exact: true }),
  ).toBeVisible()
  await expect(
    page.getByRole("heading", { name: "Events by type" }),
  ).toBeVisible()
  await expect(
    page.getByRole("columnheader", { name: "Per 90" }).first(),
  ).toBeVisible()

  // The title links the opponent; the nav goes back to the player's page.
  const matchUrl = new RegExp(
    `/player/${player!.id}/match/${matches[0].match_id}$`,
  )
  await page
    .getByRole("heading", { level: 2 })
    .getByRole("link", { name: matches[0].opponent_name })
    .click()
  await expect(page).toHaveURL(new RegExp(`/team/${matches[0].opponent_id}$`))
  await page.goBack()
  await expect(page).toHaveURL(matchUrl)
  await page.getByRole("link", { name: "All stats", exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/player/${player!.id}$`))
  await page.goBack()
  await expect(page).toHaveURL(matchUrl)
  await page.getByRole("link", { name: "Full match page" }).click()
  await expect(page).toHaveURL(new RegExp(`/match/${matches[0].match_id}$`))
})

test("a player with no minutes shows 0 minutes and 0 per-90", async ({
  page,
}) => {
  const player = await findPlayer(page, (c) => c.minutes_played === 0)
  test.skip(
    !player && !process.env.CI,
    "no player without minutes has been ingested",
  )
  expect(player).toBeDefined()

  await page.goto(`/player/${player!.id}`)
  // Sections are data (stat_group), so find Overview by its heading.
  const cells = page
    .locator("section", {
      has: page.getByRole("heading", { name: "Overview" }),
    })
    .getByRole("row")
    .filter({ hasText: "Career" })
    .getByRole("cell")
  // Overview cells: season, apps, minutes, goals, xG, ...
  await expect(cells.nth(2)).toHaveText("0")
  await expect(cells.nth(4)).toHaveText("0.00")
  await page.getByRole("tab", { name: "Per 90" }).click()
  // Per 90 drops apps and minutes (counts): season, goals, xG, ...
  await expect(cells.nth(1)).toHaveText("0.00")
  await expect(page.getByTestId("error-component")).not.toBeVisible()
})

test("a goalkeeper's page starts with a Goalkeeping table", async ({
  page,
}) => {
  const keeper = await findPlayer(page, (c) => c.minutes_in_goal > 0)
  test.skip(!keeper && !process.env.CI, "no goalkeeper has been ingested")
  expect(keeper).toBeDefined()

  await page.goto(`/player/${keeper!.id}`)
  const headings = page.locator("section h3")
  await expect(headings.first()).toHaveText("Goalkeeping")
  const keeping = page.locator("section", {
    has: page.getByRole("heading", { name: "Goalkeeping" }),
  })
  for (const header of ["Minutes in goal", "Clean sheets", "Saves %"])
    await expect(
      keeping.getByRole("columnheader", { name: header, exact: true }),
    ).toBeVisible()
  // Passing stays, for keepers who play out from the back.
  await expect(page.getByRole("heading", { name: "Midfield" })).toBeVisible()
})

test("an outfield player's page has no Goalkeeping table", async ({ page }) => {
  const player = await findPlayer(
    page,
    (c) => c.minutes_played > 0 && c.minutes_in_goal === 0,
  )
  test.skip(!player && !process.env.CI, "no outfield player has been ingested")
  expect(player).toBeDefined()

  await page.goto(`/player/${player!.id}`)
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Goalkeeping" })).toHaveCount(
    0,
  )
})

for (const id of ["00000000-0000-0000-0000-000000000000", "not-a-uuid"]) {
  test(`an unknown player (${id}) is not found, inside the app shell`, async ({
    page,
  }) => {
    await page.goto(`/player/${id}`)
    await expect(page.getByTestId("not-found")).toBeVisible()
    await expect(page.getByRole("link", { name: "Players" })).toBeVisible()
  })
}

test("a match the player isn't in is not found, under the player's header", async ({
  page,
}) => {
  await page.goto("/soccer/players")
  const { data } = await api<{ data: Player[] }>(page, "/players/?limit=1")
  test.skip(!data.length && !process.env.CI, "no player has been ingested")
  expect(data.length).toBeGreaterThan(0)

  await page.goto(
    `/player/${data[0].id}/match/00000000-0000-0000-0000-000000000000`,
  )
  await expect(page.getByTestId("not-found")).toBeVisible()
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(data[0].name)
})
