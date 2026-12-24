import { expect, test } from "@playwright/test"

// #153: the server-paged tables sort the whole result set, not the rows on
// the current page. The Players table is checked: sorting by name descending
// puts the player the API puts last-by-name first, however many pages there
// are. Specs share the dev database, so the expectation comes from the API.

type Players = { data: { name: string }[]; count: number }

test("sorting the Players table orders the whole set, not just the page", async ({
  page,
}) => {
  await page.goto("/soccer/players")
  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  const firstBy = async (params: string) => {
    const response = await page.request.get(
      `/api/v1/soccer/players/?limit=1&${params}`,
      { headers: { Authorization: `Bearer ${token}` } },
    )
    expect(response.ok()).toBe(true)
    return (await response.json()) as Players
  }
  const ascending = await firstBy("sort=name&order=asc")
  const descending = await firstBy("sort=name&order=desc")
  test.skip(ascending.count < 2, "fewer than two players have been ingested")
  expect(descending.data[0].name).not.toBe(ascending.data[0].name)

  const firstRow = page.getByRole("row").nth(1)
  await expect(firstRow).toContainText(ascending.data[0].name)

  // A first click on a text column sorts ascending; the second, descending.
  const header = page.getByRole("button", { name: "Name", exact: true })
  const ascended = page.waitForResponse(
    (r) =>
      r.url().includes("/soccer/players/?") &&
      r.url().includes("sort=name") &&
      r.url().includes("order=asc"),
  )
  await header.click()
  await ascended
  const sorted = page.waitForResponse(
    (r) =>
      r.url().includes("/soccer/players/?") &&
      r.url().includes("sort=name") &&
      r.url().includes("order=desc"),
  )
  await header.click()
  await sorted
  await expect(firstRow).toContainText(descending.data[0].name)
})
