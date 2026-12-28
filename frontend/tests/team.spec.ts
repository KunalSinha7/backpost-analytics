import { expect, type Page, test } from "@playwright/test"

// #166: a team's page, /team/{id}, with season and all-time stats and their
// matches, and /team/{id}/match/{match_id} for one match. Specs share the dev
// database, so the team is picked through the API: the team of the first
// player with a match. CI seeds one (backend/tests/utils/seed_e2e.py).

type Player = { id: string; match_count: number }
type PlayerMatch = { team_id: string; team_name: string }
type TeamMatch = {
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

// A player's newest match: its team is the one under test.
async function findTeam(
  page: Page,
): Promise<(PlayerMatch & { player_id: string }) | undefined> {
  await page.goto("/soccer/players")
  const { data } = await api<{ data: Player[] }>(page, "/players/?limit=200")
  for (const player of data.filter((p) => p.match_count > 0).slice(0, 20)) {
    const { data: matches } = await api<{ data: PlayerMatch[] }>(
      page,
      `/players/${player.id}/matches?limit=1`,
    )
    if (matches.length) return { ...matches[0], player_id: player.id }
  }
  return undefined
}

test("a team page shows its stats, then one of its matches", async ({
  page,
}) => {
  const team = await findTeam(page)
  test.skip(!team && !process.env.CI, "no match stats have been built")
  expect(team).toBeDefined()
  const { data: matches } = await api<{ data: TeamMatch[] }>(
    page,
    `/teams/${team!.team_id}/matches?limit=1`,
  )

  await page.goto(`/team/${team!.team_id}`)
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    team!.team_name,
  )
  await expect(
    page.getByRole("cell", { name: "All time" }).first(),
  ).toBeVisible()
  for (const section of ["Overview", "Attacking", "Midfield", "Defense"])
    await expect(page.getByRole("heading", { name: section })).toBeVisible()
  await expect(
    page.getByRole("columnheader", { name: "Passes completed %", exact: true }),
  ).toBeVisible()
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
    new RegExp(`/team/${team!.team_id}/match/${matches[0].match_id}$`),
  )
  await expect(page.getByRole("heading", { name: "Attacking" })).toBeVisible()
  await expect(
    page.getByRole("heading", { name: "Events by type" }),
  ).toBeVisible()

  await page.getByRole("link", { name: "All stats", exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/team/${team!.team_id}$`))
  await page.goBack()
  await expect(page).toHaveURL(
    new RegExp(`/team/${team!.team_id}/match/${matches[0].match_id}$`),
  )

  // The opponent's name links to its own page.
  await page
    .getByRole("heading", { level: 2 })
    .getByRole("link", { name: matches[0].opponent_name })
    .click()
  await expect(page).toHaveURL(new RegExp(`/team/${matches[0].opponent_id}$`))
})

test("a player's match list links to their team", async ({ page }) => {
  const team = await findTeam(page)
  test.skip(!team && !process.env.CI, "no match stats have been built")
  expect(team).toBeDefined()

  await page.goto(`/player/${team!.player_id}`)
  await page.getByRole("tab", { name: "Matches" }).click()
  await page
    .getByRole("link", { name: team!.team_name, exact: true })
    .first()
    .click()
  await expect(page).toHaveURL(new RegExp(`/team/${team!.team_id}$`))
})

for (const id of ["00000000-0000-0000-0000-000000000000", "not-a-uuid"]) {
  test(`an unknown team (${id}) is not found, inside the app shell`, async ({
    page,
  }) => {
    await page.goto(`/team/${id}`)
    await expect(page.getByTestId("not-found")).toBeVisible()
  })
}

test("a player picked on a match page opens their page for that match", async ({
  page,
}) => {
  const team = await findTeam(page)
  test.skip(!team && !process.env.CI, "no match stats have been built")
  expect(team).toBeDefined()
  const matchId = team!.match_id
  const playerMatch = new RegExp(`/player/${team!.player_id}/match/${matchId}$`)

  await page.goto(`/match/${matchId}`)
  await page
    .locator(`a[href="/player/${team!.player_id}/match/${matchId}"]`)
    .first()
    .click()
  await expect(page).toHaveURL(playerMatch)
  await expect(page.getByRole("heading", { name: "Stints" })).toBeVisible()

  // The events table: the link wins over the row's own click (the visualizer).
  // Any player on the first page of events; this one may not be on it.
  await page.goto(`/match/${matchId}/events`)
  await page
    .locator(`a[href$="/match/${matchId}"][href^="/player/"]`)
    .first()
    .click()
  await expect(page).toHaveURL(new RegExp(`/player/[^/]+/match/${matchId}$`))
})
