import { expect, test } from "@playwright/test"

// #45: searches apply on Enter, so unapplied text must say so.

for (const { path, placeholder } of [
  { path: "/soccer/matches", placeholder: "Search team…" },
  { path: "/soccer/players", placeholder: "Search player…" },
]) {
  test(`${path} search shows a hint until applied`, async ({ page }) => {
    await page.goto(path)
    const input = page.getByPlaceholder(placeholder)
    const hint = page.getByText("Press Enter to search")

    await expect(hint).not.toBeVisible()
    await input.fill("Marseille")
    await expect(hint).toBeVisible()

    await input.press("Enter")
    await expect(hint).not.toBeVisible()

    // The magnifier is a real, labelled button that applies the search too.
    await input.fill("Lyon")
    await expect(hint).toBeVisible()
    await page.getByRole("button", { name: "Search" }).click()
    await expect(hint).not.toBeVisible()
  })
}
